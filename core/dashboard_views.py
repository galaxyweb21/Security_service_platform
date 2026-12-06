"""
Dashboard view for the presentation layer.

Sign-in is required, and each panel is only populated for roles the policy
allows to see that data (core/policy.py). The template mirrors the same flags,
so a role never receives data it should not even by reading the page source.
"""

from datetime import timedelta

from auditlog.models import LogEntry

from . import flag_rules
from .auditlog_compat import read_text
from .map_providers import build_config as build_map_config
from django.conf import settings
from django.templatetags.static import static
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import render
from django.utils import timezone

from identities.models import Person
from incidents.models import Incident
from vehicles.models import Vehicle

from incidents.live import live_rows

from . import flag_service, policy
from .regions import REGION_NAMES
from .audit import log_access


@login_required
def dashboard(request):
    """Render the main dashboard for a signed-in user with a dashboard role."""
    user = request.user
    if not policy.has_any_role(user, policy.DASHBOARD_ROLES):
        raise PermissionDenied('Your role has no dashboard access.')

    can_view_wanted = policy.has_any_role(user, policy.WANTED_VIEW_ROLES)
    can_view_stolen = policy.has_any_role(user, policy.STOLEN_VIEW_ROLES)
    can_view_security = policy.has_any_role(user, policy.SECURITY_EVENT_ROLES)
    can_detect_faces = policy.has_any_role(user, policy.FACE_DETECT_ROLES)
    can_match_faces = policy.has_any_role(user, policy.FACE_MATCH_ROLES)
    can_demo_alerts = bool(
        getattr(settings, 'ALLOW_DEMO_ALERTS', False)
        and (user.is_superuser or policy.ADMIN in policy.user_roles(user))
    )

    can_decide_flags = policy.can_decide_flags(user)
    can_request_flags = policy.has_any_role(user, policy.FLAG_REQUEST_ROLES)
    can_view_units = policy.has_any_role(user, policy.UNIT_READ_ROLES)
    can_dispatch = policy.has_any_role(user, policy.INCIDENT_READ_ROLES)
    can_act_citizen_reports = policy.has_any_role(user, policy.INCIDENT_WRITE_ROLES)
    can_read_cameras = policy.has_any_role(user, policy.CAMERA_READ_ROLES)
    can_track_units = any(policy.can_update_unit_status(user, a) for a in policy.UNIT_STATUS_ROLES)
    can_review_cameras = policy.has_any_role(user, policy.CAMERA_REVIEW_ROLES)

    now = timezone.now()
    last_7_days = now - timedelta(days=7)

    counters = {
        'persons_total': Person.objects.count(),
        'vehicles_total': Vehicle.objects.count(),
        'incidents_total': Incident.objects.count(),
        'incidents_unresolved': Incident.objects.filter(is_resolved=False).count(),
        'incidents_recent': Incident.objects.filter(reported_at__gte=last_7_days).count(),
    }
    if can_view_wanted:
        counters['persons_wanted'] = Person.objects.filter(is_wanted=True).count()
    if can_view_stolen:
        counters['vehicles_stolen'] = Vehicle.objects.filter(is_stolen=True).count()
    if can_decide_flags:
        counters['flag_requests_pending'] = flag_service.pending_count()

    incidents_by_region = list(
        Incident.objects.values('region')
        .annotate(
            total=Count('id'),
            unresolved=Count('id', filter=Q(is_resolved=False)),
            critical=Count('id', filter=Q(severity='CRITICAL')),
        )
        .order_by('-total')
    )
    for row in incidents_by_region:
        row['region_name'] = REGION_NAMES.get(row['region'], f"{row['region']} (unknown code)")
    incidents_by_type = list(
        Incident.objects.values('incident_type')
        .annotate(total=Count('id'))
        .order_by('-total')
    )
    recent_incidents = Incident.objects.select_related('reported_by').order_by('-reported_at')[:10]

    wanted_persons = []
    if can_view_wanted:
        wanted_persons = list(Person.objects.filter(is_wanted=True).order_by('-created_at')[:8])
        log_access(request, 'WantedList', 'dashboard', results=len(wanted_persons))

    stolen_vehicles = []
    if can_view_stolen:
        stolen_vehicles = list(
            Vehicle.objects.filter(is_stolen=True).select_related('owner').order_by('-created_at')[:8]
        )

    open_incidents = []
    if can_dispatch:
        open_incidents = list(
            Incident.objects.filter(is_resolved=False).order_by('-reported_at')
            .values('id', 'incident_type', 'severity', 'region', 'location_description')[:15]
        )

    # Unresolved incidents with an exact position, for the "live" layer on the map.
    live_incidents, live_without_position = ([], 0)
    if can_dispatch:
        live_incidents, live_without_position = live_rows()

    denied_recent = failed_logins_recent = []
    if can_view_security:
        recent_events = LogEntry.objects.filter(timestamp__gte=last_7_days).order_by('-timestamp')
        denied_recent = _with_detail(recent_events.filter(object_repr__startswith='AccessDenied[')[:10])
        failed_logins_recent = _with_detail(recent_events.filter(object_repr__startswith='FailedLogin[')[:10])

    context = {
        'counters': counters,
        'incidents_by_region': incidents_by_region,
        'incidents_by_type': incidents_by_type,
        'recent_incidents': recent_incidents,
        'wanted_persons': wanted_persons,
        'stolen_vehicles': stolen_vehicles,
        'generated_at': now,
        'denied_recent': denied_recent,
        'failed_logins_recent': failed_logins_recent,
        'role_names': sorted(policy.user_roles(user)),
        'can_view_wanted': can_view_wanted,
        'can_view_stolen': can_view_stolen,
        'can_view_security': can_view_security,
        'can_detect_faces': can_detect_faces,
        'can_match_faces': can_match_faces,
        'can_demo_alerts': can_demo_alerts,
        'can_decide_flags': can_decide_flags,
        'can_request_flags': can_request_flags,
        'flag_max_days': flag_rules.MAX_REVIEW_DAYS,
        'can_view_units': can_view_units,
        'can_dispatch': can_dispatch,
        'can_decide_checks': policy.has_any_role(user, policy.INCIDENT_WRITE_ROLES),   # who may act on a unit's check report: gets the pop-up
        'can_oversee': policy.has_any_role(user, policy.AUDIT_READ_ROLES),
        'can_act_citizen_reports': can_act_citizen_reports,
        'can_read_cameras': can_read_cameras,
        'can_track_units': can_track_units,
        'can_face_cases': getattr(settings, 'FACE_TRACKING_ENABLED', False) and policy.has_any_role(user, policy.FACE_CASE_ROLES | policy.FACE_TRACK_APPROVE_ROLES),
        'can_review_cameras': can_review_cameras,
        'open_incidents': open_incidents,
        'live_incidents': live_incidents,
        'live_without_position': live_without_position,
        'map_config': build_map_config(
            settings.MAP_TILE_URL, settings.MAP_TILE_SUBDOMAINS,
            settings.MAP_TILE_ATTRIBUTION, settings.MAP_DEFAULT_BASEMAP,
            boundary_url=static('core/ghana.geojson'),
            regions_url=static('core/ghana_regions.geojson')),
    }
    return render(request, 'core/dashboard.html', context)


def _with_detail(entries):
    """Attach `.detail` (schema-independent text) for the template."""
    rows = list(entries)
    for entry in rows:
        entry.detail = read_text(entry)
    return rows
