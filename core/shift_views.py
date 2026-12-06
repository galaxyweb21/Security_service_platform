"""End-of-shift summary: what happened, how fast we responded, what is still open."""

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.utils import timezone

from citizens.models import CitizenReport
from incidents import response_rules
from incidents.models import Incident, IncidentResponse

from . import directions, policy, shift_summary
from .audit import log_access


def _t(seconds):
    return directions.fmt_duration(seconds) if seconds is not None else '-'


@login_required
def shift_report(request):
    if not policy.has_any_role(request.user, policy.INCIDENT_READ_ROLES):
        raise PermissionDenied('Your role cannot read shift summaries.')
    hours = shift_summary.clean_hours(request.GET.get('hours'))
    now = timezone.now()
    start, _ = shift_summary.window(now, hours)

    incidents = list(Incident.objects.filter(reported_at__gte=start).values(
        'id', 'incident_type', 'severity', 'region', 'is_resolved', 'reported_at', 'location_description'))
    rows = [{'id': i['id'], 'type': i['incident_type'], 'severity': i['severity'], 'region': i['region'],
             'resolved': i['is_resolved'], 'reported_at': i['reported_at'], 'where': i['location_description']}
            for i in incidents]
    responses = list(IncidentResponse.objects.filter(assigned_at__gte=start).values(
        'incident_id', 'unit__code', 'status', 'assigned_at', 'en_route_at', 'on_scene_at', 'cleared_at'))
    resp_rows = [dict(r, unit=r['unit__code']) for r in responses]

    s = shift_summary.summarise(rows, resp_rows, now, hours)
    type_names = dict(Incident.INCIDENT_TYPES)
    sev_names = dict(Incident.SEVERITY_LEVELS)
    t = s['times']
    ctx = {
        'DEMO_BANNER': getattr(settings, 'DEMO_ENVIRONMENT', True),
        's': s, 'start': start, 'now': now, 'hours': hours, 'choices': shift_summary.ALLOWED_HOURS,
        'by_type': [(type_names.get(k, k), n) for k, n in s['by_type']],
        'by_severity': [(sev_names.get(k, k), n) for k, n in s['by_severity']],
        'by_region': s['by_region'],
        'by_status': [(response_rules.LABELS.get(k, k), n) for k, n in s['responses_by_status']],
        'median': _t(t['median']), 'p90': _t(t['p90']), 'slowest': _t(t['slowest']),
        'median_travel': _t(t['median_travel']), 'median_on_scene': _t(t['median_on_scene']),
        'citizen_reports': CitizenReport.objects.filter(created_at__gte=start).count()
        if hasattr(CitizenReport, 'created_at') else None,
        'unattended': s['unattended'],
    }
    log_access(request, 'ShiftSummary', '%dh' % hours)
    return render(request, 'core/shift_report.html', ctx)
