from datetime import timedelta

from django.db.models import Count
from django.utils import timezone
from rest_framework import filters, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from core.audit import log_access
from core.net import sha256_hex
from core.permissions import CanReadIncidents, CanWriteIncidents
from core.throttles import LookupThrottle

from .models import Incident
from .serializers import IncidentSerializer
from .dispatch import recommend as recommend_dispatch, resolve_location
from .unit_registry import load_registry
from .surge_service import LOOKBACK_DAYS, assess_regions
from .triage import find_duplicates, triage as run_triage

MAX_TRIAGE_CHARS = 2000
DUPLICATE_WINDOW_HOURS = 6


class IncidentViewSet(viewsets.ModelViewSet):
    """
    Security incidents.

    Access (see core/policy.py):
    - Read:                   Police, GNFS, NADMO, NSB_Analyst, System_Admin
    - Create/update/delete:   Police, GNFS, System_Admin
    """
    queryset = Incident.objects.select_related('reported_by').prefetch_related(
        'involved_persons', 'involved_vehicles'
    ).all()
    serializer_class = IncidentSerializer
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['description', 'location_description', 'region']
    ordering_fields = ['reported_at', 'severity']
    ordering = ['-reported_at']

    def get_permissions(self):
        if self.action in ('create', 'update', 'partial_update', 'destroy', 'triage', 'assign'):
            return [CanWriteIncidents()]
        return [CanReadIncidents()]

    def get_throttles(self):
        if self.action == 'triage':
            return [LookupThrottle()]
        return super().get_throttles()

    def perform_create(self, serializer):
        serializer.save(reported_by=self.request.user)

    @action(detail=True, methods=['post'])
    def assign(self, request, pk=None):
        """Send a response unit to this incident: {"unit": "<unit code>", "note": ""}."""
        from . import response_service
        from .response_views import ResponseSerializer
        unit_code = str(request.data.get('unit', '')).strip()
        if not unit_code:
            return Response({'detail': 'Say which unit to send ("unit": code).'}, status=400)
        try:
            response = response_service.assign(request, int(pk), unit_code, request.data.get('note', ''))
        except response_service.ResponseError as exc:
            return Response({'detail': exc.message}, status=exc.status)
        return Response(ResponseSerializer(response).data, status=201)

    @action(detail=False, methods=['get'])
    def live(self, request):
        """Light feed for the dashboard map: unresolved incidents with an exact position."""
        from .live import live_rows
        rows, without_position = live_rows()
        return Response({'incidents': rows, 'without_position': without_position})

    @action(detail=False, methods=['get'])
    def unresolved(self, request):
        qs = self.get_queryset().filter(is_resolved=False)
        return Response(self.get_serializer(qs, many=True).data)

    @action(detail=False, methods=['get'])
    def recent(self, request):
        cutoff = timezone.now() - timedelta(days=7)
        qs = self.get_queryset().filter(reported_at__gte=cutoff)
        return Response(self.get_serializer(qs, many=True).data)

    @action(detail=False, methods=['get'])
    def hotspots(self, request):
        by_region = (
            self.get_queryset().values('region')
            .annotate(count=Count('id')).order_by('-count')
        )
        by_type = (
            self.get_queryset().values('incident_type')
            .annotate(count=Count('id')).order_by('-count')
        )
        return Response({'by_region': list(by_region), 'by_type': list(by_type)})

    @action(detail=False, methods=['get'])
    def surges(self, request):
        """
        Regions where this week's incident volume is unusual compared with the
        previous eight weeks (explainable z-score, see incidents/analytics.py).

        This describes incident volume for resource pre-positioning. It says
        nothing about individuals and is not a crime predictor.
        """
        now = timezone.now()
        rows = Incident.objects.filter(
            reported_at__gte=now - timedelta(days=LOOKBACK_DAYS),
        ).values_list('region', 'reported_at')

        assessments = assess_regions(list(rows), now)
        only_flagged = request.query_params.get('flagged') in ('1', 'true', 'yes')
        if only_flagged:
            assessments = [a for a in assessments if a['status'] != 'normal']
        return Response({
            'generated_at': now,
            'window_days': 7,
            'baseline_weeks': 8,
            'regions': assessments,
        })

    @action(detail=False, methods=['post'])
    def triage(self, request):
        """
        POST /api/incidents/triage/   {"text": "Fire at Makola market ..."}

        Suggests an incident type, severity and region from a free-text report
        and lists recent reports in the same region that may be duplicates.
        Suggestions are explainable (matched words are returned) and always need
        a person to confirm. Nothing is saved.

        The report text is not written to the audit trail (it may name people);
        only its length and SHA-256 hash are.
        """
        text = request.data.get('text')
        if not isinstance(text, str) or not text.strip():
            return Response({'error': 'Field "text" is required.'}, status=400)
        text = text.strip()
        if len(text) > MAX_TRIAGE_CHARS:
            return Response(
                {'error': f'Text is limited to {MAX_TRIAGE_CHARS} characters.'}, status=400)

        suggestion = run_triage(text)

        window_start = timezone.now() - timedelta(hours=DUPLICATE_WINDOW_HOURS)
        recent = Incident.objects.filter(reported_at__gte=window_start, is_resolved=False)
        if suggestion['region']:
            recent = recent.filter(region=suggestion['region'])
        candidates = [
            {'id': i.id, 'description': i.description, 'region': i.region,
             'incident_type': i.incident_type, 'reported_at': i.reported_at}
            for i in recent.order_by('-reported_at')[:100]
        ]
        suggestion['possible_duplicates'] = find_duplicates(text, candidates)

        log_access(request, 'IncidentTriage', suggestion['incident_type'] or 'none',
                   text_sha256=sha256_hex(text), chars=len(text),
                   confidence=suggestion['confidence'])
        return Response(suggestion)

    # NB: the method must not be called `dispatch` - that would override
    # View.dispatch, which routes every request to the right handler.
    @action(detail=True, methods=['get'], url_path='dispatch')
    def dispatch_recommendation(self, request, pk=None):
        """
        GET /api/incidents/{id}/dispatch/

        Recommends which units should respond, nearest first. Advisory only:
        uses the station registry when one is loaded (synthetic placeholders
        otherwise), ETAs are rough, availability is as last reported
        (see incidents/dispatch.py). Nothing is sent to any unit.
        """
        incident = self.get_object()
        try:
            location = resolve_location(incident.latitude, incident.longitude, incident.region)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=400)

        units, label = load_registry()
        result = recommend_dispatch(incident.incident_type, incident.severity, location, units, label)
        result['incident_id'] = incident.pk
        log_access(request, 'DispatchView', str(incident.pk), basis=location['basis'])
        return Response(result)

    @action(detail=False, methods=['get'])
    def dispatch_preview(self, request):
        """
        GET /api/incidents/dispatch_preview/?type=FIRE&severity=HIGH&lat=6.69&lon=-1.62
        (or region=AS instead of lat/lon)

        The same recommendation for an incident that has not been recorded yet.
        """
        params = request.query_params
        try:
            location = resolve_location(params.get('lat'), params.get('lon'), params.get('region'))
        except ValueError as exc:
            return Response({'error': str(exc)}, status=400)

        incident_type = (params.get('type') or '').upper()
        severity = (params.get('severity') or 'MEDIUM').upper()
        units, label = load_registry()
        result = recommend_dispatch(incident_type, severity, location, units, label)
        log_access(request, 'DispatchPreview', incident_type or 'none', basis=location['basis'])
        return Response(result)
