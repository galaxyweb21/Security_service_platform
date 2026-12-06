"""
Integration tests for face cases and tracking (synthetic data only). Need Django:

    python manage.py test incidents.tests.test_face_cases
"""

import io
from datetime import timedelta

from auditlog.models import LogEntry
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.utils import timezone

from core import face_tracking as ft
from core.tests.test_api_security import SecurityTestCase, make_person, make_user
from identities.models import FaceEmbedding, Person, RegistryDetail, generate_synthetic_embedding
from incidents import camera_rules as rules
from incidents.models import Camera, FaceCase, FaceSighting


def person_with_face(n, wanted=False):
    p = make_person(pin='GHA-%09d-%d' % (100000000 + n, n % 10), wanted=wanted)
    p.first_name = 'Person%d' % n
    p.save()
    emb = generate_synthetic_embedding('face-test-%d' % n)
    FaceEmbedding.objects.create(person=p, embedding=emb)
    RegistryDetail.objects.create(person=p, house_address='%d Test Street' % n, digital_address='GA-123-%04d' % n,
                                  phone='+233 20 000 0000', fingerprint_ref='SYN-FP-1', photo_ref='SYN-PH-1')
    return p, emb


class FaceCaseTests(SecurityTestCase):
    def setUp(self):
        super().setUp()
        self.suspect, self.suspect_emb = person_with_face(1)
        for n in (2, 3, 4):
            person_with_face(n)
        self.probe = ft.demo_noisy(self.suspect_emb, 'probe')
        self.key = rules.new_key()
        self.cam1 = Camera.objects.create(code='CAM-F1', name='Makola Junction', region='GA', latitude=5.5500, longitude=-0.2100,
                                          key_hash=rules.hash_key(self.key))
        self.cam2 = Camera.objects.create(code='CAM-F2', name='Kaneshie Market', region='GA', latitude=5.5700, longitude=-0.2300,
                                          key_hash=rules.hash_key(self.key))

    def open_case(self, **over):
        body = {'case_ref': 'CR-2026-0042', 'reason': 'Armed robbery at Makola market, suspect on CCTV', 'embedding': self.probe}
        body.update(over)
        return self.client.post('/api/face-cases/', body, format='json')

    def confirm(self, case_id, **over):
        body = {'person_id': self.suspect.id, 'note': 'Same scar above the left eyebrow and ear shape.',
                'saw_footage': True, 'saw_registry': True}
        body.update(over)
        return self.client.post('/api/face-cases/%d/confirm/' % case_id, body, format='json')

    def ingest(self, camera, embedding, minutes_ago, key=None):
        when = (timezone.now() - timedelta(minutes=minutes_ago)).isoformat()
        return self.client.post('/api/face-sightings/', {'camera': camera.code, 'embedding': embedding, 'detected_at': when},
                                format='json', HTTP_X_CAMERA_KEY=key or self.key)

    # ---- who may do what ----
    def test_anonymous_and_other_roles_are_refused(self):
        self.assertIn(self.client.post('/api/face-cases/', {}, format='json').status_code, (401, 403))
        for role in ('GNFS', 'NADMO', 'Police_Supervisor', 'Oversight', 'NIA_Operator'):
            self.login(role)
            self.assertEqual(self.open_case().status_code, 403, role)

    def test_demo_escape_button_creates_simulated_sightings_for_authorised_roles_only(self):
        self.client.logout()
        self.assertIn(self.client.post('/api/face-sightings/demo/').status_code, (401, 403))
        self.login('NADMO')
        self.assertEqual(self.client.post('/api/face-sightings/demo/').status_code, 403)
        self.client.force_login(make_user('police_demo_btn', 'Police'))
        before = FaceSighting.objects.count()
        r = self.client.post('/api/face-sightings/demo/')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertGreater(FaceSighting.objects.count(), before)
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='FaceDemoEscape[').exists())

    def test_demo_escape_is_refused_outside_a_demo_environment_and_when_the_feature_is_off(self):
        self.login('Police')
        with override_settings(DEMO_ENVIRONMENT=False):
            before = FaceSighting.objects.count()
            self.assertEqual(self.client.post('/api/face-sightings/demo/').status_code, 403)
            self.assertEqual(FaceSighting.objects.count(), before)
        with override_settings(FACE_TRACKING_ENABLED=False):
            self.assertEqual(self.client.post('/api/face-sightings/demo/').status_code, 404)

    def test_feature_switch_turns_everything_off(self):
        self.login('Police')
        with override_settings(FACE_TRACKING_ENABLED=False):
            self.assertEqual(self.open_case().status_code, 404)
            self.assertEqual(self.ingest(self.cam1, self.probe, 1).status_code, 404)

    # ---- opening a case ----
    def test_open_case_lists_masked_candidates_without_names_and_is_audited(self):
        self.login('Police')
        r = self.open_case()
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertEqual(body['candidates'][0]['person_id'], self.suspect.id)
        self.assertIn('*****', body['candidates'][0]['ghana_card'])
        text = r.content.decode()
        self.assertNotIn('Person1', text)
        self.assertNotIn('Test Street', text)
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='FaceCaseOpen[').exists())

    def test_open_case_needs_reference_reason_and_a_real_embedding(self):
        self.login('Police')
        self.assertEqual(self.open_case(case_ref='x').status_code, 400)
        self.assertEqual(self.open_case(reason='short').status_code, 400)
        self.assertEqual(self.open_case(embedding=[0.1] * 5).status_code, 400)
        self.assertEqual(self.open_case(embedding=None).status_code, 400)
        self.assertEqual(FaceCase.objects.count(), 0)

    # ---- confirming ----
    def test_confirming_returns_the_registry_record_and_only_once(self):
        self.login('Police')
        case_id = self.open_case().json()['case']['id']
        r = self.confirm(case_id)
        self.assertEqual(r.status_code, 200, r.content)
        person = r.json()['person']
        self.assertEqual(person['name'], 'Person1 Test')
        self.assertEqual(person['house_address'], '1 Test Street')
        self.assertTrue(person['fingerprint_on_file'])
        self.assertEqual(self.confirm(case_id).status_code, 409)
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='FaceCaseConfirm[').exists())

    def test_confirming_needs_both_comparisons_a_note_and_a_listed_person(self):
        self.login('Police')
        case_id = self.open_case().json()['case']['id']
        self.assertEqual(self.confirm(case_id, saw_registry=False).status_code, 400)
        self.assertEqual(self.confirm(case_id, note='ok').status_code, 400)
        outsider, _ = person_with_face(9)
        self.assertEqual(self.confirm(case_id, person_id=outsider.id).status_code, 400)
        self.assertEqual(FaceCase.objects.get(pk=case_id).status, 'OPEN')

    def test_another_officer_cannot_open_or_confirm_my_case(self):
        self.login('Police')
        case_id = self.open_case().json()['case']['id']
        self.client.force_login(make_user('other_cop', 'Police'))
        self.assertEqual(self.client.get('/api/face-cases/%d/' % case_id).status_code, 403)
        self.assertEqual(self.confirm(case_id).status_code, 403)

    # ---- tracking needs a second person ----
    def confirmed_case(self, role='Police'):
        self.login(role)
        case_id = self.open_case().json()['case']['id']
        self.confirm(case_id)
        return case_id

    def test_tracking_cannot_be_requested_before_confirmation(self):
        self.login('Police')
        case_id = self.open_case().json()['case']['id']
        r = self.client.post('/api/face-cases/%d/request-track/' % case_id, {'reason': 'Suspect fled towards Kaneshie'}, format='json')
        self.assertEqual(r.status_code, 409)

    def test_the_person_who_asked_cannot_approve_and_a_supervisor_can(self):
        case_id = self.confirmed_case('System_Admin')
        url = '/api/face-cases/%d/' % case_id
        self.assertEqual(self.client.post(url + 'request-track/', {'reason': 'x'}, format='json').status_code, 400)
        self.assertEqual(self.client.post(url + 'request-track/', {'reason': 'Suspect fled towards Kaneshie market'}, format='json').status_code, 200)
        self.assertEqual(self.client.post(url + 'approve-track/', {}, format='json').status_code, 403)   # same person
        self.assertEqual(self.client.get(url + 'track/').status_code, 409)                              # not approved yet
        self.client.force_login(make_user('sup_one', 'Police_Supervisor'))
        waiting = self.client.get('/api/face-cases/waiting/').json()['results']
        self.assertEqual([w['id'] for w in waiting], [case_id])
        self.assertNotIn('Person1', str(waiting))
        r = self.client.post(url + 'approve-track/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        case = FaceCase.objects.get(pk=case_id)
        self.assertEqual(case.status, 'TRACKING')
        self.assertTrue(timezone.now() < case.track_until <= timezone.now() + timedelta(hours=ft.TRACK_HOURS, minutes=1))
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='FaceTrackApprove[').exists())

    def test_declining_returns_the_case_to_confirmed(self):
        case_id = self.confirmed_case()
        url = '/api/face-cases/%d/' % case_id
        self.client.post(url + 'request-track/', {'reason': 'Suspect fled towards Kaneshie market'}, format='json')
        self.client.force_login(make_user('sup_two', 'Police_Supervisor'))
        self.assertEqual(self.client.post(url + 'decline-track/', {'reason': 'x'}, format='json').status_code, 400)
        self.assertEqual(self.client.post(url + 'decline-track/', {'reason': 'Offence is not serious enough for tracking.'}, format='json').status_code, 200)
        self.assertEqual(FaceCase.objects.get(pk=case_id).status, 'CONFIRMED')

    def approved_case(self):
        case_id = self.confirmed_case()
        url = '/api/face-cases/%d/' % case_id
        self.client.post(url + 'request-track/', {'reason': 'Suspect fled towards Kaneshie market'}, format='json')
        self.client.force_login(make_user('sup_three', 'Police_Supervisor'))
        self.client.post(url + 'approve-track/', {}, format='json')
        self.client.force_login(FaceCase.objects.get(pk=case_id).created_by)
        return case_id

    def test_track_follows_only_the_confirmed_face_in_time_order(self):
        _, other_emb = person_with_face(5)
        case_id = self.approved_case()
        self.assertEqual(self.ingest(self.cam2, ft.demo_noisy(self.suspect_emb, 'b'), 5).status_code, 201)
        self.assertEqual(self.ingest(self.cam1, ft.demo_noisy(self.suspect_emb, 'a'), 10).status_code, 201)
        self.assertEqual(self.ingest(self.cam1, ft.demo_noisy(other_emb, 'c'), 8).status_code, 201)
        r = self.client.get('/api/face-cases/%d/track/' % case_id)
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual([p['camera'] for p in body['points']], ['CAM-F1', 'CAM-F2'])
        self.assertEqual(body['summary']['cameras'], 2)
        self.assertFalse(body['points'][1]['implausible'])
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='FaceTrackView[').exists())

    def test_an_expired_track_closes_itself_and_shows_nothing(self):
        case_id = self.approved_case()
        FaceCase.objects.filter(pk=case_id).update(track_until=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.client.get('/api/face-cases/%d/track/' % case_id).status_code, 409)
        self.assertEqual(FaceCase.objects.get(pk=case_id).status, 'CLOSED')

    # ---- camera side ----
    def test_sighting_ingest_checks_key_embedding_and_time(self):
        self.assertEqual(self.ingest(self.cam1, self.probe, 1, key='gsp_cam_wrong').status_code, 401)
        self.assertEqual(self.ingest(self.cam1, [0.5] * 10, 1).status_code, 400)
        self.assertEqual(self.ingest(self.cam1, self.probe, -30).status_code, 400)               # future
        self.assertEqual(self.ingest(self.cam1, self.probe, 60 * 30).status_code, 400)           # older than retention
        self.assertEqual(FaceSighting.objects.count(), 0)
        self.assertEqual(self.ingest(self.cam1, self.probe, 1).status_code, 201)
        self.assertEqual(FaceSighting.objects.count(), 1)

    def test_prune_removes_only_old_sightings(self):
        FaceSighting.objects.create(camera=self.cam1, detected_at=timezone.now(), embedding=self.probe)
        old = FaceSighting.objects.create(camera=self.cam1, detected_at=timezone.now(), embedding=self.probe)
        FaceSighting.objects.filter(pk=old.pk).update(received_at=timezone.now() - timedelta(hours=30))
        call_command('prune_face_sightings', stdout=io.StringIO())
        self.assertEqual(FaceSighting.objects.count(), 1)

    # ---- demo data ----
    def test_registry_seed_is_complete_synthetic_and_repeatable(self):
        RegistryDetail.objects.all().delete()
        call_command('seed_registry_details', stdout=io.StringIO())
        first = {d.person_id: d.house_address for d in RegistryDetail.objects.all()}
        self.assertEqual(len(first), Person.objects.count())
        self.assertTrue(all(d.is_synthetic for d in RegistryDetail.objects.all()))
        call_command('seed_registry_details', stdout=io.StringIO())
        self.assertEqual(first, {d.person_id: d.house_address for d in RegistryDetail.objects.all()})

    def test_demo_escape_simulator_creates_a_trackable_route_and_refuses_outside_demo(self):
        call_command('face_demo_sighting', card=self.suspect.ghana_card_pin, stdout=io.StringIO())
        self.assertGreaterEqual(FaceSighting.objects.count(), 2)
        with override_settings(DEMO_ENVIRONMENT=False), self.assertRaises(CommandError):
            call_command('face_demo_sighting', card=self.suspect.ghana_card_pin, stdout=io.StringIO())


