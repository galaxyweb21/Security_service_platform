"""
Read-only audit trail API for the Oversight role.

Before this, the Oversight role ("read-only access to audit trail") had no
way to read anything: it was not a staff user, so it could not open the admin,
and no API endpoint accepted it. This gives independent oversight a proper,
filterable, read-only window onto the platform's own audit entries.

    GET /api/audit/?kind=FaceMatch&actor=police_demo&since=2026-11-01&until=2026-11-30

`kind` is the audit entry prefix: FaceMatch, FaceQuery, PersonLookup,
PersonList, PersonView, WantedList, VehicleLookup, VehicleList,
StolenVehicleList, WantedVehicleList, AccessDenied, FailedLogin, AuditView.

Reading the audit trail is itself audited ("who watches the watchers").
"""

from datetime import datetime

from auditlog.models import LogEntry
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .audit import log_access
from .auditlog_compat import read_text
from .audit_seals import verify_trail
from .permissions import CanReadAuditTrail


class AuditEntrySerializer(serializers.ModelSerializer):
    actor_username = serializers.CharField(source='actor.username', read_only=True, default=None)
    action_display = serializers.CharField(source='get_action_display', read_only=True)
    changes_text = serializers.SerializerMethodField()

    def get_changes_text(self, obj):
        return read_text(obj)

    class Meta:
        model = LogEntry
        fields = [
            'id', 'timestamp', 'actor_username', 'action', 'action_display',
            'object_repr', 'changes_text',
        ]
        read_only_fields = fields


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AuditEntrySerializer
    permission_classes = [CanReadAuditTrail]

    def get_queryset(self):
        qs = LogEntry.objects.select_related('actor').order_by('-timestamp')
        params = self.request.query_params

        kind = params.get('kind')
        if kind:
            qs = qs.filter(object_repr__startswith=kind + '[')
        actor = params.get('actor')
        if actor:
            qs = qs.filter(actor__username=actor)

        since = _parse_when(params.get('since'))
        if since is not None:
            qs = qs.filter(timestamp__gte=since)
        until = _parse_when(params.get('until'))
        if until is not None:
            qs = qs.filter(timestamp__lte=until)
        return qs

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        params = request.query_params
        log_access(
            request, 'AuditView', 'list',
            kind=params.get('kind', ''), actor=params.get('actor', ''),
            since=params.get('since', ''), until=params.get('until', ''),
        )
        return response

    @action(detail=False, methods=['get'])
    def verify(self, request):
        """
        GET /api/audit/verify/?expected_last_hash=<hash recorded off-box>

        Recomputes the sealed hash chain and reports whether any sealed audit
        entry was edited, deleted or inserted. See core/audit_chain.py.
        """
        result = verify_trail(expected_last_hash=request.query_params.get('expected_last_hash') or None)
        log_access(request, 'AuditVerify', 'chain', intact=result['intact'],
                   problems=len(result['problems']))
        return Response(result)


def _parse_when(raw):
    """Accept 2026-11-01 or a full ISO datetime; ignore anything else."""
    if not raw:
        return None
    try:
        moment = parse_datetime(raw)
        if moment is not None:
            return moment if timezone.is_aware(moment) else timezone.make_aware(moment)
        day = parse_date(raw)
    except ValueError:          # well-formed but impossible, e.g. 2026-13-45
        return None
    if day is not None:
        return timezone.make_aware(datetime(day.year, day.month, day.day))
    return None
