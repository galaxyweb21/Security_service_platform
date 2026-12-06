"""
Regression tests for the access-control and audit fixes. These need Django:

    DJANGO_DEBUG=1 python manage.py test core

Each test pins down something that was broken in the original code (anonymous
face access, public dashboard, wanted-flag alerts that never fired, PINs leaking
through incident data, ...).
"""

import os
import tempfile
from datetime import date

from auditlog.models import LogEntry

from core.auditlog_compat import read_text, text_kwargs
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from core.audit import log_event
from core.audit_seals import seal_new_entries, verify_trail
from core.models import AlertEvent
from identities.models import Person
from incidents.models import Incident

PIN = 'GHA-123456789-0'


def make_user(username, role):
    user = User.objects.create_user(username, password='not-used-in-these-tests-1')
    user.groups.add(Group.objects.get(name=role))
    return user


def make_person(pin=PIN, wanted=False, region='GA'):
    return Person.objects.create(
        ghana_card_pin=pin, first_name='Kofi', last_name='Test',
        date_of_birth=date(1990, 1, 1), gender='M', region=region, is_wanted=wanted,
    )


class SecurityTestCase(TestCase):
    def setUp(self):
        cache.clear()
        os.environ.pop('GHANA_SECURITY_SUPPRESS_ALERTS', None)
        self.client = APIClient()

    def login(self, role):
        self.client.force_login(make_user(f'{role.lower()}_test', role))


class FaceEndpointTests(SecurityTestCase):
    def test_anonymous_cannot_detect_or_match(self):
        self.assertIn(self.client.post('/api/face/detect/').status_code, (401, 403))
        self.assertIn(self.client.post('/api/face/match/').status_code, (401, 403))

    def test_fire_service_cannot_use_face_endpoints(self):
        self.login('GNFS')
        self.assertEqual(self.client.post('/api/face/detect/').status_code, 403)
        self.assertEqual(self.client.post('/api/face/match/').status_code, 403)

    def test_match_requires_a_purpose(self):
        self.login('Police')
        response = self.client.post('/api/face/match/', {}, format='multipart')
        self.assertEqual(response.status_code, 400)
        self.assertIn('purpose', response.json()['error'])

    def test_detect_without_image_is_a_clean_400(self):
        self.login('Police')
        self.assertEqual(self.client.post('/api/face/detect/', {}, format='multipart').status_code, 400)


class DashboardTests(SecurityTestCase):
    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get('/dashboard/')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/api-auth/login/', response['Location'])

    def test_role_without_dashboard_access_is_forbidden(self):
        self.login('NIA_Operator')
        self.assertEqual(self.client.get('/dashboard/').status_code, 403)

    def test_incident_timeline_is_linked_from_the_dashboard(self):
        self.login('Police')
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn("'/timeline/'", html)                      # the map popup link

    def test_map_tiles_are_configured_and_send_a_referer(self):
        # The site-wide Referrer-Policy is same-origin, which made public tile
        # servers answer 403. The tile layer must opt in on its own.
        self.login('Police')
        response = self.client.get('/dashboard/')
        html = response.content.decode()
        self.assertEqual(response['Referrer-Policy'], 'same-origin')
        self.assertIn('referrerPolicy', html)
        self.assertIn('id="map-config-data"', html)

    def test_fire_service_sees_incidents_but_not_wanted_persons(self):
        make_person(wanted=True)
        self.login('GNFS')
        html = self.client.get('/dashboard/').content.decode()
        self.assertNotIn('Wanted Persons', html)
        self.assertNotIn('Facial Matching', html)
        self.assertNotIn('Security Events (Last 7 Days)', html)

    def test_police_see_wanted_persons(self):
        make_person(wanted=True)
        self.login('Police')
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('Wanted Persons', html)


class PersonApiTests(SecurityTestCase):
    def test_full_records_are_police_only(self):
        make_person()
        self.login('GNFS')
        self.assertEqual(self.client.get('/api/persons/').status_code, 403)

    def test_pin_lookup_is_audited_without_storing_the_full_pin(self):
        make_person()
        self.login('NIA_Operator')
        response = self.client.get('/api/persons/search_by_pin/', {'pin': PIN})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['verified'])

        entry = LogEntry.objects.filter(object_repr__startswith='PersonLookup[').get()
        self.assertNotIn(PIN, entry.object_repr + read_text(entry))
        self.assertIn('pin_sha256=', read_text(entry))

    def test_malformed_pin_is_rejected(self):
        self.login('NIA_Operator')
        response = self.client.get('/api/persons/search_by_pin/', {'pin': "x' OR 1=1"})
        self.assertEqual(response.status_code, 400)

    def test_incident_data_exposes_only_masked_pins(self):
        person = make_person()
        incident = Incident.objects.create(
            incident_type='CRIME', severity='HIGH', description='test', region='GA',
            location_description='Makola')
        incident.involved_persons.add(person)

        self.login('GNFS')
        body = self.client.get('/api/incidents/').content.decode()
        self.assertNotIn(PIN, body)
        self.assertIn('GHA-*****6789-0', body)


