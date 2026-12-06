"""
Camera alert tests (need Django):  python manage.py test incidents.tests.test_cameras
"""

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from core import policy
from core.tests.test_api_security import make_user
from incidents import camera_rules as rules
from incidents.models import Camera, CameraEvent, Incident


def iso(seconds_ago=5):
    return (timezone.now() - timedelta(seconds=seconds_ago)).isoformat()


class CameraTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.key = rules.new_key()
        self.cam = Camera.objects.create(code='CAM-T1', name='Test Junction', region='GA',
                                         latitude=5.6037, longitude=-0.1870, key_hash=rules.hash_key(self.key))
        self.cop = make_user('cam_cop', policy.POLICE)
        self.sup = make_user('cam_sup', policy.SUPERVISOR)
        self.nia = make_user('cam_nia', policy.NIA)

    def send(self, key=None, **body):
        payload = {'camera': 'CAM-T1', 'kind': 'FIRE_SMOKE', 'confidence': 0.9, 'detected_at': iso()}
        payload.update(body)
        return self.client.post('/api/cameras/ingest/', payload, content_type='application/json',
                                HTTP_X_CAMERA_KEY=key if key is not None else self.key)


class IngestTests(CameraTestCase):
    def test_valid_detection_is_queued_and_creates_no_incident(self):
        r = self.send()
        self.assertEqual(r.status_code, 202)
        self.assertEqual(r.json()['outcome'], 'queued')
        self.assertEqual(CameraEvent.objects.get().status, 'PENDING')
        self.assertEqual(Incident.objects.count(), 0)            # a camera never creates an incident alone
        self.cam.refresh_from_db()
        self.assertIsNotNone(self.cam.last_seen_at)

    def test_wrong_key_unknown_camera_and_retired_camera_look_the_same(self):
        for r in (self.send(key='gsp_cam_nope'), self.send(camera='CAM-NOPE'), self.send(key='')):
            self.assertEqual(r.status_code, 401)
            self.assertEqual(r.json()['detail'], 'Camera not recognised.')
        Camera.objects.update(is_active=False)
        self.assertEqual(self.send().status_code, 401)
        self.assertEqual(CameraEvent.objects.count(), 0)

    def test_low_confidence_is_discarded(self):
        r = self.send(confidence=0.2)
        self.assertEqual(r.json()['outcome'], 'ignored')
        self.assertEqual(CameraEvent.objects.count(), 0)

    def test_bad_payloads(self):
        self.assertEqual(self.send(kind='ROBBERY').status_code, 400)
        self.assertEqual(self.send(detected_at='yesterday').status_code, 400)
        self.assertEqual(self.send(detected_at=iso(7200)).status_code, 400)

    def test_repeat_detections_merge(self):
        self.send()
        r = self.send(confidence=0.95)
        self.assertEqual(r.json()['outcome'], 'merged')
        e = CameraEvent.objects.get()
        self.assertEqual((e.sightings, e.confidence), (2, 0.95))

    def test_rate_limit(self):
        for _ in range(rules.INGEST_PER_MINUTE):
            self.send(confidence=0.2)
        self.assertEqual(self.send(confidence=0.2).status_code, 429)

    def test_session_login_is_not_needed_or_used(self):
        self.client.force_login(self.cop)
        self.assertEqual(self.send(key='bad').status_code, 401)


