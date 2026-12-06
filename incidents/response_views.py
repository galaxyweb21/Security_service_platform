"""
Response tracking API.

    GET  /api/responses/?active=1            responses (open ones with ?active=1; ?incident=<id>)
    POST /api/responses/{id}/advance/        {"status": "EN_ROUTE|ON_SCENE|CLEARED|CANCELLED", "note": ""}
    POST /api/incidents/{id}/assign/         {"unit": "<unit code>", "note": ""}     (see incidents/views.py)
"""

from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from core.permissions import CanReadIncidents

from . import response_rules as rules, response_service as service
from .models import IncidentResponse
from .unit_registry import position_of


class ResponseSerializer(serializers.ModelSerializer):
    unit_code = serializers.CharField(source='unit.code', read_only=True)
    unit_name = serializers.CharField(source='unit.name', read_only=True)
    agency = serializers.CharField(source='unit.agency', read_only=True)
    unit_lat = serializers.SerializerMethodField()
    unit_lon = serializers.SerializerMethodField()
    unit_live = serializers.SerializerMethodField()
    incident_type = serializers.CharField(source='incident.incident_type', read_only=True)
    incident_lat = serializers.FloatField(source='incident.latitude', read_only=True)
    incident_lon = serializers.FloatField(source='incident.longitude', read_only=True)
    location = serializers.CharField(source='incident.location_description', read_only=True)
    status_label = serializers.SerializerMethodField()
    next = serializers.SerializerMethodField()
    timings = serializers.SerializerMethodField()
    warning = serializers.SerializerMethodField()

    class Meta:
        model = IncidentResponse
        fields = ['id', 'incident', 'incident_type', 'incident_lat', 'incident_lon', 'location',
                  'unit_code', 'unit_name', 'agency', 'unit_lat', 'unit_lon', 'unit_live', 'status', 'status_label', 'next',
                  'note', 'assigned_at', 'en_route_at', 'on_scene_at', 'cleared_at', 'timings', 'warning']
        read_only_fields = fields

    def get_unit_lat(self, obj):
        return position_of(obj.unit)['lat']

    def get_unit_lon(self, obj):
        return position_of(obj.unit)['lon']

    def get_unit_live(self, obj):
        return position_of(obj.unit)['source'] == 'live'

    def get_status_label(self, obj):
        return rules.LABELS.get(obj.status, obj.status)

    def get_next(self, obj):
        return list(rules.next_statuses(obj.status))

    def get_timings(self, obj):
        return rules.timings(obj.assigned_at, obj.en_route_at, obj.on_scene_at, obj.cleared_at)

    def get_warning(self, obj):
        return rules.stale_warning(obj.status, obj.assigned_at, obj.en_route_at, timezone.now())


class AdvanceSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=list(rules.STATUSES))
    note = serializers.CharField(required=False, allow_blank=True, max_length=200)
    happened_at = serializers.DateTimeField(required=False)     # when the officer tapped, if the update was sent late


class ResponseViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ResponseSerializer
    permission_classes = [CanReadIncidents]

    def get_queryset(self):
        qs = IncidentResponse.objects.select_related('unit', 'unit__live_location', 'incident')
        params = self.request.query_params
        if params.get('active') in ('1', 'true', 'yes'):
            qs = qs.filter(status__in=rules.OPEN_STATUSES)
        if params.get('incident', '').isdigit():
            qs = qs.filter(incident_id=int(params['incident']))
        return qs

    @action(detail=True, methods=['post'])
    def advance(self, request, pk=None):
        data = AdvanceSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            response = service.advance(request, int(pk), data.validated_data['status'], data.validated_data.get('note', ''),
                                    data.validated_data.get('happened_at'))
        except service.ResponseError as exc:
            return Response({'detail': exc.message}, status=exc.status)
        return Response(self.get_serializer(response).data)
