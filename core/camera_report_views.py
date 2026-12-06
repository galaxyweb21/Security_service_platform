"""Camera health and detector accuracy page."""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.utils import timezone

from incidents import camera_rules, camera_stats as st
from incidents.models import Camera, CameraEvent

from . import directions, policy
from .audit import log_access

DAYS_CHOICES = (7, 30, 90)


def _t(seconds):
    return directions.fmt_duration(seconds) if seconds is not None else '-'


def _pct(x):
    return '-' if x is None else '%d%%' % round(x * 100)


@login_required
def camera_status(request):
    if not policy.has_any_role(request.user, policy.CAMERA_READ_ROLES):
        raise PermissionDenied('Your role cannot read camera reports.')
    try:
        days = int(request.GET.get('days', 30))
    except ValueError:
        days = 30
    days = days if days in DAYS_CHOICES else 30
    now = timezone.now()
    since = now - timedelta(days=days)

    events = [dict(e, camera=e['camera__code']) for e in CameraEvent.objects.filter(received_at__gte=since).values(
        'id', 'camera__code', 'camera__name', 'kind', 'status', 'received_at', 'reviewed_at', 'confidence')]
    by_cam = st.tally(events, 'camera')
    by_kind = st.tally(events, 'kind')

    cams = []
    for c in Camera.objects.all():
        state, age = st.health(c.last_seen_at, now)
        t = by_cam.get(c.code, {'confirmed': 0, 'dismissed': 0, 'pending': 0, 'linked': 0, 'decided': 0,
                                 'precision': None, 'sample': st.confidence_label(0)})
        cams.append({'cam': c, 'state': state, 'age': _t(age) if age is not None else 'never',
                     'active': c.is_active, 't': t, 'pct': _pct(t['precision'])})
    order = {'offline': 0, 'never': 1, 'stale': 2, 'online': 3}
    cams.sort(key=lambda r: (not r['active'], order[r['state']], r['cam'].code))

    kinds = [{'label': camera_rules.label(k), 'kind': k, 't': t, 'pct': _pct(t['precision'])}
             for k, t in sorted(by_kind.items(), key=lambda kv: -kv[1]['decided'])]
    late = st.overdue(events, now)
    names = {e['id']: e['camera__name'] for e in events}
    log_access(request, 'CameraReport', '%dd' % days)
    return render(request, 'core/camera_status.html', {
        'DEMO_BANNER': getattr(settings, 'DEMO_ENVIRONMENT', True), 'cams': cams, 'kinds': kinds, 'days': days,
        'days_choices': DAYS_CHOICES, 'now': now, 'total': len(events),
        'median_review': _t(st.median(st.review_seconds(events))),
        'overdue': [{'camera': names.get(e['id'], e['camera']), 'kind': camera_rules.label(e['kind']),
                     'waiting': _t((now - e['received_at']).total_seconds())} for e in late],
        'min_decided': st.MIN_DECIDED, 'overdue_minutes': st.OVERDUE_MINUTES,
    })
