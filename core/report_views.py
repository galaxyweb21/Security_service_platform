from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from incidents import response_rules
from incidents.models import Incident

from . import directions, policy
from .audit import log_access


def _fmt_seconds(value):
    return directions.fmt_duration(value) if value is not None else '-'


@login_required
def incident_report(request, pk):
    """A clean, printable (or save-as-PDF) report of one incident and the response to it."""
    if not policy.has_any_role(request.user, policy.INCIDENT_READ_ROLES):
        raise PermissionDenied('Your role cannot read incident reports.')
    incident = get_object_or_404(Incident.objects.select_related('reported_by'), pk=pk)

    rows = []
    for r in incident.responses.select_related('unit', 'assigned_by', 'updated_by').order_by('assigned_at'):
        t = response_rules.timings(r.assigned_at, r.en_route_at, r.on_scene_at, r.cleared_at)
        rows.append({
            'r': r, 'status_label': response_rules.LABELS.get(r.status, r.status),
            'to_depart': _fmt_seconds(t['to_depart']), 'travel': _fmt_seconds(t['travel']),
            'response': _fmt_seconds(t['response']), 'on_scene': _fmt_seconds(t['on_scene']),
        })

    links = {}
    if incident.latitude is not None and incident.longitude is not None:
        links = directions.external_links(incident.latitude, incident.longitude)
        links['openstreetmap'] = (f'https://www.openstreetmap.org/?mlat={incident.latitude:.6f}'
                                  f'&mlon={incident.longitude:.6f}#map=16/{incident.latitude:.5f}/{incident.longitude:.5f}')

    log_access(request, 'IncidentReport', str(incident.pk))
    return render(request, 'core/incident_report.html', {
        'DEMO_BANNER': getattr(settings, 'DEMO_ENVIRONMENT', True),
        'incident': incident, 'responses': rows, 'links': links, 'generated': timezone.now(),
        'can_export': policy.has_any_role(request.user, policy.EVIDENCE_EXPORT_ROLES),
        'persons_count': incident.involved_persons.count(), 'vehicles_count': incident.involved_vehicles.count(),
    })
