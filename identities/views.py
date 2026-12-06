from django.db.models import Count
from rest_framework import filters, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from core.audit import log_access
from core.net import mask_pin, sha256_hex
from core.permissions import CanLookupPerson, CanViewPersonRecords, CanViewWanted
from core.throttles import LookupThrottle

from .models import Person
from .serializers import PersonSerializer, normalise_pin


class PersonViewSet(viewsets.ModelViewSet):
    """
    Person records (simulated NIA data).

    Access (see core/policy.py):
    - Ghana Card PIN lookup:  NIA_Operator, Police, System_Admin
    - Wanted persons list:    Police, NSB_Analyst, System_Admin
    - Full person records:    Police, System_Admin

    Every read of person data is written to the audit trail.
    """
    queryset = Person.objects.annotate(vehicle_total=Count('vehicles'))
    serializer_class = PersonSerializer
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['first_name', 'last_name', 'ghana_card_pin']
    ordering_fields = ['last_name', 'created_at']
    ordering = ['last_name']

    def get_permissions(self):
        if self.action == 'search_by_pin':
            return [CanLookupPerson()]
        if self.action == 'wanted':
            return [CanViewWanted()]
        return [CanViewPersonRecords()]      # list, retrieve, create, update, destroy

    def get_throttles(self):
        # Walking the PIN space or paging through records should be slow and noisy.
        if self.action in ('search_by_pin', 'list', 'retrieve', 'wanted'):
            return [LookupThrottle()]
        return super().get_throttles()

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        log_access(request, 'PersonList', 'page',
                   search=request.query_params.get('search', ''),
                   page=request.query_params.get('page', '1'))
        return response

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        log_access(request, 'PersonView', str(kwargs.get(self.lookup_field, '')))
        return response

    @action(detail=False, methods=['get'])
    def wanted(self, request):
        qs = self.get_queryset().filter(is_wanted=True)
        data = self.get_serializer(qs, many=True).data
        log_access(request, 'WantedList', 'all', results=len(data))
        return Response(data)

    @action(detail=False, methods=['get'])
    def search_by_pin(self, request):
        raw = request.query_params.get('pin', '')
        if not raw:
            return Response({'error': 'PIN parameter required'}, status=400)

        pin = normalise_pin(raw)
        if pin is None:
            log_access(request, 'PersonLookup', 'invalid-format', pin_sha256=sha256_hex(raw.strip()))
            return Response({'error': 'PIN must look like GHA-XXXXXXXXX-X'}, status=400)

        # The audit line holds a masked PIN and a hash, never the full number.
        person = self.get_queryset().filter(ghana_card_pin=pin).first()
        log_access(request, 'PersonLookup', mask_pin(pin),
                   pin_sha256=sha256_hex(pin), found=person is not None)

        if person is None:
            return Response({'verified': False, 'message': 'No person found'})
        return Response({'verified': True, 'person': self.get_serializer(person).data})
