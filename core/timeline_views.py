"""Incident timeline: one page per incident showing every step in order, with who did it and where time was lost."""

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from incidents.models import CameraEvent, Incident

from . import csv_export, directions, incident_timeline as tl, policy
from .audit import log_access


def _t(seconds):
    return directions.fmt_duration(seconds) if seconds is not None else '-'


@login_required
def incident_timeline(request, pk):
    if not policy.has_any_role(request.user, policy.TIMELINE_ROLES):
        raise PermissionDenied('Your role cannot read incident timelines.')
    incident = get_object_or_404(Incident.objects.select_related('reported_by'), pk=pk)
    ev = []
    who = lambda u: u.get_username() if u else ''
    for c in incident.citizen_reports.all():
        ev.append({'ts': c.created_at, 'kind': 'report', 'title': 'Citizen report %s received' % c.reference, 'who': '', 'detail': ''})
        if c.handled_at:
            ev.append({'ts': c.handled_at, 'kind': 'report_handled', 'title': 'Citizen report %s handled (%s)' % (c.reference, c.get_status_display()),
                       'who': who(c.handled_by), 'detail': ''})
    for e in CameraEvent.objects.filter(incident=incident).select_related('camera', 'reviewed_by'):
        ev.append({'ts': e.detected_at, 'kind': 'camera', 'title': 'Camera %s detected %s' % (e.camera.code, e.kind.replace('_', ' ')), 'who': '',
                   'detail': 'Detector confidence %d%%' % round(e.confidence * 100) if e.confidence is not None and e.confidence <= 1 else ''})
        if e.reviewed_at:
            ev.append({'ts': e.reviewed_at, 'kind': 'camera_review', 'title': 'Camera alert %s by an operator' % e.get_status_display().lower(),
                       'who': who(e.reviewed_by), 'detail': e.review_note})
    ev.append({'ts': incident.reported_at, 'kind': 'incident', 'title': 'Incident opened: %s, %s' % (incident.get_incident_type_display(), incident.get_severity_display()),
               'who': who(incident.reported_by), 'detail': incident.location_description})
    for r in incident.responses.select_related('unit', 'assigned_by', 'updated_by'):
        ev.extend(tl.response_events({'unit': r.unit.code, 'assigned_at': r.assigned_at, 'assigned_by': who(r.assigned_by),
                                      'en_route_at': r.en_route_at, 'on_scene_at': r.on_scene_at, 'cleared_at': r.cleared_at,
                                      'status': r.status, 'updated_by': who(r.updated_by), 'note': r.note}))
    for c in incident.checks.select_related('unit', 'sent_by', 'updated_by'):
        ev.append({'ts': c.sent_at, 'kind': 'check', 'title': '%s sent to check before the incident was opened' % c.unit.code, 'who': who(c.sent_by),
                   'detail': c.note})
        if c.reported_at and c.outcome:
            ev.append({'ts': c.reported_at, 'kind': 'check', 'title': '%s reported: %s' % (c.unit.code, c.get_outcome_display().lower()), 'who': '',
                       'detail': c.report_note})
        if c.decided_at:
            ev.append({'ts': c.decided_at, 'kind': 'check', 'title': 'Dispatcher opened the incident after the check', 'who': who(c.updated_by), 'detail': ''})
    timeline = tl.build(ev)
    for e in timeline:
        e['since_start_t'], e['since_prev_t'] = _t(e['since_start']), _t(e['since_prev'])
    if request.GET.get('download') == 'csv':
        log_access(request, 'TimelineExport', str(incident.pk))
        rows = [[e['ts'].strftime('%Y-%m-%d %H:%M:%S'), e['since_start'], e['since_prev'], 'yes' if e['long_gap'] else '', e['title'], e['who'], e['detail']]
                for e in timeline]
        resp = HttpResponse(csv_export.to_csv(['Time (UTC)', 'Seconds since first signal', 'Seconds since step before', 'Long wait', 'Step', 'By', 'Detail'], rows),
                            content_type='text/csv; charset=utf-8')
        resp['Content-Disposition'] = 'attachment; filename="incident-%d-timeline.csv"' % incident.pk
        return resp
    s = tl.summary(timeline)
    log_access(request, 'IncidentTimeline', str(incident.pk))
    return render(request, 'core/incident_timeline.html', {
        'DEMO_BANNER': getattr(settings, 'DEMO_ENVIRONMENT', True), 'incident': incident, 'timeline': timeline, 'now': timezone.now(),
        'to_incident': _t(s['to_incident']), 'to_first_arrival': _t(s['to_first_arrival']), 'to_last_step': _t(s['to_last_step']),
        's': s, 'long_gap_min': tl.LONG_GAP_SECONDS // 60,
    })
