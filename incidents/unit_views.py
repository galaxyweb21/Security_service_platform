"""
Response-unit registry API.

    GET  /api/units/                     list (filter: ?agency=&region=&status=)
    GET  /api/units/{id}/
    POST /api/units/{id}/status/         {"status": "AVAILABLE|BUSY|OFFLINE"}

Units themselves are added and edited in the Django admin. Only the agency that
owns a unit (and System_Admin) may change its availability.
"""

from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from core import policy
from core.audit import log_access
from core.permissions import roles_permission

from rest_framework.throttling import UserRateThrottle

from . import tracking_rules as tr
from .models import ResponseUnit, UnitLocation
from .unit_registry import position_of

CanReadUnits = roles_permission('CanReadUnits', policy.UNIT_READ_ROLES)


class PositionThrottle(UserRateThrottle):
    scope = 'position'


class ResponseUnitSerializer(serializers.ModelSerializer):
    agency_display = serializers.CharField(source='get_agency_display', read_only=True)
    status_updated_by = serializers.CharField(source='status_updated_by.username', read_only=True, default=None)

    class Meta:
        model = ResponseUnit
        fields = ['id', 'code', 'agency', 'agency_display', 'name', 'region', 'latitude', 'longitude',
                  'status', 'status_updated_at', 'status_updated_by', 'is_demo']
        read_only_fields = fields


class StatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=[c[0] for c in ResponseUnit.STATUS_CHOICES])


class ResponseUnitViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ResponseUnitSerializer
    permission_classes = [CanReadUnits]

    def get_queryset(self):
        qs = ResponseUnit.objects.filter(is_active=True).select_related('status_updated_by', 'live_location')
        params = self.request.query_params
        for field in ('agency', 'region', 'status'):
            value = params.get(field)
            if value:
                qs = qs.filter(**{field: value.upper()})
        return qs

    @action(detail=False, methods=['get'], url_path='map')
    def map_points(self, request):
        """GET /api/units/map/ - every active unit, compact and unpaginated, for the dashboard map."""
        rows = []
        for u in self.get_queryset():
            pos = position_of(u)
            rows.append({'id': u.code, 'agency': u.agency, 'name': u.name, 'region': u.region,
                         'lat': pos['lat'], 'lon': pos['lon'], 'status': u.status, 'demo': u.is_demo,
                         'live': pos['source'] == 'live', 'freshness': pos['freshness'],
                         'age': pos['age'], 'accuracy': pos['accuracy'], 'trail': pos['trail']})
        log_access(request, 'UnitMap', 'all', results=len(rows))
        return Response({'count': len(rows), 'units': rows})

    @action(detail=True, methods=['post'])
    def status(self, request, pk=None):
        unit = self.get_object()
        if not policy.can_update_unit_status(request.user, unit.agency):
            return Response({'detail': 'Your role cannot change this unit\'s status.'}, status=403)
        data = StatusSerializer(data=request.data)
        data.is_valid(raise_exception=True)

        previous = unit.status
        unit.status = data.validated_data['status']
        unit.status_updated_at = timezone.now()
        unit.status_updated_by = request.user
        unit.save(update_fields=['status', 'status_updated_at', 'status_updated_by'])
        log_access(request, 'UnitStatus', unit.code, **{'from': previous, 'to': unit.status})
        return Response(self.get_serializer(unit).data)


    @action(detail=True, methods=['post'], url_path='position', throttle_classes=[PositionThrottle])
    def position(self, request, pk=None):
        """
        A responder shares the unit's position: {"lat":..,"lon":..,"accuracy":m,"speed":m/s,"heading":deg}.
        Allowed for whoever may update that unit's status (its own agency, and System_Admin).
        """
        unit = self.get_object()
        if not policy.can_update_unit_status(request.user, unit.agency):
            return Response({'detail': "Your role cannot share this unit's position."}, status=403)
        fix, error = tr.validate_fix(request.data)
        if error:
            return Response({'detail': error}, status=400)

        now = timezone.now()
        try:
            loc = unit.live_location
        except UnitLocation.DoesNotExist:
            loc = None
        prev = (loc.latitude, loc.longitude) if loc else None
        dt = (now - loc.reported_at).total_seconds() if loc else 0
        problem = tr.check_movement(prev, (fix['lat'], fix['lon']), dt)
        if problem == 'too_soon':
            return Response({'stored': False, 'reason': 'too_soon'}, status=200)
        if problem == 'jump':
            return Response({'detail': 'That position is too far from the last one to be real travel. Ignored.'},
                            status=409)

        new_session = loc is None or dt > tr.NEW_SESSION_GAP_S
        trail = [] if new_session else loc.trail
        trail = tr.update_trail(trail, fix['lat'], fix['lon'], now.timestamp())
        UnitLocation.objects.update_or_create(unit=unit, defaults={
            'latitude': fix['lat'], 'longitude': fix['lon'], 'accuracy_m': fix['accuracy'],
            'speed_mps': fix['speed'], 'heading': fix['heading'], 'reported_at': now,
            'reported_by': request.user, 'trail': trail})
        if new_session:
            log_access(request, 'UnitTrackingStart', unit.code)
        return Response({'stored': True, 'at': now.isoformat()})

    @action(detail=True, methods=['post'], url_path='position-stop')
    def position_stop(self, request, pk=None):
        """Stop sharing: the live position is deleted at once and the map goes back to the station."""
        unit = self.get_object()
        if not policy.can_update_unit_status(request.user, unit.agency):
            return Response({'detail': "Your role cannot change this unit's tracking."}, status=403)
        deleted, _ = UnitLocation.objects.filter(unit=unit).delete()
        log_access(request, 'UnitTrackingStop', unit.code, removed=deleted)
        return Response({'stopped': True})