class ReviewTests(CameraTestCase):
    def queue(self, **kw):
        self.send(**kw)
        return CameraEvent.objects.latest('id')

    def test_confirm_creates_incident_at_camera_location(self):
        ev = self.queue()
        self.client.force_login(self.cop)
        r = self.client.post(f'/api/camera-events/{ev.pk}/confirm/', {}, content_type='application/json')
        self.assertEqual(r.status_code, 200)
        inc = Incident.objects.get()
        self.assertEqual((inc.incident_type, inc.region, inc.latitude), ('FIRE', 'GA', 5.6037))
        self.assertIn('cam_cop', inc.description)
        ev.refresh_from_db()
        self.assertEqual((ev.status, ev.incident_id), ('CONFIRMED', inc.pk))
        again = self.client.post(f'/api/camera-events/{ev.pk}/confirm/', {}, content_type='application/json')
        self.assertEqual(again.status_code, 409)
        self.assertEqual(Incident.objects.count(), 1)

    def test_operator_can_override_type_and_severity(self):
        ev = self.queue()
        self.client.force_login(self.cop)
        self.client.post(f'/api/camera-events/{ev.pk}/confirm/', {'incident_type': 'CRIME', 'severity': 'LOW'},
                         content_type='application/json')
        inc = Incident.objects.get()
        self.assertEqual((inc.incident_type, inc.severity), ('CRIME', 'LOW'))

    def test_dismiss_needs_a_reason(self):
        ev = self.queue()
        self.client.force_login(self.cop)
        bad = self.client.post(f'/api/camera-events/{ev.pk}/dismiss/', {'reason': ' '}, content_type='application/json')
        self.assertEqual(bad.status_code, 400)
        ok = self.client.post(f'/api/camera-events/{ev.pk}/dismiss/', {'reason': 'headlights'}, content_type='application/json')
        self.assertEqual(ok.status_code, 200)
        ev.refresh_from_db()
        self.assertEqual((ev.status, ev.review_note), ('DISMISSED', 'headlights'))
        self.assertEqual(Incident.objects.count(), 0)

    def test_roles(self):
        ev = self.queue()
        self.client.force_login(self.sup)                              # may look, not decide
        self.assertEqual(self.client.get('/api/camera-events/').status_code, 200)
        self.assertEqual(self.client.post(f'/api/camera-events/{ev.pk}/confirm/', {}, content_type='application/json').status_code, 403)
        self.client.force_login(self.nia)                              # may not even look
        self.assertEqual(self.client.get('/api/camera-events/').status_code, 403)
        self.client.logout()
        self.assertIn(self.client.get('/api/camera-events/').status_code, (401, 403))
        self.assertEqual(Incident.objects.count(), 0)

    def test_listing_filters_by_status(self):
        self.queue()
        self.client.force_login(self.cop)
        body = self.client.get('/api/camera-events/?status=PENDING').json()
        rows = body['results'] if isinstance(body, dict) else body
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['camera_name'], 'Test Junction')
        self.assertEqual(rows[0]['kind_label'], 'Fire or smoke')
        none = self.client.get('/api/camera-events/?status=CONFIRMED').json()
        self.assertEqual(len(none['results'] if isinstance(none, dict) else none), 0)


class TrackingTests(CameraTestCase):
    def test_track_follows_a_confirmed_incident_across_cameras(self):
        cam2 = Camera.objects.create(code='CAM-T2', name='Second Street', region='GA', latitude=5.61,
                                     longitude=-0.19, key_hash=rules.hash_key('gsp_cam_second'))
        self.send(kind='COLLISION', track_id='veh-1')
        ev = CameraEvent.objects.get()
        self.client.force_login(self.cop)
        self.client.post(f'/api/camera-events/{ev.pk}/confirm/', {}, content_type='application/json')
        self.client.logout()

        r = self.client.post('/api/cameras/ingest/', {'camera': 'CAM-T2', 'kind': 'COLLISION', 'confidence': 0.8,
                             'detected_at': iso(), 'track_id': 'veh-1'}, content_type='application/json',
                             HTTP_X_CAMERA_KEY='gsp_cam_second')
        self.assertEqual(r.json()['outcome'], 'linked')
        linked = CameraEvent.objects.get(camera=cam2)
        self.assertEqual((linked.status, linked.incident_id), ('LINKED', Incident.objects.get().pk))
        self.assertEqual(Incident.objects.count(), 1)               # still just the one incident

        self.client.force_login(self.cop)
        tracks = self.client.get('/api/camera-events/tracks/').json()
        self.assertEqual(len(tracks), 1)
        self.assertEqual([p['camera'] for p in tracks[0]['points']], ['Test Junction', 'Second Street'])

    def test_unknown_track_is_just_queued_for_review(self):
        self.send(track_id='veh-9')
        self.assertEqual(self.send(track_id='veh-9').json()['outcome'], 'merged')
        self.assertEqual(Incident.objects.count(), 0)

    def test_resolved_incident_no_longer_collects_sightings(self):
        self.send(track_id='veh-2')
        ev = CameraEvent.objects.get()
        self.client.force_login(self.cop)
        self.client.post(f'/api/camera-events/{ev.pk}/confirm/', {}, content_type='application/json')
        Incident.objects.update(is_resolved=True)
        self.client.logout()
        CameraEvent.objects.update(received_at=timezone.now() - timedelta(minutes=10))
        self.assertEqual(self.send(track_id='veh-2').json()['outcome'], 'queued')


