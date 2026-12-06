"""Download an evidence pack (ZIP) for one incident. Every export is written to the audit trail with the pack's seal."""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone

from incidents import camera_rules, response_rules
from incidents.models import Incident

from . import evidence_pack as ep, policy
from .audit import log_access


def _audit_status():
    try:
        from .audit_seals import verify_trail
        t = verify_trail()
        return {'intact': t['intact'], 'sealed_entries': t['sealed_entries'], 'latest_block_hash': t['latest_hash'],
                'unsealed_entries': t['unsealed_entries']}
    except Exception as exc:          # the pack must still be produced; say plainly that the check could not run
        return {'intact': None, 'note': 'Audit trail check could not run: %s' % type(exc).__name__}


@login_required
def evidence_pack(request, pk):
    if not policy.has_any_role(request.user, policy.EVIDENCE_EXPORT_ROLES):
        raise PermissionDenied('Your role cannot export evidence packs.')
    incident = get_object_or_404(Incident.objects.select_related('reported_by'), pk=pk)
    now = timezone.now()

    responses = list(incident.responses.select_related('unit', 'assigned_by').order_by('assigned_at'))
    events = list(incident.camera_events.select_related('camera', 'reviewed_by').order_by('detected_at'))

    timeline = [(incident.reported_at, 'incident', 'Incident reported (%s, %s)' % (incident.incident_type, incident.severity))]
    for r in responses:
        label = r.unit.name
        timeline += [(r.assigned_at, 'response', '%s assigned' % label), (r.en_route_at, 'response', '%s en route' % label),
                     (r.on_scene_at, 'response', '%s on scene' % label), (r.cleared_at, 'response', '%s cleared' % label)]
    for e in events:
        timeline.append((e.detected_at, 'camera', '%s detected by %s (%s)' % (camera_rules.label(e.kind), e.camera.name, e.status)))
        if e.reviewed_at:
            timeline.append((e.reviewed_at, 'camera-review', 'Alert %s by %s' % (e.status.lower(), e.reviewed_by.username if e.reviewed_by else 'unknown')))

    files = {
        'incident.json': ep.json_bytes({
            'id': incident.pk, 'type': incident.incident_type, 'severity': incident.severity, 'region': incident.region,
            'location': incident.location_description, 'latitude': incident.latitude, 'longitude': incident.longitude,
            'description': incident.description, 'is_resolved': incident.is_resolved,
            'reported_at': incident.reported_at, 'reported_by': incident.reported_by.username if incident.reported_by else None,
            'linked_persons': incident.involved_persons.count(), 'linked_vehicles': incident.involved_vehicles.count(),
            'note': 'Personal and vehicle records are counted, not copied. Look them up on the platform (audited).'}),
        'timeline.csv': ep.csv_bytes(['time', 'source', 'event'], ep.timeline(timeline)),
        'responses.csv': ep.csv_bytes(
            ['unit', 'status', 'assigned_at', 'en_route_at', 'on_scene_at', 'cleared_at', 'assigned_by', 'note'],
            [[r.unit.name, response_rules.LABELS.get(r.status, r.status), r.assigned_at, r.en_route_at, r.on_scene_at,
              r.cleared_at, r.assigned_by.username if r.assigned_by else '', r.note] for r in responses]),
        'camera_sightings.csv': ep.csv_bytes(
            ['detected_at', 'camera', 'camera_code', 'latitude', 'longitude', 'kind', 'confidence', 'status', 'reviewed_by', 'review_note'],
            [[e.detected_at, e.camera.name, e.camera.code, e.camera.latitude, e.camera.longitude, camera_rules.label(e.kind),
              round(e.confidence, 2), e.status, e.reviewed_by.username if e.reviewed_by else '', e.review_note] for e in events]),
        'citizen_photos.csv': ep.csv_bytes(
            ['report_reference', 'photo_id', 'sha256_of_stored_copy', 'width', 'height', 'received_at'],
            [[rep.reference, ph.pk, ph.sha256, ph.width, ph.height, ph.created_at]
             for rep in incident.citizen_reports.prefetch_related('photos') for ph in rep.photos.all()]),
        'audit_trail_status.json': ep.json_bytes(_audit_status()),
    }
    details = {'incident': incident.pk, 'exported_by': request.user.get_username(), 'exported_at': now.isoformat(),
               'platform': 'Ghana Security Services Platform (prototype, synthetic data)'}
    data, seal, _ = ep.build_pack(files, details)
    log_access(request, 'EvidenceExport', str(incident.pk), 'evidence pack', seal=seal, files=len(files) + 1)
    resp = HttpResponse(data, content_type='application/zip')
    resp['Content-Disposition'] = 'attachment; filename="incident-%d-evidence-%s.zip"' % (incident.pk, now.strftime('%Y%m%d-%H%M'))
    resp['Cache-Control'] = 'no-store'
    return resp
