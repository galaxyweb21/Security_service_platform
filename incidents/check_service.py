"""Sending a unit to check an unconfirmed alert, and the unit's step-by-step reports back."""

from django.db import transaction
from django.utils import timezone

from core import policy
from core.alert_service import broadcast_alert
from core.audit import log_access

from . import camera_rules, check_rules as rules
from .models import CameraEvent, CheckRequest, IncidentResponse, ResponseUnit
from .response_rules import OPEN_STATUSES as RESPONSE_OPEN, resolve_happened_at
from .response_service import _set_unit


class CheckError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def source_info(kind, source_id):
    """
    Where and what the source is. Only unconfirmed ones can be checked: a camera alert still PENDING, a citizen report still NEW or
    ACKNOWLEDGED. Returns dict(kind, id, label, lat, lon, incident_type) or raises CheckError.
    """
    if kind == rules.CAMERA:
        ev = CameraEvent.objects.select_related('camera').filter(pk=source_id).first()
        if ev is None:
            raise CheckError('No such camera alert.', 404)
        if ev.status != 'PENDING':
            raise CheckError('This camera alert has already been decided.', 409)
        return {'kind': kind, 'id': ev.pk, 'label': '%s at %s' % (camera_rules.label(ev.kind), ev.camera.name),
                'lat': ev.camera.latitude, 'lon': ev.camera.longitude, 'incident_type': camera_rules.incident_type(ev.kind)}
    if kind == rules.REPORT:
        from citizens.models import CitizenReport
        rep = CitizenReport.objects.filter(pk=source_id).first()
        if rep is None:
            raise CheckError('No such citizen report.', 404)
        if rep.status not in ('NEW', 'ACKNOWLEDGED'):
            raise CheckError('This citizen report has already been dealt with.', 409)
        if rep.latitude is None or rep.longitude is None:
            raise CheckError('This report has no map position, so the nearest unit cannot be worked out. Acknowledge it and call the reporter.', 409)
        return {'kind': kind, 'id': rep.pk, 'label': 'Report %s: %s%s' % (rep.reference, rep.category.lower(), (', ' + rep.address_hint) if rep.address_hint else ''),
                'lat': rep.latitude, 'lon': rep.longitude, 'incident_type': rep.category}
    raise CheckError('Say whether this is a camera alert or a citizen report.')


def _busy(unit, exclude_pk=None):
    checks = CheckRequest.objects.filter(unit=unit, status__in=rules.OPEN_STATUSES)
    if exclude_pk:
        checks = checks.exclude(pk=exclude_pk)
    return checks.exists() or IncidentResponse.objects.filter(unit=unit, status__in=RESPONSE_OPEN).exists()


def send(request, kind, source_id, unit_code, note=''):
    info = source_info(kind, source_id)
    with transaction.atomic():
        unit = ResponseUnit.objects.select_for_update().filter(code=unit_code, is_active=True).first()
        if unit is None:
            raise CheckError('No such response unit.', 404)
        if unit.status != 'AVAILABLE' or _busy(unit):
            raise CheckError('%s is not available.' % unit.name, 409)
        open_here = CheckRequest.objects.filter(source_kind=kind, source_id=info['id'], status__in=rules.OPEN_STATUSES).count()
        if open_here >= rules.MAX_OPEN_PER_SOURCE:
            raise CheckError('%d units are already checking this. Wait for a report.' % rules.MAX_OPEN_PER_SOURCE, 409)
        check = CheckRequest.objects.create(source_kind=kind, source_id=info['id'], place_label=info['label'][:200], latitude=info['lat'],
                                            longitude=info['lon'], unit=unit, note=rules.clean_note(note), sent_by=request.user)
        _set_unit(unit, 'BUSY', request.user)
    log_access(request, 'CheckSend', unit.code, source=kind, source_id=info['id'], place=info['label'])
    broadcast_alert('incident', 'info', '%s sent to check' % unit.name, info['label'],
                    {'check_id': check.pk, 'unit': unit.code, 'source_kind': kind, 'source_id': info['id']})
    return check


def may_update(user, check):
    return policy.has_any_role(user, policy.INCIDENT_WRITE_ROLES) or policy.can_update_unit_status(user, check.unit.agency)


