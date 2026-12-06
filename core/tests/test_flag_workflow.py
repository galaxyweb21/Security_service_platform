"""
Integration tests for the wanted/stolen approval workflow and dispatch endpoints.
These need Django:

    DJANGO_DEBUG=1 python manage.py test core.tests.test_flag_workflow

(The rules themselves are covered by the pure tests in test_flag_rules.py.)
"""

from datetime import timedelta

from auditlog.models import LogEntry
from django.contrib.auth.models import User
from django.utils import timezone

from core.flag_service import lapse_expired
from core.models import AlertEvent, FlagRequest
from core.tests.test_api_security import SecurityTestCase, make_person, make_user
from incidents.models import Incident
from vehicles.models import Vehicle

REASON = 'Named in warrant issued for armed robbery at the Makola branch'


def payload(person, **overrides):
    data = {
        'flag_type': 'PERSON_WANTED', 'action': 'SET', 'target_id': person.pk, 'reason': REASON,
        'authority_reference': 'CID/2026/1187',
        'review_by': (timezone.now() + timedelta(days=30)).isoformat(),
    }
    data.update(overrides)
    return data


class FlagWorkflowTests(SecurityTestCase):
    def setUp(self):
        super().setUp()
        self.officer = make_user('officer1', 'Police')
        self.supervisor = make_user('supervisor1', 'Police_Supervisor')
        self.person = make_person()

    def as_user(self, user):
        self.client.force_login(user)

    def request_flag(self, **overrides):
        self.as_user(self.officer)
        return self.client.post('/api/flag-requests/', payload(self.person, **overrides), format='json')

    def approve(self, request_id, user=None, note=''):
        self.as_user(user or self.supervisor)
        return self.client.post(f'/api/flag-requests/{request_id}/approve/', {'note': note}, format='json')

    # -- dashboard approval panel --------------------------------------

    def test_only_supervisors_get_the_approval_panel(self):
        self.as_user(self.supervisor)
        self.assertIn('id="approvalPanel"', self.client.get('/dashboard/').content.decode())
        self.as_user(self.officer)
        self.assertNotIn('id="approvalPanel"', self.client.get('/dashboard/').content.decode())

    # -- the happy path ------------------------------------------------

    def test_request_changes_nothing_until_a_supervisor_approves(self):
        response = self.request_flag()
        self.assertEqual(response.status_code, 201)
        self.person.refresh_from_db()
        self.assertFalse(self.person.is_wanted)

        with self.captureOnCommitCallbacks(execute=True):
            approved = self.approve(response.json()['id'])
        self.assertEqual(approved.status_code, 200)
        self.person.refresh_from_db()
        self.assertTrue(self.person.is_wanted)
        self.assertEqual(approved.json()['status'], 'APPROVED')

        # The approved path must not look like a bypass.
        self.assertFalse(LogEntry.objects.filter(object_repr__startswith='UnapprovedFlagChange[').exists())
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='FlagDecision[').exists())

    # -- separation of duties -----------------------------------------

    def test_requester_cannot_approve_their_own_request(self):
        self.as_user(self.supervisor)
        created = self.client.post('/api/flag-requests/', payload(self.person), format='json')
        self.assertEqual(created.status_code, 201)
        self.assertEqual(self.approve(created.json()['id'], user=self.supervisor).status_code, 403)
        self.person.refresh_from_db()
        self.assertFalse(self.person.is_wanted)

    def test_officers_admins_and_superusers_cannot_approve(self):
        request_id = self.request_flag().json()['id']
        admin = make_user('admin1', 'System_Admin')
        superuser = User.objects.create_superuser('root1', password='not-used-in-these-tests-1')
        for user in (self.officer, admin, superuser):
            self.assertEqual(self.approve(request_id, user=user).status_code, 403, user.username)
        self.person.refresh_from_db()
        self.assertFalse(self.person.is_wanted)

    def test_only_police_roles_can_request(self):
        self.as_user(make_user('gnfs1', 'GNFS'))
        response = self.client.post('/api/flag-requests/', payload(self.person), format='json')
        self.assertEqual(response.status_code, 403)

    # -- validation ----------------------------------------------------

    def test_setting_a_flag_needs_authority_reference_and_a_capped_review_date(self):
        self.assertEqual(self.request_flag(authority_reference='').status_code, 400)
        too_far = (timezone.now() + timedelta(days=400)).isoformat()
        self.assertEqual(self.request_flag(review_by=too_far).status_code, 400)

    def test_second_pending_request_for_the_same_flag_is_refused(self):
        self.assertEqual(self.request_flag().status_code, 201)
        self.assertEqual(self.request_flag().status_code, 409)

    def test_rejection_needs_a_reason_and_leaves_the_flag_unset(self):
        request_id = self.request_flag().json()['id']
        self.as_user(self.supervisor)
        url = f'/api/flag-requests/{request_id}/reject/'
        self.assertEqual(self.client.post(url, {'note': 'no'}, format='json').status_code, 403)
        ok = self.client.post(url, {'note': 'Warrant reference does not match the case file'}, format='json')
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()['status'], 'REJECTED')
        self.person.refresh_from_db()
        self.assertFalse(self.person.is_wanted)

    def test_requester_can_withdraw_but_nobody_else_can(self):
        request_id = self.request_flag().json()['id']
        self.as_user(make_user('officer2', 'Police'))
        self.assertEqual(self.client.post(f'/api/flag-requests/{request_id}/cancel/').status_code, 403)
        self.as_user(self.officer)
        self.assertEqual(self.client.post(f'/api/flag-requests/{request_id}/cancel/').status_code, 200)

    # -- clearing and lapsing -----------------------------------------

    def test_clearing_follows_the_same_two_step_path(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.approve(self.request_flag().json()['id'])
        self.as_user(self.officer)
        cleared = self.client.post('/api/flag-requests/', {
            'flag_type': 'PERSON_WANTED', 'action': 'CLEAR', 'target_id': self.person.pk,
            'reason': 'Charges withdrawn, see court order dated today'}, format='json')
        self.assertEqual(cleared.status_code, 201)
        self.person.refresh_from_db()
        self.assertTrue(self.person.is_wanted)                       # still set until approved
        self.approve(cleared.json()['id'])
        self.person.refresh_from_db()
        self.assertFalse(self.person.is_wanted)

    def test_flag_lapses_after_its_review_date(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.approve(self.request_flag().json()['id'])
        lapsed = lapse_expired(now=timezone.now() + timedelta(days=31))
        self.assertEqual(len(lapsed), 1)
        self.person.refresh_from_db()
        self.assertFalse(self.person.is_wanted)
        self.assertIsNotNone(FlagRequest.objects.get().lapsed_at)
        self.assertEqual(lapse_expired(now=timezone.now() + timedelta(days=31)), [])      # idempotent

    # -- bypass attempts -----------------------------------------------

    def test_editing_the_flag_through_the_person_api_is_ignored(self):
        self.as_user(self.officer)
        response = self.client.patch(f'/api/persons/{self.person.pk}/', {'is_wanted': True}, format='json')
        self.assertEqual(response.status_code, 200)
        self.person.refresh_from_db()
        self.assertFalse(self.person.is_wanted)

    def test_editing_the_flag_through_the_vehicle_api_is_ignored(self):
        vehicle = Vehicle.objects.create(
            registration_number='GX-1234-22', make='Toyota', model='Corolla', year=2015, vehicle_type='SALOON')
        self.as_user(self.officer)
        self.client.patch(f'/api/vehicles/{vehicle.pk}/', {'is_stolen': True}, format='json')
        vehicle.refresh_from_db()
        self.assertFalse(vehicle.is_stolen)

    def test_a_change_outside_the_workflow_is_logged_and_alerted(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.person.is_wanted = True
            self.person.save()
        self.assertTrue(LogEntry.objects.filter(object_repr__startswith='UnapprovedFlagChange[person:').exists())
        self.assertTrue(AlertEvent.objects.filter(category='security', severity='critical').exists())

    def test_unbacked_report_finds_flags_with_no_approval(self):
        make_person(pin='GHA-987654321-0', wanted=True)
        self.as_user(make_user('oversight1', 'Oversight'))
        body = self.client.get('/api/flag-requests/unbacked/').json()
        self.assertEqual(body['count'], 1)
        self.assertNotIn('GHA-987654321-0', str(body))                # masked

    # -- visibility ----------------------------------------------------

    def test_officers_see_only_their_own_requests_and_supervisors_see_all(self):
        self.request_flag()
        self.as_user(make_user('officer3', 'Police'))
        self.assertEqual(self.client.get('/api/flag-requests/').json()['count'], 0)
        self.as_user(self.supervisor)
        self.assertEqual(self.client.get('/api/flag-requests/').json()['count'], 1)

    def test_oversight_sees_requests_but_not_the_name_of_the_person(self):
        self.request_flag()
        self.as_user(make_user('oversight2', 'Oversight'))
        body = self.client.get('/api/flag-requests/').content.decode()
        self.assertNotIn('Kofi Test', body)
        self.assertIn('GHA-*****6789-0', body)


class DispatchEndpointTests(SecurityTestCase):
    def setUp(self):
        super().setUp()
        self.incident = Incident.objects.create(
            incident_type='FIRE', severity='HIGH', region='AS', description='Market fire',
            location_description='Kejetia', latitude=6.70, longitude=-1.62)

    def test_recommendation_for_a_recorded_incident(self):
        self.login('GNFS')
        response = self.client.get(f'/api/incidents/{self.incident.pk}/dispatch/')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body['advisory_only'])
        self.assertEqual(body['recommendations'][0]['agency'], 'GNFS')
        self.assertIn('Kumasi', body['recommendations'][0]['units'][0]['name'])

    def test_preview_validates_input(self):
        self.login('Police')
        self.assertEqual(self.client.get('/api/incidents/dispatch_preview/', {'lat': 0, 'lon': 0, 'type': 'FIRE'}).status_code, 400)
        ok = self.client.get('/api/incidents/dispatch_preview/', {'region': 'GA', 'type': 'CRIME', 'severity': 'HIGH'})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()['location']['basis'], 'region_centre')

    def test_roles_without_incident_access_are_refused(self):
        self.login('NIA_Operator')
        self.assertEqual(self.client.get(f'/api/incidents/{self.incident.pk}/dispatch/').status_code, 403)

    def test_the_incident_api_still_routes_normally(self):
        # Regression guard: an action called `dispatch` would break every request.
        self.login('Police')
        self.assertEqual(self.client.get('/api/incidents/').status_code, 200)