class FaceCasePageTests(SecurityTestCase):
    def test_page_roles_and_audit(self):
        self.assertEqual(self.client.get('/face-cases/').status_code, 302)          # not signed in
        for role in ('GNFS', 'Oversight', 'NIA_Operator'):
            self.login(role)
            self.assertEqual(self.client.get('/face-cases/').status_code, 403, role)
        for role in ('Police', 'Police_Supervisor'):
            self.login(role)
            r = self.client.get('/face-cases/')
            self.assertEqual(r.status_code, 200, role)
            self.assertContains(r, 'synthetic')
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='FaceCasePageView[').exists())

    def test_supervisor_page_has_no_case_opening_form_and_page_is_off_when_disabled(self):
        self.login('Police_Supervisor')
        self.assertNotContains(self.client.get('/face-cases/'), 'id="open"')
        with override_settings(FACE_TRACKING_ENABLED=False):
            self.assertEqual(self.client.get('/face-cases/').status_code, 404)

    def test_recent_sightings_list_has_no_faces_and_is_for_case_officers_only(self):
        cam = Camera.objects.create(code='CAM-P1', name='Page Junction', region='GA', latitude=5.55, longitude=-0.21)
        FaceSighting.objects.create(camera=cam, detected_at=timezone.now() - timedelta(minutes=3), embedding=[0.1] * 128)
        self.login('Police_Supervisor')
        self.assertEqual(self.client.get('/api/face-sightings/recent/').status_code, 403)
        self.login('Police')
        r = self.client.get('/api/face-sightings/recent/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()['results']), 1)
        self.assertNotIn('embedding', r.content.decode())
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='FaceSightingList[').exists())
