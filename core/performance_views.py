"""Response performance report: how fast units reach incidents, by agency, region and severity, week by week."""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.utils import timezone

from incidents.models import CameraEvent, CheckRequest, IncidentResponse, ResponseUnit

from . import check_stats, directions, performance, policy
from .audit import log_access


def _t(seconds):
    return directions.fmt_duration(seconds) if seconds is not None else '-'


def _present(groups, names=None):
    out = []
    for g in groups:
        g = dict(g)
        g['label'] = (names or {}).get(g['key'], g['key'])
        g['median_t'], g['p90_t'] = _t(g['median']), _t(g['p90'])
        out.append(g)
    return out


@login_required
def performance_report(request):
    if not policy.has_any_role(request.user, policy.INCIDENT_READ_ROLES):
        raise PermissionDenied('Your role cannot read the performance report.')
    days = performance.clean_days(request.GET.get('days'))
    now = timezone.now()
    targets = dict(performance.TARGETS_MIN, **(getattr(settings, 'PERFORMANCE_TARGETS_MIN', None) or {}))
    rows = IncidentResponse.objects.filter(assigned_at__gte=now - timedelta(days=days)).values(
        'incident_id', 'unit__code', 'unit__agency', 'incident__region', 'incident__severity', 'status', 'assigned_at', 'on_scene_at')
    data = [{'incident_id': r['incident_id'], 'unit': r['unit__code'], 'agency': r['unit__agency'], 'region': r['incident__region'],
             'severity': r['incident__severity'], 'status': r['status'], 'assigned_at': r['assigned_at'],
             'on_scene_at': r['on_scene_at']} for r in rows]
    s = performance.summarise(data, now, days, targets)
    top = max([w['median'] or 0 for w in s['weekly']] + [1])
    weekly = [dict(w, median_t=_t(w['median']), bar=int(100 * (w['median'] or 0) / top)) for w in s['weekly']]
    # checks: when the alert first appeared comes from the camera alert or citizen report the unit was sent to look at
    checks = list(CheckRequest.objects.filter(sent_at__gte=now - timedelta(days=days)).values(
        'source_kind', 'source_id', 'status', 'outcome', 'decision', 'sent_at', 'at_place_at', 'reported_at'))
    cam_ids = [c['source_id'] for c in checks if c['source_kind'] == 'CAMERA']
    rep_ids = [c['source_id'] for c in checks if c['source_kind'] == 'REPORT']
    from citizens.models import CitizenReport
    cam_at = dict(CameraEvent.objects.filter(pk__in=cam_ids).values_list('pk', 'detected_at'))
    rep_at = dict(CitizenReport.objects.filter(pk__in=rep_ids).values_list('pk', 'created_at'))
    for c in checks:
        c['alert_at'] = (cam_at if c['source_kind'] == 'CAMERA' else rep_at).get(c['source_id'])
    cs = check_stats.summarise(checks, now)
    cs.update({k + '_t': _t(cs[k]) for k in ('alert_to_sent_median', 'alert_to_sent_p90', 'to_place_median', 'to_place_p90', 'to_report_median', 'to_report_p90')})
    log_access(request, 'PerformanceReport', '%dd' % days)
    return render(request, 'core/performance_report.html', {
        'DEMO_BANNER': getattr(settings, 'DEMO_ENVIRONMENT', True), 'days': days, 'choices': performance.ALLOWED_DAYS, 'now': now,
        'o': dict(s['overall'], median_t=_t(s['overall']['median']), p90_t=_t(s['overall']['p90'])),
        'by_agency': _present(s['by_agency'], dict(ResponseUnit.AGENCY_CHOICES)),
        'by_region': _present(s['by_region']),
        'by_severity': [dict(g, target=targets.get(g['key'])) for g in _present(s['by_severity'])],
        'weekly': weekly, 'checks': cs,
        'slowest': [dict(x, t=_t(x['seconds'])) for x in s['slowest']],
    })
