from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from core.audit import log_access
from core.permissions import CanViewStolen, CanViewVehicleRecords
from core.throttles import LookupThrottle

from .models import Vehicle
from .serializers import VehicleSerializer


class VehicleViewSet(viewsets.ModelViewSet):
    """
    Vehicle records (simulated DVLA/VEDIS data).

    Access (see core/policy.py):
    - Registration lookup, full records:  DVLA_Operator, Police, System_Admin
    - Stolen / wanted lists:              Police, DVLA_Operator, NSB_Analyst, System_Admin

    Every read is written to the audit trail.
    """
    queryset = Vehicle.objects.select_related('owner').all()
    serializer_class = VehicleSerializer
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['registration_number', 'vin', 'make', 'model', 'owner__last_name']
    ordering_fields = ['registration_number', 'make', 'created_at']
    ordering = ['registration_number']

    def get_permissions(self):
        if self.action in ('stolen', 'wanted'):
            return [CanViewStolen()]
        return [CanViewVehicleRecords()]     # lookup, list, retrieve, create, update, destroy

    def get_throttles(self):
        if self.action in ('lookup_by_registration', 'list', 'retrieve', 'stolen', 'wanted'):
            return [LookupThrottle()]
        return super().get_throttles()

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        log_access(request, 'VehicleList', 'page',
                   search=request.query_params.get('search', ''),
                   page=request.query_params.get('page', '1'))
        return response

    @action(detail=False, methods=['get'])
    def stolen(self, request):
        data = self.get_serializer(self.get_queryset().filter(is_stolen=True), many=True).data
        log_access(request, 'StolenVehicleList', 'all', results=len(data))
        return Response(data)

    @action(detail=False, methods=['get'])
    def wanted(self, request):
        data = self.get_serializer(self.get_queryset().filter(is_wanted=True), many=True).data
        log_access(request, 'WantedVehicleList', 'all', results=len(data))
        return Response(data)

    @action(detail=False, methods=['get'], url_path='lookup/(?P<reg>[^/.]+)')
    def lookup_by_registration(self, request, reg=None):
        vehicle = self.get_queryset().filter(registration_number__iexact=reg).first()
        log_access(request, 'VehicleLookup', reg or '', found=vehicle is not None)
        if vehicle is None:
            return Response(
                {'verified': False, 'message': 'No vehicle found with that registration'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response({'verified': True, 'vehicle': self.get_serializer(vehicle).data})
