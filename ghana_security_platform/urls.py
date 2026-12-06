from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from core.audit_views import AuditLogViewSet
from core.dashboard_views import dashboard
from core.directions_views import route as directions_route
from core.camera_setup_views import camera_action, camera_create, camera_setup
from core.evidence_views import evidence_pack
from core.oversight_views import oversight_review
from core.session_views import session_alive
from core.timeline_views import incident_timeline
from core.tracker_sw import tracker_service_worker
from core.performance_views import performance_report
from core.report_views import incident_report
from core.shift_views import shift_report
from core.hotspot_views import hotspot_outlook
from core.camera_report_views import camera_status
from core.tracker_views import unit_tracker
from core.camera_wall_views import camera_wall
from core import twofactor_views
from core.login_views import StaffLoginView
from core.face_match_views import match_face
from core.flag_views import FlagRequestViewSet
from core.face_views import detect_face
from citizens.staff_views import CitizenReportViewSet
from core.views import api_index, healthz
from identities.views import PersonViewSet
from incidents.response_views import ResponseViewSet
from incidents.camera_views import CameraEventViewSet, CameraRegistryViewSet, heartbeat as camera_heartbeat, ingest as camera_ingest
from incidents import check_views as chk
from incidents import face_case_views as fc
from incidents.unit_views import ResponseUnitViewSet
from incidents.views import IncidentViewSet
from vehicles.views import VehicleViewSet

router = DefaultRouter()
router.register(r'persons', PersonViewSet, basename='person')
router.register(r'vehicles', VehicleViewSet, basename='vehicle')
router.register(r'incidents', IncidentViewSet, basename='incident')
router.register(r'citizen-reports', CitizenReportViewSet, basename='citizen-report')
router.register(r'units', ResponseUnitViewSet, basename='unit')
router.register(r'responses', ResponseViewSet, basename='response')
router.register(r'camera-events', CameraEventViewSet, basename='camera-event')
router.register(r'camera-registry', CameraRegistryViewSet, basename='camera-registry')
router.register(r'audit', AuditLogViewSet, basename='audit')
router.register(r'flag-requests', FlagRequestViewSet, basename='flag-request')

urlpatterns = [
    path('', api_index, name='api-index'),
    path('healthz/', healthz, name='healthz'),
    path('dashboard/', dashboard, name='dashboard'),
    path('reports/shift/', shift_report, name='shift-report'),
    path('reports/hotspots/', hotspot_outlook, name='hotspot-outlook'),
    path('incidents/<int:pk>/report/', incident_report, name='incident-report'),
    path('incidents/<int:pk>/timeline/', incident_timeline, name='incident-timeline'),
    path('incidents/<int:pk>/evidence-pack/', evidence_pack, name='evidence-pack'),
    path('security/2fa/', twofactor_views.setup, name='2fa-setup'),
    path('security/2fa/verify/', twofactor_views.verify, name='2fa-verify'),
    path('report/', include('citizens.urls')),
    path('admin/', admin.site.urls),
    path('api/', include(router.urls)),
    path('api/cameras/ingest/', camera_ingest, name='camera-ingest'),
    path('api/cameras/heartbeat/', camera_heartbeat, name='camera-heartbeat'),
    path('reports/cameras/', camera_status, name='camera-status'),
    path('reports/performance/', performance_report, name='performance-report'),
    path('reports/oversight/', oversight_review, name='oversight-review'),
    path('session/alive/', session_alive, name='session-alive'),
    path('unit/sw.js', tracker_service_worker, name='tracker-sw'),
    path('cameras/setup/', camera_setup, name='camera-setup'),
    path('cameras/setup/create/', camera_create, name='camera-create'),
    path('cameras/setup/<str:code>/<str:action>/', camera_action, name='camera-action'),
    path('unit/track/', unit_tracker, name='unit-tracker'),
    path('cameras/', camera_wall, name='camera-wall'),
    path('api/directions/', directions_route, name='directions'),
    path('api/face-sightings/', fc.sighting_ingest, name='face-sighting-ingest'),
    path('checks/', chk.page, name='checks-page'),
    path('api/check-requests/', chk.collection, name='check-requests'),
    path('api/check-requests/sources/', chk.sources, name='check-sources'),
    path('api/check-requests/nearest/', chk.nearest, name='check-nearest'),
    path('api/check-requests/<int:pk>/decide/', chk.decide, name='check-decide'),
    path('api/check-requests/<int:pk>/advance/', chk.advance, name='check-advance'),
    path('api/face-sightings/recent/', fc.recent_sightings, name='face-sightings-recent'),
    path('api/face-sightings/demo/', fc.demo_escape, name='face-sightings-demo'),
    path('face-cases/', fc.page, name='face-cases-page'),
    path('api/face-cases/', fc.case_collection, name='face-cases'),
    path('api/face-cases/waiting/', fc.waiting_for_approval, name='face-cases-waiting'),
    path('api/face-cases/<int:pk>/', fc.case_detail, name='face-case'),
    path('api/face-cases/<int:pk>/confirm/', fc.case_confirm, name='face-case-confirm'),
    path('api/face-cases/<int:pk>/request-track/', fc.case_request_track, name='face-case-request-track'),
    path('api/face-cases/<int:pk>/approve-track/', fc.case_approve_track, name='face-case-approve-track'),
    path('api/face-cases/<int:pk>/decline-track/', fc.case_decline_track, name='face-case-decline-track'),
    path('api/face-cases/<int:pk>/track/', fc.case_track, name='face-case-track'),
    path('api/face-cases/<int:pk>/close/', fc.case_close, name='face-case-close'),
    path('api/face/detect/', detect_face, name='face-detect'),
    path('api/face/match/', match_face, name='face-match'),
    # Our sign-in page takes over the DRF login URL (declared first so it wins);
    # the DRF logout and browsable-API links keep working.
    path('api-auth/login/', StaffLoginView.as_view(), name='login'),
    path('login/', StaffLoginView.as_view(), name='login-page'),
    path('api-auth/', include('rest_framework.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