class AlertTests(SecurityTestCase):
    def test_flagging_an_existing_person_as_wanted_raises_an_alert(self):
        person = make_person(wanted=False)
        AlertEvent.objects.all().delete()

        with self.captureOnCommitCallbacks(execute=True):
            person.is_wanted = True
            person.save()

        alert = AlertEvent.objects.get(category='person')
        self.assertNotIn(PIN, alert.detail)          # stored alerts carry a masked PIN

    def test_saving_an_already_wanted_person_does_not_repeat_the_alert(self):
        person = make_person(wanted=True)
        AlertEvent.objects.all().delete()

        with self.captureOnCommitCallbacks(execute=True):
            person.hometown = 'Accra'
            person.save()

        self.assertFalse(AlertEvent.objects.filter(category='person').exists())


class AuditAndAnalyticsTests(SecurityTestCase):
    def test_audit_trail_is_oversight_only(self):
        self.login('Police')
        self.assertEqual(self.client.get('/api/audit/').status_code, 403)

    def test_oversight_can_read_the_audit_trail_and_the_read_is_audited(self):
        self.login('Oversight')
        self.assertEqual(self.client.get('/api/audit/').status_code, 200)
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='AuditView[').exists())

    def test_surge_endpoint_is_available_to_incident_readers(self):
        self.login('GNFS')
        response = self.client.get('/api/incidents/surges/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('regions', response.json())


class LoginLockoutTests(SecurityTestCase):
    def test_correct_password_is_refused_after_repeated_failures(self):
        User.objects.create_user('locked_user', password='correct-horse-battery-1')

        for _ in range(5):
            self.client.post('/api-auth/login/', {'username': 'locked_user', 'password': 'wrong'})

        self.client.post('/api-auth/login/',
                         {'username': 'locked_user', 'password': 'correct-horse-battery-1'})
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='FailedLogin[').exists())


class TriageEndpointTests(SecurityTestCase):
    def test_triage_suggests_and_explains(self):
        self.login('GNFS')
        response = self.client.post(
            '/api/incidents/triage/', {'text': 'Fire has caught a house in Kumasi'}, format='json')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body['incident_type'], 'FIRE')
        self.assertEqual(body['region'], 'AS')
        self.assertTrue(body['needs_human_review'])

    def test_triage_flags_a_duplicate_of_a_recent_report(self):
        Incident.objects.create(
            incident_type='FIRE', severity='HIGH', region='AS', location_description='Adum',
            description='Large fire at the Kumasi central market stalls')
        self.login('Police')
        body = self.client.post(
            '/api/incidents/triage/',
            {'text': 'big fire at Kumasi central market stalls'}, format='json').json()
        self.assertEqual(len(body['possible_duplicates']), 1)

    def test_triage_does_not_store_the_report_text_in_the_audit_trail(self):
        self.login('Police')
        self.client.post('/api/incidents/triage/',
                         {'text': 'Fire at the house of Mr Secretname in Accra'}, format='json')
        entry = LogEntry.objects.filter(object_repr__startswith='IncidentTriage[').get()
        self.assertNotIn('Secretname', read_text(entry))

    def test_triage_needs_a_write_role_and_valid_input(self):
        self.login('NADMO')
        self.assertEqual(
            self.client.post('/api/incidents/triage/', {'text': 'fire'}, format='json').status_code, 403)
        self.client.force_login(make_user('police_x', 'Police'))
        self.assertEqual(
            self.client.post('/api/incidents/triage/', {'text': '  '}, format='json').status_code, 400)


