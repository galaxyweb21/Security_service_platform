"""
Camera alerts.

    POST /api/cameras/ingest/                  edge detector -> platform (X-Camera-Key header)
    GET  /api/camera-events/?status=PENDING    alerts for operators (&incident=<id> for one incident)
    POST /api/camera-events/{id}/confirm/      {"incident_type": "", "severity": ""}  creates the incident
    POST /api/camera-events/{id}/dismiss/      {"reason": "false alarm"}
    GET  /api/camera-events/tracks/            sightings of tracked subjects, for drawing paths on the map

Ingest body:
    {"camera": "CAM-ACC-0012", "kind": "FIRE_SMOKE", "confidence": 0.82,
     "detected_at": "2026-12-04T06:10:00Z", "track_id": "veh-77" (optional),
     "snapshot_ref": "https://.../clip" (optional)}
"""

from datetime import timedelta

from django.core.cache import cache
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers, viewsets
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from core.permissions import CanReadCameraAlerts, CanReviewCameraAlerts

from core.audit import log_access

from . import camera_links, camera_rules as rules, camera_service as service, camera_stats
from .models import Camera, CameraEvent


def _too_many(code):
    key = f'camera-ingest:{code}'
    cache.add(key, 0, 60)
    try:
        return cache.incr(key) > rules.INGEST_PER_MINUTE
    except ValueError:
        cache.set(key, 1, 60)
        return False


def _camera_from(request):
    """The camera named in the body, if its key is right. One generic failure for every wrong case."""
    data = request.data if isinstance(request.data, dict) else {}
    code = str(data.get('camera', ''))[:40]
    key = request.headers.get('X-Camera-Key', '')
    camera = Camera.objects.filter(code=code, is_active=True).first()
    if camera is None or not rules.key_matches(key, camera.key_hash):
        return None, data
    return camera, data


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def heartbeat(request):
    """Cameras call this every minute or so so operators can see which ones have gone quiet."""
    camera, _ = _camera_from(request)
    if camera is None:
        return Response({'detail': 'Camera not recognised.'}, status=401)
    if _too_many(camera.code):
        return Response({'detail': 'Too many requests; slow down.'}, status=429)
    Camera.objects.filter(pk=camera.pk).update(last_seen_at=timezone.now())
    return Response({'ok': True, 'server_time': timezone.now().isoformat()})


@api_view(['POST'])
@authentication_classes([])          # cameras use their own key, not a browser session
@permission_classes([AllowAny])
def ingest(request):
    camera, data = _camera_from(request)
    # One generic answer for unknown camera, retired camera and wrong key: no enumeration.
    if camera is None:
        return Response({'detail': 'Camera not recognised.'}, status=401)
    if _too_many(camera.code):
        return Response({'detail': 'Too many detections; slow down.'}, status=429)

    parsed = parse_datetime(str(data.get('detected_at', '')))
    detected_ts = parsed.timestamp() if parsed is not None and parsed.tzinfo else None
    cleaned, error = rules.validate_detection(data, timezone.now().timestamp(), detected_ts)
    if error:
        return Response({'detail': error}, status=400)
    event, outcome = service.ingest(camera, cleaned, parsed)
    return Response({'outcome': outcome, 'event': event.pk if event else None},
                    status=202 if outcome != 'ignored' else 200)


class CameraEventSerializer(serializers.ModelSerializer):
    camera_code = serializers.CharField(source='camera.code', read_only=True)
    camera_name = serializers.CharField(source='camera.name', read_only=True)
    lat = serializers.FloatField(source='camera.latitude', read_only=True)
    lon = serializers.FloatField(source='camera.longitude', read_only=True)
    region = serializers.CharField(source='camera.region', read_only=True)
    kind_label = serializers.SerializerMethodField()
    caution = serializers.SerializerMethodField()

    class Meta:
        model = CameraEvent
        fields = ['id', 'camera_code', 'camera_name', 'lat', 'lon', 'region', 'kind', 'kind_label', 'caution',
                  'confidence', 'detected_at', 'track_id', 'snapshot_ref', 'sightings', 'status', 'review_note',
                  'incident']
        read_only_fields = fields

    def get_kind_label(self, obj):
        return rules.label(obj.kind)

    def get_caution(self, obj):
        return rules.caution(obj.kind)


class ConfirmSerializer(serializers.Serializer):
    incident_type = serializers.CharField(required=False, allow_blank=True, max_length=20)
    severity = serializers.CharField(required=False, allow_blank=True, max_length=10)


class DismissSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200)


class CameraEventViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = CameraEventSerializer

    def get_permissions(self):
        cls = CanReviewCameraAlerts if self.action in ('confirm', 'dismiss') else CanReadCameraAlerts
        return [cls()]

    def get_queryset(self):
        qs = CameraEvent.objects.select_related('camera')
        p = self.request.query_params
        if p.get('status') in rules.STATUSES:
            qs = qs.filter(status=p['status'])
        if p.get('incident', '').isdigit():
            qs = qs.filter(incident_id=int(p['incident']))
        return qs

    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        data = ConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            event = service.confirm(request, int(pk), data.validated_data.get('incident_type'),
                                    data.validated_data.get('severity'))
        except service.CameraError as exc:
            return Response({'detail': exc.message}, status=exc.status)
        return Response(CameraEventSerializer(event).data)

    @action(detail=True, methods=['post'])
    def dismiss(self, request, pk=None):
        data = DismissSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            event = service.dismiss(request, int(pk), data.validated_data['reason'])
        except service.CameraError as exc:
            return Response({'detail': exc.message}, status=exc.status)
        return Response(CameraEventSerializer(event).data)

    @action(detail=False, methods=['get'])
    def tracks(self, request):
        """Sightings of tracked subjects tied to open incidents, oldest first, grouped per incident."""
        rows = (CameraEvent.objects.select_related('camera')
                .filter(status__in=[rules.CONFIRMED, rules.LINKED], incident__isnull=False,
                        incident__is_resolved=False).exclude(track_id='').order_by('detected_at')[:500])
        groups = {}
        for e in rows:
            groups.setdefault(e.incident_id, []).append(
                {'camera': e.camera.name, 'lat': e.camera.latitude, 'lon': e.camera.longitude,
                 'at': e.detected_at.isoformat(), 'kind': rules.label(e.kind)})
        return Response([{'incident': k, 'points': v} for k, v in groups.items() if len(v) > 1])

    @action(detail=False, methods=['get'], url_path='possible-links')
    def possible_links(self, request):
        """Leads only: detections of the same kind on different cameras that fit one journey (time and distance).
        Not an identification; an operator must check the footage."""
        since = timezone.now() - timedelta(hours=2)
        rows = (CameraEvent.objects.select_related('camera')
                .filter(detected_at__gte=since, status__in=[rules.PENDING, rules.CONFIRMED, rules.LINKED])
                .order_by('-detected_at')[:400])
        events = [{'id': e.id, 'camera': e.camera.code, 'name': e.camera.name, 'lat': e.camera.latitude,
                   'lon': e.camera.longitude, 'kind': e.kind, 'at': e.detected_at, 'status': e.status} for e in rows]
        chains = camera_links.find_chains(events)
        for c in chains:
            c['label'] = rules.label(c['kind'])
            for p in c['points']:
                p['at'] = p['at'].isoformat()
        return Response({'caution': 'Possible same movement only. This is not an identification: check the footage.',
                         'chains': chains})


class CameraRegistryViewSet(viewsets.ViewSet):
    """
    The cameras themselves, for the dashboard map and the camera wall.

        GET  /api/camera-registry/                 every camera: location, health, waiting alerts
        POST /api/camera-registry/{code}/watch/    the address to watch it at (review roles only, every view is audited)

    The platform never relays or stores video: `watch` only hands an authorised operator's browser the
    address the camera (or its video server) publishes.
    """

    lookup_field = 'code'
    lookup_value_regex = '[^/]+'

    def get_permissions(self):
        cls = CanReviewCameraAlerts if self.action in ('watch', 'capture') else CanReadCameraAlerts
        return [cls()]

    def list(self, request):
        now = timezone.now()
        review = CanReviewCameraAlerts().has_permission(request, self)
        rows = []
        qs = Camera.objects.filter(is_active=True).annotate(
            waiting=Count('events', filter=Q(events__status=rules.PENDING)))
        for c in qs:
            state, age = camera_stats.health(c.last_seen_at, now)
            rows.append({'code': c.code, 'name': c.name, 'region': c.region, 'lat': c.latitude, 'lon': c.longitude,
                         'state': state, 'age': age, 'waiting': c.waiting, 'demo': c.is_demo,
                         'viewable': bool(c.view_url) and review, 'view_mode': c.view_mode})
        return Response({'count': len(rows), 'cameras': rows})

    @action(detail=True, methods=['post'])
    def watch(self, request, code=None):
        camera = Camera.objects.filter(code=code, is_active=True).first()
        if camera is None:
            return Response({'detail': 'No such camera.'}, status=404)
        if not camera.view_url:
            return Response({'detail': 'No viewing address is set for this camera.'}, status=404)
        log_access(request, 'CameraView', camera.code)
        return Response({'url': camera.view_url, 'mode': camera.view_mode, 'name': camera.name,
                         'max_seconds': 300})

    @action(detail=True, methods=['post'])
    def capture(self, request, code=None):
        """Audit only: an operator saved a snapshot or recording to their own computer. Nothing is uploaded.
        The code LOCAL means a webcam on the operator's own computer (not a registered camera)."""
        kind = request.data.get('kind') if hasattr(request.data, 'get') else None
        if kind not in ('snapshot', 'recording'):
            return Response({'detail': 'kind must be snapshot or recording.'}, status=400)
        if code != 'LOCAL' and not Camera.objects.filter(code=code, is_active=True).exists():
            return Response({'detail': 'No such camera.'}, status=404)
        log_access(request, 'CameraCapture', code, kind)
        return Response({'logged': True})
