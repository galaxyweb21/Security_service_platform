"""Hotspot outlook page (see core/hotspots.py for what the numbers mean)."""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.utils import timezone

from incidents.models import Incident

from . import hotspots, policy
from .audit import log_access


@login_required
def hotspot_outlook(request):
    if not policy.has_any_role(request.user, policy.INCIDENT_READ_ROLES):
        raise PermissionDenied('Your role cannot read the hotspot outlook.')
    horizon = hotspots.clean_horizon(request.GET.get('hours'))
    now = timezone.now()
    since = now - timedelta(days=hotspots.LOOKBACK_DAYS)
    by_region = {}
    for region, ts in Incident.objects.filter(reported_at__gte=since).values_list('region', 'reported_at'):
        by_region.setdefault(region, []).append(ts)
    rows = hotspots.rank(by_region, now, horizon)
    log_access(request, 'HotspotOutlook', '%dh' % horizon)
    return render(request, 'core/hotspots.html', {
        'DEMO_BANNER': getattr(settings, 'DEMO_ENVIRONMENT', True), 'rows': rows, 'horizon': horizon,
        'horizons': hotspots.ALLOWED_HORIZONS, 'now': now, 'lookback': hotspots.LOOKBACK_DAYS,
        'total': sum(r['count'] for r in rows),
    })