class AuditSealTests(SecurityTestCase):
    def setUp(self):
        super().setUp()
        self.seal_file = tempfile.NamedTemporaryFile(suffix='.jsonl', delete=False)
        self.seal_file.close()
        self.addCleanup(os.unlink, self.seal_file.name)
        overrides = override_settings(
            AUDIT_SEAL_FILE=self.seal_file.name, AUDIT_SEAL_SETTLE_SECONDS=0, AUDIT_SEAL_KEY='test-key')
        overrides.enable()
        self.addCleanup(overrides.disable)

    def test_untouched_trail_verifies_and_an_edit_is_detected(self):
        for i in range(5):
            log_event(f'Demo[{i}]', f'entry {i}')
        self.assertIsNotNone(seal_new_entries())
        self.assertTrue(verify_trail()['intact'])

        LogEntry.objects.filter(object_repr='Demo[2]').update(**text_kwargs('quietly rewritten'))
        result = verify_trail()
        self.assertFalse(result['intact'])
        self.assertTrue(result['problems'])

    def test_deleting_a_sealed_entry_is_detected(self):
        for i in range(3):
            log_event(f'Demo[{i}]', f'entry {i}')
        seal_new_entries()
        LogEntry.objects.filter(object_repr='Demo[1]').delete()
        self.assertFalse(verify_trail()['intact'])

    def test_second_seal_extends_the_chain(self):
        log_event('Demo[a]', 'a')
        first = seal_new_entries()
        log_event('Demo[b]', 'b')
        second = seal_new_entries()
        self.assertEqual(second['prev'], first['hash'])
        self.assertTrue(verify_trail()['intact'])
        self.assertIsNone(seal_new_entries())          # nothing new

    def test_verify_endpoint_is_oversight_only(self):
        self.login('Police')
        self.assertEqual(self.client.get('/api/audit/verify/').status_code, 403)

    def test_oversight_can_verify_via_api(self):
        log_event('Demo[x]', 'x')
        seal_new_entries()
        self.login('Oversight')
        response = self.client.get('/api/audit/verify/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['intact'])


class PortalTests(SecurityTestCase):
    def test_root_is_json_for_api_clients_and_a_front_door_for_browsers(self):
        api = self.client.get('/')
        self.assertEqual(api.status_code, 200)
        self.assertEqual(api['Content-Type'], 'application/json')
        page = self.client.get('/', HTTP_ACCEPT='text/html,application/xhtml+xml')
        self.assertEqual(page.status_code, 200)
        html = page.content.decode()
        self.assertIn('/report/register/', html)       # citizens can register from the front page
        self.assertIn('/api-auth/login/', html)        # staff have their own door


class EvidencePackAccessTests(TestCase):
    """The evidence pack leaves the platform, so only some roles may take it, and every export is audited."""

    def setUp(self):
        from django.contrib.auth.models import Group, User
        from incidents.models import Incident
        self.incident = Incident.objects.create(incident_type='CRIME', severity='HIGH', description='test', region='GA',
                                                location_description='Test road')
        for role in ('Police', 'NADMO'):
            Group.objects.get_or_create(name=role)
        self.police = User.objects.create_user('ev_police', password='x' * 12)
        self.police.groups.add(Group.objects.get(name='Police'))
        self.nadmo = User.objects.create_user('ev_nadmo', password='x' * 12)
        self.nadmo.groups.add(Group.objects.get(name='NADMO'))

    def test_roles_and_contents(self):
        import io
        import zipfile

        from core import evidence_pack
        url = '/incidents/%d/evidence-pack/' % self.incident.pk
        self.assertIn(self.client.get(url).status_code, (302, 401, 403))
        self.client.force_login(self.nadmo)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.police)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'application/zip')
        names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
        for expected in ('manifest.json', 'incident.json', 'timeline.csv', 'responses.csv', 'camera_sightings.csv'):
            self.assertIn(expected, names)
        self.assertTrue(evidence_pack.verify_pack(r.content)['intact'])


class CameraSetupAccessTests(TestCase):
    def setUp(self):
        for role in ('System_Admin', 'Police'):
            Group.objects.get_or_create(name=role)

    def _user(self, name, role):
        u = User.objects.create_user(name, password='x' * 12)
        u.groups.add(Group.objects.get(name=role))
        return u

    def test_only_admin_can_register_and_key_is_not_stored(self):
        from incidents.models import Camera
        body = {'code': 'CAM-T-1', 'name': 'Test camera', 'region': 'GA', 'lat': 5.6, 'lon': -0.2}
        self.client.force_login(self._user('setup_police', 'Police'))
        self.assertEqual(self.client.post('/cameras/setup/create/', body, content_type='application/json').status_code, 403)
        self.client.force_login(self._user('setup_admin', 'System_Admin'))
        r = self.client.post('/cameras/setup/create/', body, content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)
        key = r.json()['key']
        cam = Camera.objects.get(code='CAM-T-1')
        self.assertNotIn(key, cam.key_hash)
        self.assertEqual(self.client.post('/cameras/setup/create/', body, content_type='application/json').status_code, 400)
        r2 = self.client.post('/cameras/setup/CAM-T-1/rotate/', content_type='application/json')
        self.assertNotEqual(r2.json()['key'], key)
        self.assertEqual(self.client.post('/cameras/setup/CAM-T-1/disable/', content_type='application/json').json()['active'], False)


