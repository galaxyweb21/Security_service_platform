"""
Check requests: the nearest available unit goes to look at an unconfirmed camera alert or citizen report.

    GET  /api/check-requests/sources/                    unconfirmed camera alerts and citizen reports that could be checked
    GET  /api/check-requests/nearest/?camera_event=ID    nearest available units (or ?citizen_report=ID, &agency=POLICE)
    GET  /api/check-requests/?open=1                     checks (dispatchers see all, unit crews see their agency's)
    POST /api/check-requests/                            {"camera_event" | "citizen_report": id, "unit": code, "note": ""}
    POST /api/check-requests/<id>/advance/               {"status": "EN_ROUTE|AT_PLACE|REPORTED|CANCELLED", "outcome": "", "note": ""}

A check never creates an incident. The unit reports REAL, FALSE_ALARM or UNCLEAR; a dispatcher then confirms or dismisses as usual.
"""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.utils.dateparse import parse_datetime
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core import policy
from core.audit import log_access
from core.permissions import CanWriteIncidents

from . import check_rules as rules, check_service as service
from .models import CameraEvent, CheckRequest, ResponseUnit
from .unit_registry import unit_to_dict


def _row(c):
    return {'id': c.pk, 'source_kind': c.source_kind, 'source_id': c.source_id, 'place': c.place_label, 'lat': c.latitude, 'lon': c.longitude,
            'unit_code': c.unit.code, 'unit_name': c.unit.name, 'agency': c.unit.agency, 'status': c.status, 'status_label': rules.LABELS[c.status],
            'next': list(rules.next_statuses(c.status)), 'outcome': c.outcome, 'outcome_label': rules.OUTCOME_LABELS.get(c.outcome, ''),
            'note': c.note, 'report_note': c.report_note, 'sent_by': c.sent_by.get_username() if c.sent_by else '',
            'sent_at': c.sent_at, 'reported_at': c.reported_at, 'decision': c.decision, 'incident': c.incident_id}


def _err(exc):
    return Response({'error': exc.message}, status=exc.status)


@api_view(['GET'])
@permission_classes([CanWriteIncidents])
def sources(request):
    from citizens.models import CitizenReport
    open_counts = {}
    for k, i in CheckRequest.objects.filter(status__in=rules.OPEN_STATUSES).values_list('source_kind', 'source_id'):
        open_counts[(k, i)] = open_counts.get((k, i), 0) + 1
    items = []
    for ev in CameraEvent.objects.select_related('camera').filter(status='PENDING').order_by('-detected_at')[:30]:
        items.append({'kind': rules.CAMERA, 'id': ev.pk, 'label': '%s at %s' % (service.camera_rules.label(ev.kind), ev.camera.name), 'when': ev.detected_at,
                      'has_position': True, 'checks_open': open_counts.get((rules.CAMERA, ev.pk), 0)})
    for rep in CitizenReport.objects.filter(status__in=['NEW', 'ACKNOWLEDGED']).order_by('-created_at')[:30]:
        items.append({'kind': rules.REPORT, 'id': rep.pk, 'label': 'Report %s: %s%s' % (rep.reference, rep.category.lower(), (', ' + rep.address_hint) if rep.address_hint else ''),
                      'when': rep.created_at, 'has_position': rep.latitude is not None and rep.longitude is not None,
                      'checks_open': open_counts.get((rules.REPORT, rep.pk), 0)})
    items.sort(key=lambda i: i['when'], reverse=True)
    return Response({'results': items})


@api_view(['GET'])
@permission_classes([CanWriteIncidents])
def nearest(request):
    p = request.query_params
    if p.get('camera_event', '').isdigit():
        kind, sid = rules.CAMERA, int(p['camera_event'])
    elif p.get('citizen_report', '').isdigit():
        kind, sid = rules.REPORT, int(p['citizen_report'])
    else:
        return Response({'error': 'Give camera_event or citizen_report.'}, status=400)
    try:
        info = service.source_info(kind, sid)
    except service.CheckError as exc:
        return _err(exc)
    agency = (p.get('agency') or '').upper() or rules.primary_agency(info['incident_type'])
    units = [unit_to_dict(u) for u in ResponseUnit.objects.filter(is_active=True, agency=agency).select_related('live_location')]
    choices, skipped = rules.nearest_units(info['lat'], info['lon'], units, agency=agency)
    log_access(request, 'CheckNearest', '%s-%s' % (kind, sid), agency=agency, offered=len(choices))
    return Response({'source': {'kind': kind, 'id': sid, 'label': info['label'], 'lat': info['lat'], 'lon': info['lon']}, 'agency': agency,
                     'units': choices, 'skipped_not_available': skipped,
                     'notice': 'Distances are straight-line times a road factor and ETAs use a flat speed, so they only order the choices. '
                               'Sending a unit to check does not open an incident.'})


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def collection(request):
    dispatcher = policy.has_any_role(request.user, policy.INCIDENT_WRITE_ROLES)
    if request.method == 'POST':
        if not dispatcher:
            raise PermissionDenied('Only dispatchers can send a unit to check.')
        d = request.data if isinstance(request.data, dict) else {}
        kind, sid = (rules.CAMERA, d.get('camera_event')) if d.get('camera_event') else (rules.REPORT, d.get('citizen_report'))
        if not str(sid or '').isdigit():
            return Response({'error': 'Give camera_event or citizen_report.'}, status=400)
        try:
            check = service.send(request, kind, int(sid), str(d.get('unit', '')), str(d.get('note', '')))
        except service.CheckError as exc:
            return _err(exc)
        return Response(_row(CheckRequest.objects.select_related('unit', 'sent_by').get(pk=check.pk)), status=201)
    qs = CheckRequest.objects.select_related('unit', 'sent_by')
    if request.query_params.get('open'):
        qs = qs.filter(status__in=rules.OPEN_STATUSES)
    if not dispatcher:
        agencies = [a for a in ('POLICE', 'GNFS', 'AMBULANCE') if policy.can_update_unit_status(request.user, a)]
        if not agencies:
            raise PermissionDenied('Your role cannot see checks.')
        qs = qs.filter(unit__agency__in=agencies)
    return Response({'results': [_row(c) for c in qs[:100]]})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def advance(request, pk):
    d = request.data if isinstance(request.data, dict) else {}
    happened_at = None
    if d.get('happened_at'):
        happened_at = parse_datetime(str(d['happened_at']))
        if happened_at is None or happened_at.tzinfo is None:
            return Response({'error': 'happened_at must be a date and time with a time zone.'}, status=400)
    try:
        check = service.advance(request, pk, str(d.get('status', '')), str(d.get('outcome', '')), str(d.get('note', '')), happened_at)
    except service.CheckError as exc:
        return _err(exc)
    return Response(_row(CheckRequest.objects.select_related('unit', 'sent_by').get(pk=check.pk)))


@api_view(['POST'])
@permission_classes([CanWriteIncidents])
def decide(request, pk):
    d = request.data if isinstance(request.data, dict) else {}
    try:
        check = service.decide(request, pk, str(d.get('decision', '')).upper())
    except service.CheckError as exc:
        return _err(exc)
    return Response(_row(CheckRequest.objects.select_related('unit', 'sent_by').get(pk=check.pk)))


@login_required
def page(request):
    if not policy.has_any_role(request.user, policy.INCIDENT_WRITE_ROLES):
        raise PermissionDenied('Your role cannot send units to check.')
    log_access(request, 'CheckPageView', 'page')
    return render(request, 'core/checks.html', {})
