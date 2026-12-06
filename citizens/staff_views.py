"""
Responder side of citizen reports.

    GET  /api/citizen-reports/                  list (?status=NEW|ACKNOWLEDGED|PROMOTED|REJECTED)
    GET  /api/citizen-reports/{id}/
    POST /api/citizen-reports/{id}/acknowledge/
    POST /api/citizen-reports/{id}/reject/      {"note": "reason shown to the citizen"}
    POST /api/citizen-reports/{id}/promote/     {"incident_type": "...", "severity": "..."} (both optional)

Every role that can read incidents can read reports. Only roles that can write incidents
can act on them. Reporter contact details are shown only to those roles, and never when
the citizen chose to stay anonymous to responders (the platform still knows who it was,
for abuse control). Reading contact details is written to the audit trail.
"""

from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from django.http import HttpResponse
from rest_framework.response import Response

from core import policy
from core.audit import log_access
from core.permissions import roles_permission
from core.regions import REGION_NAMES

from . import rules, services
from .models import CitizenReport

CanReadReports = roles_permission('CanReadCitizenReports', policy.INCIDENT_READ_ROLES)


class CitizenReportSerializer(serializers.ModelSerializer):
    region_name = serializers.SerializerMethodField()
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    accuracy_label = serializers.SerializerMethodField()
    near = serializers.SerializerMethodField()
    suggested_type = serializers.SerializerMethodField()
    triage_confidence = serializers.SerializerMethodField()
    reporter = serializers.SerializerMethodField()
    photos = serializers.SerializerMethodField()
    written_at = serializers.SerializerMethodField()

    class Meta:
        model = CitizenReport
        fields = ['id', 'reference', 'category', 'description', 'is_emergency', 'region', 'region_name',
                  'latitude', 'longitude', 'accuracy_m', 'accuracy_label', 'location_source', 'address_hint',
                  'near', 'status', 'status_display', 'suggested_severity', 'suggested_type', 'triage_confidence',
                  'corroboration_count', 'incident', 'public_note', 'created_at', 'reporter', 'photos', 'written_at']
        read_only_fields = fields

    def get_region_name(self, obj):
        return REGION_NAMES.get(obj.region, obj.region)

    def get_accuracy_label(self, obj):
        return rules.accuracy_label(obj.accuracy_m) if obj.location_source != 'ADDRESS' else 'no coordinates'

    def get_near(self, obj):
        if obj.latitude is None:
            return None
        name, km = rules.nearest_place(obj.latitude, obj.longitude)
        return {'place': name, 'km': km} if name else None

    def get_suggested_type(self, obj):
        return (obj.triage or {}).get('incident_type')

    def get_triage_confidence(self, obj):
        return (obj.triage or {}).get('confidence')

    def get_written_at(self, obj):
        return (obj.triage or {}).get('written_at')

    def get_photos(self, obj):
        return list(obj.photos.values_list('id', flat=True))

    def get_reporter(self, obj):
        user = self.context['request'].user
        if obj.anonymous_to_responders or not obj.reporter:
            return {'anonymous': True}
        if not policy.has_any_role(user, policy.INCIDENT_WRITE_ROLES):
            return {'hidden': True}
        p = obj.reporter
        return {'name': p.full_name, 'phone': p.phone,
                'id': rules.mask_id_display(p.id_type, p.id_last4),
                'id_check': 'verified' if p.id_verification == 'VERIFIED' else 'self-declared, not verified'}


class CitizenReportViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = CitizenReportSerializer
    permission_classes = [CanReadReports]

    def get_queryset(self):
        qs = CitizenReport.objects.filter(duplicate_of__isnull=True).select_related('reporter').prefetch_related('photos')
        status = self.request.query_params.get('status')
        if status:
            qs = qs.filter(status=status.upper())
        return qs

    def _can_act(self, request):
        return policy.has_any_role(request.user, policy.INCIDENT_WRITE_ROLES)

    def list(self, request, *args, **kwargs):
        log_access(request, 'CitizenReports', 'list', status=request.query_params.get('status', ''))
        return super().list(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        log_access(request, 'CitizenReports', 'view', reference=response.data.get('reference', ''))
        return response

    def _act(self, request, pk, name, fn):
        if not self._can_act(request):
            return Response({'detail': 'Your role cannot act on citizen reports.'}, status=403)
        report = self.get_object()
        try:
            fn(report)
        except services.ServiceError as exc:
            return Response({'errors': exc.errors}, status=exc.status)
        log_access(request, 'CitizenReportAction', report.reference, action=name)
        return Response(self.get_serializer(report).data)

    @action(detail=True, methods=['get'], url_path=r'photo/(?P<photo_id>[0-9]+)')
    def photo(self, request, pk=None, photo_id=None):
        """The cleaned photo itself. Every view is audited. Served as a download-safe image, never as a page."""
        report = self.get_object()
        photo = report.photos.filter(pk=photo_id).first()
        if photo is None:
            return Response({'detail': 'No such photo.'}, status=404)
        log_access(request, 'CitizenPhotoView', report.reference, photo=photo.pk, sha256=photo.sha256[:16])
        resp = HttpResponse(bytes(photo.data), content_type='image/jpeg')
        resp['X-Content-Type-Options'] = 'nosniff'
        resp['Cache-Control'] = 'private, no-store'
        resp['Content-Security-Policy'] = "default-src 'none'; img-src 'self'; sandbox"
        resp['Content-Disposition'] = 'inline; filename="report-%s-%s.jpg"' % (report.reference, photo.pk)
        return resp

    @action(detail=True, methods=['post'])
    def acknowledge(self, request, pk=None):
        return self._act(request, pk, 'acknowledge', lambda r: services.acknowledge(r, request.user))

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        return self._act(request, pk, 'reject', lambda r: services.reject(r, request.user, request.data.get('note')))

    @action(detail=True, methods=['post'])
    def promote(self, request, pk=None):
        return self._act(request, pk, 'promote', lambda r: services.promote(
            r, request.user, request.data.get('incident_type'), request.data.get('severity')))