def advance(request, check_id, status, outcome='', note='', happened_at=None):
    """happened_at: when the officer tapped, if the update was sent late (offline queue). Believed only within response_rules.MAX_LATE."""
    with transaction.atomic():
        check = CheckRequest.objects.select_for_update().select_related('unit').filter(pk=check_id).first()
        if check is None:
            raise CheckError('No such check.', 404)
        if not may_update(request.user, check):
            raise CheckError('Your role cannot update this unit.', 403)
        problem = rules.check_transition(check.status, status)
        if problem:
            raise CheckError(problem, 409)
        floor = max(t for t in (check.sent_at, check.en_route_at, check.at_place_at) if t)
        now, late = resolve_happened_at(happened_at, timezone.now(), floor)
        if status == rules.REPORTED:
            problem = rules.check_report(outcome, note)
            if problem:
                raise CheckError(problem)
            check.outcome, check.report_note = outcome, rules.clean_note(note, 300)
        field = {rules.EN_ROUTE: 'en_route_at', rules.AT_PLACE: 'at_place_at', rules.REPORTED: 'reported_at', rules.CANCELLED: 'reported_at'}[status]
        setattr(check, field, now)
        check.status, check.updated_by = status, request.user
        if status == rules.CANCELLED and note:
            check.report_note = rules.clean_note(note, 300)
        check.save()
        if status in (rules.REPORTED, rules.CANCELLED) and not _busy(check.unit, exclude_pk=check.pk):
            _set_unit(check.unit, 'AVAILABLE', request.user)
    log_access(request, 'CheckAdvance', check.unit.code, check=check.pk, status=status, outcome=check.outcome, sent_late_seconds=late)
    if status == rules.REPORTED:
        severity = 'warn' if check.outcome == rules.REAL else 'info'
        broadcast_alert('incident', severity, '%s reports: %s' % (check.unit.name, rules.OUTCOME_LABELS[check.outcome]), check.place_label,
                        {'check_id': check.pk, 'outcome': check.outcome, 'source_kind': check.source_kind, 'source_id': check.source_id})
    return check


CITIZEN_NO_EMERGENCY = 'Responders checked and found no emergency at this time.'


def _release_other_open(request, source_kind, source_id, keep_pk):
    """Once the alert is decided, units still on their way to look are stood down."""
    now = timezone.now()
    for other in CheckRequest.objects.select_for_update().select_related('unit').filter(
            source_kind=source_kind, source_id=source_id, status__in=rules.OPEN_STATUSES).exclude(pk=keep_pk):
        other.status, other.reported_at, other.updated_by = rules.CANCELLED, now, request.user
        other.report_note = 'Stood down: the alert was decided.'
        other.save()
        if not _busy(other.unit, exclude_pk=other.pk):
            _set_unit(other.unit, 'AVAILABLE', request.user)


def decide(request, check_id, decision):
    """
    A dispatcher acts on what the unit reported: CONFIRM opens the incident, DISMISS closes the alert as nothing found.
    The dispatcher may disagree with the unit (a REAL report can still be dismissed); both are audited with the unit's outcome.
    """
    if decision not in ('CONFIRM', 'DISMISS'):
        raise CheckError('Say confirm or dismiss.')
    from citizens import services as citizen_services
    from citizens.models import CitizenReport
    from . import camera_service
    with transaction.atomic():
        check = CheckRequest.objects.select_for_update().select_related('unit').filter(pk=check_id).first()
        if check is None:
            raise CheckError('No such check.', 404)
        if check.status != rules.REPORTED:
            raise CheckError('Wait for the unit to report back before deciding.', 409)
        if check.decision:
            raise CheckError('This report has already been acted on.', 409)
        incident = None
        try:
            if check.source_kind == rules.CAMERA:
                if decision == 'CONFIRM':
                    event = camera_service.confirm(request, check.source_id)
                    incident = event.incident
                else:
                    camera_service.dismiss(request, check.source_id, 'Unit checked: %s. %s' % (rules.OUTCOME_LABELS[check.outcome], check.report_note)[:200])
            else:
                report = CitizenReport.objects.filter(pk=check.source_id).first()
                if report is None:
                    raise CheckError('That citizen report no longer exists.', 404)
                if decision == 'CONFIRM':
                    incident = citizen_services.promote(report, request.user).incident
                else:
                    citizen_services.reject(report, request.user, CITIZEN_NO_EMERGENCY)
        except camera_service.CameraError as exc:
            raise CheckError(exc.message, exc.status)
        except citizen_services.ServiceError as exc:
            raise CheckError('; '.join(str(v) for v in exc.errors.values()) if isinstance(exc.errors, dict) else str(exc.errors), exc.status)
        check.decision, check.decided_at, check.incident, check.updated_by = decision, timezone.now(), incident, request.user
        check.save()
        _release_other_open(request, check.source_kind, check.source_id, check.pk)
    log_access(request, 'CheckDecision', check.unit.code, check=check.pk, decision=decision, unit_outcome=check.outcome,
               incident=incident.pk if incident else '')
    return check