class CommandTests(TestCase):
    def test_register_shows_key_once_and_stores_only_hash(self):
        from io import StringIO
        from django.core.management import call_command
        out = StringIO()
        call_command('register_camera', 'CAM-X', '--name', 'X', '--region', 'AS', '--lat', '6.69', '--lon', '-1.62', stdout=out)
        key = [ln.strip() for ln in out.getvalue().splitlines() if ln.strip().startswith('gsp_cam_')][0]
        cam = Camera.objects.get(code='CAM-X')
        self.assertNotIn(key, cam.key_hash)
        self.assertTrue(rules.key_matches(key, cam.key_hash))

    def test_outside_ghana_refused(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        with self.assertRaises(CommandError):
            call_command('register_camera', 'CAM-Y', '--name', 'Y', '--region', 'AS', '--lat', '51.5', '--lon', '-0.1')


class HealthTests(CameraTestCase):
    def beat(self, key=None, camera='CAM-T1'):
        return self.client.post('/api/cameras/heartbeat/', {'camera': camera}, content_type='application/json',
                                HTTP_X_CAMERA_KEY=key if key is not None else self.key)

    def test_heartbeat_updates_last_seen_and_checks_key(self):
        self.assertEqual(self.beat().status_code, 200)
        self.cam.refresh_from_db()
        self.assertIsNotNone(self.cam.last_seen_at)
        self.assertEqual(self.beat(key='gsp_cam_wrong').status_code, 401)
        self.assertEqual(self.beat(camera='CAM-NOPE').status_code, 401)

    def test_status_page_roles_and_content(self):
        self.send()
        self.client.force_login(self.sup)
        r = self.client.get('/reports/cameras/?days=7')
        self.assertContains(r, 'Camera health and detector accuracy')
        self.assertContains(r, 'CAM-T1')
        self.client.force_login(self.nia)
        self.assertEqual(self.client.get('/reports/cameras/').status_code, 403)

    def test_page_reports_accuracy_after_decisions(self):
        self.send()
        ev = CameraEvent.objects.get()
        self.client.force_login(self.cop)
        self.client.post(f'/api/camera-events/{ev.pk}/dismiss/', {'reason': 'false alarm'}, content_type='application/json')
        r = self.client.get('/reports/cameras/')
        self.assertContains(r, 'too few to judge')

    def test_escalation_runs_once_per_alert(self):
        from io import StringIO
        from django.core.management import call_command
        self.send()
        CameraEvent.objects.update(received_at=timezone.now() - timedelta(minutes=30))
        out = StringIO()
        call_command('escalate_camera_alerts', stdout=out)
        self.assertIn('Escalated 1', out.getvalue())
        out = StringIO()
        call_command('escalate_camera_alerts', stdout=out)
        self.assertIn('Escalated 0', out.getvalue())


class RegistryTests(CameraTestCase):
    def setUp(self):
        super().setUp()
        self.cam.view_url = 'http://127.0.0.1:8081/stream'
        self.cam.save()

    def listing(self):
        return self.client.get('/api/camera-registry/').json()['cameras']

    def test_list_shows_health_and_waiting_alerts(self):
        self.send()
        self.client.force_login(self.cop)
        row = self.listing()[0]
        self.assertEqual((row['code'], row['state'], row['waiting']), ('CAM-T1', 'online', 1))
        self.assertTrue(row['viewable'])
        self.assertNotIn('view_url', row)                      # the address is only released by `watch`
        self.assertNotIn('key_hash', row)

    def test_supervisor_sees_cameras_but_cannot_watch(self):
        self.client.force_login(self.sup)
        self.assertFalse(self.listing()[0]['viewable'])
        r = self.client.post('/api/camera-registry/CAM-T1/watch/', {}, content_type='application/json')
        self.assertEqual(r.status_code, 403)

    def test_other_roles_see_nothing(self):
        self.client.force_login(self.nia)
        self.assertEqual(self.client.get('/api/camera-registry/').status_code, 403)
        self.assertEqual(self.client.post('/api/camera-registry/CAM-T1/watch/', {}, content_type='application/json').status_code, 403)
        self.client.logout()
        self.assertIn(self.client.get('/api/camera-registry/').status_code, (401, 403))

    def test_watch_returns_address_and_is_audited(self):
        from auditlog.models import LogEntry
        self.client.force_login(self.cop)
        r = self.client.post('/api/camera-registry/CAM-T1/watch/', {}, content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.json()['url'], r.json()['mode']), ('http://127.0.0.1:8081/stream', 'mjpeg'))
        self.assertTrue(any('CameraView' in x for x in LogEntry.objects.values_list('object_repr', flat=True)))

    def test_watch_unknown_retired_or_unconfigured(self):
        self.client.force_login(self.cop)
        post = lambda code: self.client.post(f'/api/camera-registry/{code}/watch/', {}, content_type='application/json')   # noqa: E731
        self.assertEqual(post('CAM-NOPE').status_code, 404)
        Camera.objects.filter(pk=self.cam.pk).update(view_url='')
        self.assertEqual(post('CAM-T1').status_code, 404)
        Camera.objects.filter(pk=self.cam.pk).update(view_url='http://x/y', is_active=False)
        self.assertEqual(post('CAM-T1').status_code, 404)

    def test_wall_page_roles(self):
        self.client.force_login(self.sup)
        self.assertContains(self.client.get('/cameras/'), 'Cameras')
        self.client.force_login(self.nia)
        self.assertEqual(self.client.get('/cameras/').status_code, 403)

    def test_ingest_and_heartbeat_routes_still_work(self):
        self.assertEqual(self.send().status_code, 202)
        r = self.client.post('/api/cameras/heartbeat/', {'camera': 'CAM-T1'}, content_type='application/json',
                             HTTP_X_CAMERA_KEY=self.key)
        self.assertEqual(r.status_code, 200)

    def test_register_command_validates_view_url(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        call_command('register_camera', 'CAM-T1', '--view-url', 'http://10.0.0.5:8080/live', '--view-mode', 'snapshot')
        self.cam.refresh_from_db()
        self.assertEqual((self.cam.view_url, self.cam.view_mode), ('http://10.0.0.5:8080/live', 'snapshot'))
        with self.assertRaises(CommandError):
            call_command('register_camera', 'CAM-T1', '--view-url', 'rtsp://10.0.0.5/live')


class CaptureAuditTests(CameraTestCase):
    """Saving a snapshot/recording happens in the browser; the server only records that it happened."""

    def test_capture_is_audited_and_validated(self):
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.filter(groups__name='Police').first()
        if user is None:
            self.skipTest('no Police user in this fixture')
        self.client.force_login(user)
        url = '/api/camera-registry/LOCAL/capture/'
        self.assertEqual(self.client.post(url, {'kind': 'snapshot'}, content_type='application/json').status_code, 200)
        self.assertEqual(self.client.post(url, {'kind': 'bogus'}, content_type='application/json').status_code, 400)
        self.assertEqual(self.client.post('/api/camera-registry/NOPE-1/capture/', {'kind': 'snapshot'},
                                          content_type='application/json').status_code, 404)

    def test_anonymous_cannot_log_captures(self):
        r = self.client.post('/api/camera-registry/LOCAL/capture/', {'kind': 'snapshot'}, content_type='application/json')
        self.assertIn(r.status_code, (401, 403))


class PossibleLinksTests(CameraTestCase):
    def test_endpoint_returns_caution_and_requires_login(self):
        self.assertIn(self.client.get('/api/camera-events/possible-links/').status_code, (401, 403))
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.filter(groups__name='Police').first()
        if user is None:
            self.skipTest('no Police user in this fixture')
        self.client.force_login(user)
        r = self.client.get('/api/camera-events/possible-links/')
        self.assertEqual(r.status_code, 200)
        self.assertIn('not an identification', r.json()['caution'])
        self.assertEqual(r.json()['chains'], [])