class PerformanceReportTests(TestCase):
    def test_role_gate_audit_and_content(self):
        from datetime import timedelta

        from django.utils import timezone

        from incidents.models import Incident, IncidentResponse, ResponseUnit
        for role in ('Police', 'NIA_Operator'):
            Group.objects.get_or_create(name=role)
        cop = User.objects.create_user('perf_police', password='x' * 12)
        cop.groups.add(Group.objects.get(name='Police'))
        nia = User.objects.create_user('perf_nia', password='x' * 12)
        nia.groups.add(Group.objects.get(name='NIA_Operator'))
        inc = Incident.objects.create(incident_type='CRIME', severity='HIGH', description='x', region='GA', location_description='Road')
        unit = ResponseUnit.objects.create(code='PERF-1', name='Perf unit', agency='POLICE', region='GA', latitude=5.6, longitude=-0.2)
        now = timezone.now()
        IncidentResponse.objects.create(incident=inc, unit=unit, status='CLEARED', assigned_at=now - timedelta(hours=2),
                                        on_scene_at=now - timedelta(hours=2) + timedelta(minutes=9))
        self.client.force_login(nia)
        self.assertEqual(self.client.get('/reports/performance/').status_code, 403)
        self.client.force_login(cop)
        r = self.client.get('/reports/performance/?days=7')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'placeholders')
        self.assertContains(r, 'Ghana Police Service')
        self.assertEqual(self.client.get('/reports/performance/?days=abc').status_code, 200)


class FlagRequestFormVisibilityTests(TestCase):
    """The request form appears only for roles that may request flags; the server still enforces the rules."""

    def test_form_shown_only_to_requesters(self):
        for role in ('Police', 'Oversight'):
            Group.objects.get_or_create(name=role)
        cop = User.objects.create_user('frm_police', password='x' * 12)
        cop.groups.add(Group.objects.get(name='Police'))
        ov = User.objects.create_user('frm_over', password='x' * 12)
        ov.groups.add(Group.objects.get(name='Oversight'))
        self.client.force_login(cop)
        self.assertContains(self.client.get('/dashboard/'), 'Request a Wanted / Stolen Flag')
        self.client.force_login(ov)
        self.assertNotContains(self.client.get('/dashboard/'), 'Request a Wanted / Stolen Flag')
        self.assertEqual(self.client.post('/api/flag-requests/', {'flag_type': 'PERSON_WANTED', 'action': 'SET', 'target_id': 1,
                                                                  'reason': 'x' * 30}, content_type='application/json').status_code, 403)


class ResetDemoTests(TestCase):
    """The seeding step is replaced by a stand-in: the real one switches off alert broadcasts for the whole test process."""

    def test_refuses_without_yes_and_outside_demo_and_keeps_users(self):
        import io
        from unittest import mock

        from django.core.management import call_command
        from django.core.management.base import CommandError
        from django.test import override_settings

        from citizens.models import CitizenReport
        from incidents.models import ResponseUnit
        User.objects.create_user('reset_keep', password='x' * 12)
        ResponseUnit.objects.create(code='RST-1', name='Reset unit', agency='POLICE', region='GA', latitude=5.6, longitude=-0.2, status='BUSY')
        with mock.patch('core.management.commands.reset_demo.call_command') as seed:
            with self.assertRaises(CommandError):
                call_command('reset_demo')
            with override_settings(DEMO_ENVIRONMENT=False), self.assertRaises(CommandError):
                call_command('reset_demo', yes=True)
            seed.assert_not_called()
            call_command('reset_demo', yes=True, stdout=io.StringIO())
            seed.assert_any_call('seed_demo_data', clear=True)
        self.assertTrue(User.objects.filter(username='reset_keep').exists())
        self.assertEqual(ResponseUnit.objects.get(code='RST-1').status, 'AVAILABLE')
        self.assertEqual(CitizenReport.objects.count(), 0)


