"""
API for wanted / stolen flag requests (the four-eyes approval workflow).

    POST /api/flag-requests/              officer asks to set or clear a flag
    GET  /api/flag-requests/              own requests (supervisors/oversight: all)
    GET  /api/flag-requests/?status=PENDING
    POST /api/flag-requests/{id}/approve/ supervisor, never the requester
    POST /api/flag-requests/{id}/reject/  supervisor, with a stated reason
    POST /api/flag-requests/{id}/cancel/  requester withdraws a pending request
    GET  /api/flag-requests/unbacked/     flags set with no approval behind them

Rules: core/flag_rules.py. Database work: core/flag_service.py.
"""

from django.utils import timezone
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from . import flag_rules, flag_service, policy
from .audit import log_access
from .flag_service import FlagError
from .models import FlagRequest
from .net import mask_pin
from .permissions import CanDecideFlags, roles_permission


class FlagRequestSerializer(serializers.ModelSerializer):
    target = serializers.SerializerMethodField()
    requested_by_username = serializers.CharField(source='requested_by.username', read_only=True)
    decided_by_username = serializers.CharField(source='decided_by.username', read_only=True, default=None)

    class Meta:
        model = FlagRequest
        fields = [
            'id', 'flag_type', 'action', 'target', 'reason', 'authority_reference', 'review_by',
            'status', 'requested_by_username', 'requested_at',
            'decided_by_username', 'decided_at', 'decision_note', 'lapsed_at',
        ]
        read_only_fields = fields

    def get_target(self, obj):
        """People's names go only to roles that may already see the wanted list."""
        request = self.context.get('request')
        if obj.person_id:
            person = obj.person
            can_name = request is not None and policy.has_any_role(request.user, policy.WANTED_VIEW_ROLES)
            return {
                'type': 'person', 'id': person.id,
                'label': person.full_name if can_name else f'Person #{person.id}',
                'ghana_card_pin_masked': mask_pin(person.ghana_card_pin),
                'region': person.region,
            }
        vehicle = obj.vehicle
        return {'type': 'vehicle', 'id': vehicle.id, 'label': vehicle.registration_number,
                'make_model': f'{vehicle.make} {vehicle.model}'}


class FlagRequestCreateSerializer(serializers.Serializer):
    flag_type = serializers.ChoiceField(choices=flag_rules.FLAG_TYPES)
    action = serializers.ChoiceField(choices=flag_rules.ACTIONS)
    target_id = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=2000)
    authority_reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    review_by = serializers.DateTimeField(required=False, allow_null=True, default=None)


class DecisionSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=2000, required=False, allow_blank=True, default='')


# Anyone who may request flags or read them; "unbacked" is for those who reconcile.
_FlagParticipants = roles_permission(
    '_FlagParticipants', policy.FLAG_REQUEST_ROLES | policy.FLAG_READ_ALL_ROLES)
_UnbackedReaders = roles_permission(
    '_UnbackedReaders', policy.FLAG_DECIDE_ROLES | {policy.OVERSIGHT, policy.ADMIN})


def _error_response(exc):
    return Response({'errors': exc.errors}, status=exc.status)


class FlagRequestViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = FlagRequestSerializer

    def get_permissions(self):
        if self.action in ('approve', 'reject'):
            return [CanDecideFlags()]
        if self.action == 'unbacked':
            return [_UnbackedReaders()]
        return [_FlagParticipants()]          # list, retrieve, create, cancel

    def get_queryset(self):
        see_all = policy.has_any_role(self.request.user, policy.FLAG_READ_ALL_ROLES)
        qs = flag_service.visible_to(self.request.user, see_all)
        wanted_status = self.request.query_params.get('status')
        if wanted_status:
            qs = qs.filter(status=wanted_status.upper())
        return qs

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        log_access(request, 'FlagRequestList', 'page', status=request.query_params.get('status', ''))
        return response

    def create(self, request):
        if not policy.has_any_role(request.user, policy.FLAG_REQUEST_ROLES):
            return Response({'detail': 'Your role cannot request flags.'}, status=403)
        data = FlagRequestCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            flag_request = flag_service.submit(request.user, **data.validated_data)
        except FlagError as exc:
            return _error_response(exc)
        return Response(self.get_serializer(flag_request).data, status=status.HTTP_201_CREATED)

    def _decide(self, request, pk, approve):
        data = DecisionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            flag_request = flag_service.decide(request.user, pk, approve, data.validated_data['note'])
        except FlagError as exc:
            return _error_response(exc)
        return Response(self.get_serializer(flag_request).data)

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        return self._decide(request, pk, True)

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        return self._decide(request, pk, False)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        try:
            flag_request = flag_service.cancel(request.user, pk)
        except FlagError as exc:
            return _error_response(exc)
        return Response(self.get_serializer(flag_request).data)

    @action(detail=False, methods=['get'])
    def unbacked(self, request):
        """Flags that are set but have no approved request behind them (should be empty)."""
        found = flag_service.unbacked_flags()
        log_access(request, 'FlagReconcile', 'unbacked', results=len(found))
        return Response({'generated_at': timezone.now(), 'count': len(found), 'flags': found})
