"""Assigning units to incidents and moving a response through its stages."""

from django.db import transaction
from django.utils import timezone

from core import policy
from core.alert_service import broadcast_alert
from core.audit import log_access

from . import response_rules as rules
from .models import Incident, IncidentResponse, ResponseUnit


class ResponseError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def _where(incident):
    return incident.location_description or incident.get_incident_type_display()


def _other_open(unit, exclude_pk=None):
    qs = IncidentResponse.objects.filter(unit=unit, status__in=rules.OPEN_STATUSES)
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return qs.exists()


def _set_unit(unit, status, user):
    if unit.status != status and unit.status != 'OFFLINE':
        unit.status = status
        unit.status_updated_at = timezone.now()
        unit.status_updated_by = user
        unit.save(update_fields=['status', 'status_updated_at', 'status_updated_by'])


def assign(request, incident_id, unit_code, note=''):
    """Send a unit to an incident (dispatchers: roles that may write incidents)."""
    with transaction.atomic():
        try:
            incident = Incident.objects.select_for_update().get(pk=incident_id)
        except Incident.DoesNotExist:
            raise ResponseError('No such incident.', 404)
        try:
            unit = ResponseUnit.objects.select_for_update().get(code=unit_code, is_active=True)
        except ResponseUnit.DoesNotExist:
            raise ResponseError('No such response unit.', 404)
        if incident.is_resolved:
            raise ResponseError('This incident is already resolved.', 409)
        if unit.status == 'OFFLINE':
            raise ResponseError(f'{unit.name} is offline and cannot be assigned.', 409)
        if IncidentResponse.objects.filter(incident=incident, unit=unit, status__in=rules.OPEN_STATUSES).exists():
            raise ResponseError(f'{unit.name} is already assigned to this incident.', 409)
        response = IncidentResponse.objects.create(
            incident=incident, unit=unit, note=rules.clean_note(note), assigned_by=request.user)
        _set_unit(unit, 'BUSY', request.user)
    log_access(request, 'ResponseAssign', unit.code, incident=incident.pk)
    broadcast_alert('incident', 'info', f'{unit.name} assigned',
                    f'{incident.get_incident_type_display()} - {_where(incident)}',
                    {'incident_id': incident.pk, 'unit': unit.code, 'response_status': 'ASSIGNED'})
    return response


def may_update(user, unit):
    """Dispatchers, and the agency that owns the unit, may move a response along."""
    return policy.has_any_role(user, policy.INCIDENT_WRITE_ROLES) or policy.can_update_unit_status(user, unit.agency)


def advance(request, response_id, new_status, note='', happened_at=None):
    with transaction.atomic():
        try:
            response = IncidentResponse.objects.select_for_update().select_related('unit', 'incident').get(pk=response_id)
        except IncidentResponse.DoesNotExist:
            raise ResponseError('No such response.', 404)
        if not may_update(request.user, response.unit):
            raise ResponseError("Your role cannot update this unit's response.", 403)
        problem = rules.check_transition(response.status, new_status)
        if problem:
            raise ResponseError(problem, 409)
        floor = max([t for t in (response.assigned_at, response.en_route_at, response.on_scene_at) if t])
        now, late = rules.resolve_happened_at(happened_at, timezone.now(), floor)
        if new_status in rules.TIME_FIELD:
            setattr(response, rules.TIME_FIELD[new_status], now)
        response.status = new_status
        response.updated_by = request.user
        if note:
            response.note = rules.clean_note(note)
        response.save()
        unit = ResponseUnit.objects.select_for_update().get(pk=response.unit_id)
        _set_unit(unit, rules.unit_status_after(new_status, _other_open(unit, exclude_pk=response.pk)), request.user)
    log_access(request, 'ResponseUpdate', response.unit.code, incident=response.incident_id, to=new_status, sent_late_seconds=late)
    broadcast_alert('incident', 'info', f'{response.unit.name}: {rules.LABELS[new_status].lower()}',
                    f'{response.incident.get_incident_type_display()} - {_where(response.incident)}',
                    {'incident_id': response.incident_id, 'unit': response.unit.code, 'response_status': new_status})
    return response