class OversightReviewTests(TestCase):
    def test_only_oversight_and_admin_can_open_and_it_is_audited(self):
        from auditlog.models import LogEntry
        for role in ('Oversight', 'Police'):
            Group.objects.get_or_create(name=role)
        over = User.objects.create_user('ov_user', password='x' * 12)
        over.groups.add(Group.objects.get(name='Oversight'))
        cop = User.objects.create_user('ov_cop', password='x' * 12)
        cop.groups.add(Group.objects.get(name='Police'))
        self.client.force_login(cop)
        self.assertEqual(self.client.get('/reports/oversight/').status_code, 403)
        self.client.force_login(over)
        r = self.client.get('/reports/oversight/?days=7')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'prompts, not findings of wrongdoing')
        self.assertEqual(self.client.get('/reports/oversight/?days=abc').status_code, 200)
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='OversightReview[').exists())
        for part in ('findings', 'people', 'daily', 'kinds', 'nonsense'):
            c = self.client.get('/reports/oversight/?days=7&download=csv&part=' + part)
            self.assertEqual(c.status_code, 200)
            self.assertIn('text/csv', c['Content-Type'])
            self.assertIn('attachment', c['Content-Disposition'])
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='OversightExport[').exists())
        self.client.force_login(cop)
        self.assertEqual(self.client.get('/reports/oversight/?download=csv').status_code, 403)


class SessionAliveTests(TestCase):
    def test_reports_signed_in_state_and_exposes_nothing_else(self):
        r = self.client.get('/session/alive/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'signed_in': False})
        self.client.force_login(User.objects.create_user('alive_user', password='x' * 12))
        self.assertEqual(self.client.get('/session/alive/').json(), {'signed_in': True})


class TrackerServiceWorkerTests(TestCase):
    def test_worker_is_scoped_to_the_tracker_and_never_touches_the_api(self):
        r = self.client.get('/unit/sw.js')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Service-Worker-Allowed'], '/unit/')
        body = r.content.decode()
        self.assertIn('/unit/track/', body)
        self.assertNotIn("'/api/", body)                    # the worker must never cache API answers
        self.assertIn('opaqueredirect', body)               # a redirect to sign-in removes the saved page

    def test_tracker_page_registers_it_for_signed_in_field_roles_only(self):
        for role in ('Police', 'NIA_Operator'):
            Group.objects.get_or_create(name=role)
        cop = User.objects.create_user('sw_cop', password='x' * 12)
        cop.groups.add(Group.objects.get(name='Police'))
        from incidents.models import ResponseUnit
        ResponseUnit.objects.create(code='SW-1', name='SW unit', agency='POLICE', region='GA', latitude=5.6, longitude=-0.2)
        self.client.force_login(cop)
        self.assertContains(self.client.get('/unit/track/'), "register('/unit/sw.js'")


class IncidentTimelineViewTests(TestCase):
    def test_roles_audit_order_and_no_citizen_identity(self):
        from datetime import timedelta

        from auditlog.models import LogEntry
        from django.utils import timezone

        from incidents.models import Incident, IncidentResponse, ResponseUnit
        for role in ('Police', 'Oversight', 'NIA_Operator'):
            Group.objects.get_or_create(name=role)
        users = {}
        for name, role in (('tl_cop', 'Police'), ('tl_over', 'Oversight'), ('tl_nia', 'NIA_Operator')):
            users[name] = User.objects.create_user(name, password='x' * 12)
            users[name].groups.add(Group.objects.get(name=role))
        inc = Incident.objects.create(incident_type='FIRE', severity='HIGH', description='x', region='GA', location_description='Makola',
                                      reported_by=users['tl_cop'])
        unit = ResponseUnit.objects.create(code='TL-1', name='TL unit', agency='POLICE', region='GA', latitude=5.6, longitude=-0.2)
        now = timezone.now()
        IncidentResponse.objects.create(incident=inc, unit=unit, status='CLEARED', assigned_by=users['tl_cop'], updated_by=users['tl_cop'],
                                        en_route_at=now - timedelta(minutes=30), on_scene_at=now - timedelta(minutes=20), cleared_at=now - timedelta(minutes=5))
        url = '/incidents/%d/timeline/' % inc.pk
        self.client.force_login(users['tl_nia'])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(users['tl_over'])
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Incident opened: Fire, High')
        self.assertContains(r, 'TL-1 assigned')
        self.assertContains(r, 'TL-1 on scene')
        self.assertContains(r, 'Citizens appear by report reference only')
        self.assertEqual(self.client.get('/incidents/999999/timeline/').status_code, 404)
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='IncidentTimeline[').exists())
        c = self.client.get(url + '?download=csv')
        self.assertEqual(c.status_code, 200)
        self.assertIn('text/csv', c['Content-Type'])
        self.assertIn('TL-1 assigned', c.content.decode('utf-8'))
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='TimelineExport[').exists())
