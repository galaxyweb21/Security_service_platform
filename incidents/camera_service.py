"""Receiving camera detections, and the operator's confirm / dismiss decisions."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from core.alert_service import broadcast_alert
from core.audit import log_access, log_event

from . import camera_rules as rules
from .models import Camera, CameraEvent, Incident


class CameraError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def ingest(camera, cleaned, detected_at):
    """
    Store one validated detection. Returns (event or None, outcome) where outcome is
    'ignored' (below threshold), 'merged' (same camera+kind seen moments ago),
    'linked' (a track that follows an operator-confirmed incident) or 'queued'.
    """
    now = timezone.now()
    Camera.objects.filter(pk=camera.pk).update(last_seen_at=now)
    if cleaned['below_threshold']:
        return None, 'ignored'

    with transaction.atomic():
        # 1. A track an operator already confirmed: add the sighting to that incident.
        track = cleaned['track_id']
        if track:
            prior = (CameraEvent.objects.select_for_update()
                     .filter(track_id=track, status__in=[rules.CONFIRMED, rules.LINKED],
                             incident__isnull=False, incident__is_resolved=False,
                             received_at__gte=now - timedelta(hours=rules.TRACK_LINK_HOURS))
                     .order_by('-received_at').first())
            if prior is not None:
                event = CameraEvent.objects.create(
                    camera=camera, kind=cleaned['kind'], confidence=cleaned['confidence'],
                    detected_at=detected_at, track_id=track, snapshot_ref=cleaned['snapshot_ref'],
                    status=rules.LINKED, incident=prior.incident)
                outcome = 'linked'
            else:
                event = None
        else:
            event = None

        if event is None:
            # 2. Same camera and kind moments ago and still unreviewed: one event, more sightings.
            recent = (CameraEvent.objects.select_for_update()
                      .filter(camera=camera, kind=cleaned['kind'], status=rules.PENDING,
                              received_at__gte=now - timedelta(seconds=rules.DEDUPE_SECONDS))
                      .order_by('-received_at').first())
            if recent is not None:
                recent.sightings += 1
                recent.confidence = max(recent.confidence, cleaned['confidence'])
                recent.save(update_fields=['sightings', 'confidence'])
                return recent, 'merged'
            event = CameraEvent.objects.create(
                camera=camera, kind=cleaned['kind'], confidence=cleaned['confidence'],
                detected_at=detected_at, track_id=track, snapshot_ref=cleaned['snapshot_ref'])
            outcome = 'queued'

    log_event(f'CameraEvent[{camera.code}]',
              f'CameraDetection | camera={camera.code} | kind={event.kind} | '
              f'confidence={event.confidence} | outcome={outcome}')
    if outcome == 'linked':
        broadcast_alert('incident', 'info', f'Camera sighting: {camera.name}',
                        f'{rules.label(event.kind)} - tracked subject seen again',
                        {'incident_id': event.incident_id, 'camera': camera.code})
    else:
        broadcast_alert('incident', 'warn', f'Camera alert to review: {camera.name}',
                        f'{rules.label(event.kind)} ({round(event.confidence * 100)}%)',
                        {'camera': camera.code, 'camera_event_id': event.pk})
    return event, outcome


def confirm(request, event_id, incident_type=None, severity=None):
    """An operator confirms the detection: this is what creates the incident."""
    with transaction.atomic():
        try:
            event = CameraEvent.objects.select_for_update().select_related('camera').get(pk=event_id)
        except CameraEvent.DoesNotExist:
            raise CameraError('No such camera alert.', 404)
        if event.status != rules.PENDING:
            raise CameraError('This alert has already been reviewed.', 409)
        valid_types = dict(Incident.INCIDENT_TYPES)
        valid_sev = dict(Incident.SEVERITY_LEVELS)
        itype = incident_type if incident_type in valid_types else rules.incident_type(event.kind)
        sev = severity if severity in valid_sev else rules.default_severity(event.kind)
        cam = event.camera
        incident = Incident.objects.create(
            incident_type=itype, severity=sev,
            description=rules.description(event.kind, cam.name, event.confidence, request.user.get_username()),
            region=cam.region, location_description=f'Camera {cam.name}',
            latitude=cam.latitude, longitude=cam.longitude, reported_by=request.user)
        event.status = rules.CONFIRMED
        event.incident = incident
        event.reviewed_by = request.user
        event.reviewed_at = timezone.now()
        event.save(update_fields=['status', 'incident', 'reviewed_by', 'reviewed_at'])
    log_access(request, 'CameraConfirm', cam.code, event=event.pk, incident=incident.pk)
    broadcast_alert('incident', 'critical' if sev in ('HIGH', 'CRITICAL') else 'warn',
                    f'{incident.get_incident_type_display()} confirmed from camera',
                    f'{cam.name} - {incident.get_severity_display()}',
                    {'incident_id': incident.pk, 'camera': cam.code})
    return event


def dismiss(request, event_id, reason):
    reason = (reason or '').strip()[:200]
    if len(reason) < 3:
        raise CameraError('Give a short reason (for example: false alarm, shadows, test).', 400)
    with transaction.atomic():
        try:
            event = CameraEvent.objects.select_for_update().select_related('camera').get(pk=event_id)
        except CameraEvent.DoesNotExist:
            raise CameraError('No such camera alert.', 404)
        if event.status != rules.PENDING:
            raise CameraError('This alert has already been reviewed.', 409)
        event.status = rules.DISMISSED
        event.review_note = reason
        event.reviewed_by = request.user
        event.reviewed_at = timezone.now()
        event.save(update_fields=['status', 'review_note', 'reviewed_by', 'reviewed_at'])
    log_access(request, 'CameraDismiss', event.camera.code, event=event.pk)
    return event
