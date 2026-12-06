"""
Integration tests for response tracking (assign a unit, en route, on scene, cleared). Need Django:

    python manage.py test core.tests.test_responses
"""

from core.tests.test_api_security import SecurityTestCase
from django.core.cache import cache
from django.test import TestCase
from core.tests.test_units import make_unit
from incidents.models import Incident, IncidentResponse


def make_incident(**kw):
    values = dict(incident_type='FIRE', severity='HIGH', description='smoke', region='AS',
                  location_description='Kejetia', latitude=6.69, longitude=-1.62)
    values.update(kw)
    return Incident.objects.create(**values)


class AssignTests(SecurityTestCase):
    def test_dispatcher_assigns_a_unit_and_it_becomes_busy(self):
        unit, incident = make_unit(), make_incident()
        self.login('Police')
        response = self.client.post(f'/api/incidents/{incident.pk}/assign/', {'unit': unit.code}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['status'], 'ASSIGNED')
        unit.refresh_from_db()
        self.assertEqual(unit.status, 'BUSY')

    def test_cannot_assign_twice_offline_or_to_a_resolved_incident(self):
        unit, incident = make_unit(), make_incident()
        offline = make_unit(code='POL-AS-2', status='OFFLINE')
        done = make_incident(is_resolved=True)
        self.login('Police')
        url = f'/api/incidents/{incident.pk}/assign/'
        self.assertEqual(self.client.post(url, {'unit': unit.code}, format='json').status_code, 201)
        self.assertEqual(self.client.post(url, {'unit': unit.code}, format='json').status_code, 409)
        self.assertEqual(self.client.post(url, {'unit': offline.code}, format='json').status_code, 409)
        self.assertEqual(self.client.post(f'/api/incidents/{done.pk}/assign/', {'unit': unit.code}, format='json').status_code, 409)
        self.assertEqual(self.client.post(url, {}, format='json').status_code, 400)
        self.assertEqual(self.client.post(url, {'unit': 'NOPE'}, format='json').status_code, 404)

    def test_read_only_roles_cannot_assign(self):
        unit, incident = make_unit(), make_incident()
        self.login('NSB_Analyst')
        response = self.client.post(f'/api/incidents/{incident.pk}/assign/', {'unit': unit.code}, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertFalse(IncidentResponse.objects.exists())


class ProgressTests(SecurityTestCase):
    def setUp(self):
        super().setUp()
        self.unit, self.incident = make_unit(), make_incident()
        self.login('Police')
        created = self.client.post(f'/api/incidents/{self.incident.pk}/assign/', {'unit': self.unit.code}, format='json')
        self.rid = created.json()['id']

    def advance(self, status):
        return self.client.post(f'/api/responses/{self.rid}/advance/', {'status': status}, format='json')

    def test_full_journey_records_times_and_frees_the_unit(self):
        self.assertEqual(self.advance('EN_ROUTE').status_code, 200)
        self.assertEqual(self.advance('ON_SCENE').status_code, 200)
        done = self.advance('CLEARED')
        self.assertEqual(done.status_code, 200, done.content)
        body = done.json()
        self.assertTrue(body['en_route_at'] and body['on_scene_at'] and body['cleared_at'])
        self.assertIsNotNone(body['timings']['response'])
        self.unit.refresh_from_db()
        self.assertEqual(self.unit.status, 'AVAILABLE')

    def test_no_skipping_or_going_back(self):
        self.assertEqual(self.advance('ON_SCENE').status_code, 409)       # cannot skip en route
        self.advance('EN_ROUTE')
        self.assertEqual(self.advance('ASSIGNED').status_code, 409)
        self.advance('ON_SCENE')
        self.assertEqual(self.advance('CANCELLED').status_code, 409)      # already there

    def test_cancelling_frees_the_unit_unless_it_has_another_job(self):
        other = make_incident(location_description='Adum')
        self.client.post(f'/api/incidents/{other.pk}/assign/', {'unit': self.unit.code}, format='json')
        self.assertEqual(self.advance('CANCELLED').status_code, 200)
        self.unit.refresh_from_db()
        self.assertEqual(self.unit.status, 'BUSY')                          # still on the second incident

    def test_active_list_only_shows_open_responses(self):
        self.assertEqual(len(self.client.get('/api/responses/?active=1').json()['results']), 1)
        self.advance('CANCELLED')
        self.assertEqual(len(self.client.get('/api/responses/?active=1').json()['results']), 0)
        self.assertEqual(len(self.client.get('/api/responses/').json()['results']), 1)

    def test_roles_without_authority_cannot_update(self):
        self.client.logout()
        self.login('NSB_Analyst')
        self.assertEqual(self.advance('EN_ROUTE').status_code, 403)
        self.client.logout()
        self.login('DVLA_Operator')
        self.assertEqual(self.client.get('/api/responses/').status_code, 403)


class LateUpdateTests(SecurityTestCase):
    """An update typed with no signal carries the time of the tap. The server believes it only within limits."""

    def setUp(self):
        super().setUp()
        self.unit, self.incident = make_unit(), make_incident()
        self.login('Police')
        self.rid = self.client.post(f'/api/incidents/{self.incident.pk}/assign/', {'unit': self.unit.code}, format='json').json()['id']

    def late(self, status, minutes_ago):
        from datetime import timedelta

        from django.utils import timezone
        at = (timezone.now() - timedelta(minutes=minutes_ago)).isoformat()
        return self.client.post(f'/api/responses/{self.rid}/advance/', {'status': status, 'happened_at': at}, format='json')

    def test_tap_time_is_recorded_and_audited_as_late(self):
        from datetime import timedelta

        from auditlog.models import LogEntry
        from django.utils import timezone

        from core.auditlog_compat import read_text
        # the unit was assigned 40 minutes ago, so a tap 20 minutes ago is after the assignment and believable
        IncidentResponse.objects.filter(pk=self.rid).update(assigned_at=timezone.now() - timedelta(minutes=40))
        r = self.late('EN_ROUTE', 20)
        self.assertEqual(r.status_code, 200, r.content)
        row = IncidentResponse.objects.get(pk=self.rid)
        self.assertGreater((timezone.now() - row.en_route_at).total_seconds(), 19 * 60)
        entry = LogEntry.objects.filter(object_repr__startswith='ResponseUpdate[').latest('timestamp')
        self.assertIn('sent_late_seconds=120', read_text(entry))       # 20 minutes is 1200 seconds

    def test_future_or_ancient_or_before_assignment_times_are_ignored(self):
        from django.utils import timezone
        for minutes_ago in (-30, 60 * 24, 10 ** 5):
            row = IncidentResponse.objects.get(pk=self.rid)
            row.status, row.en_route_at = 'ASSIGNED', None
            row.save()
            self.assertEqual(self.late('EN_ROUTE', minutes_ago).status_code, 200)
            row.refresh_from_db()
            self.assertLess((timezone.now() - row.en_route_at).total_seconds(), 60)       # server time was used


class ReportTests(SecurityTestCase):
    def test_report_shows_incident_and_response_times_and_is_audited(self):
        unit, incident = make_unit(), make_incident(description='Smoke from a market stall')
        self.login('Police')
        created = self.client.post(f'/api/incidents/{incident.pk}/assign/', {'unit': unit.code}, format='json')
        self.client.post(f"/api/responses/{created.json()['id']}/advance/", {'status': 'EN_ROUTE'}, format='json')
        page = self.client.get(f'/incidents/{incident.pk}/report/')
        self.assertEqual(page.status_code, 200)
        html = page.content.decode()
        self.assertIn(f'Incident report #{incident.pk}', html)
        self.assertIn('Smoke from a market stall', html)
        self.assertIn('Ashanti', html)                                  # region by name, not code
        self.assertIn(unit.name, html)
        self.assertIn('En route', html)
        self.assertIn('google.com/maps', html)

    def test_report_needs_an_incident_reading_role(self):
        incident = make_incident()
        self.assertIn(self.client.get(f'/incidents/{incident.pk}/report/').status_code, (302, 401, 403))
        self.login('DVLA_Operator')
        self.assertEqual(self.client.get(f'/incidents/{incident.pk}/report/').status_code, 403)
        self.client.logout()
        self.login('Police')
        self.assertEqual(self.client.get('/incidents/999999/report/').status_code, 404)

    def test_report_escapes_text(self):
        incident = make_incident(description='<script>alert(1)</script>')
        self.login('Police')
        html = self.client.get(f'/incidents/{incident.pk}/report/').content.decode()
        self.assertNotIn('<script>alert(1)</script>', html)


class ShiftSummaryViewTests(TestCase):
    def setUp(self):
        from core.tests.test_api_security import make_user
        from core import policy as _p
        cache.clear()
        self.cop = make_user('shift_cop', _p.POLICE)
        self.nia = make_user('shift_nia', _p.NIA)

    def test_police_can_view_and_it_is_audited(self):
        from auditlog.models import LogEntry
        Incident.objects.create(incident_type='FIRE', severity='CRITICAL', description='x',
                                region='AS', location_description='Near Kumasi')
        self.client.force_login(self.cop)
        r = self.client.get('/reports/shift/?hours=8')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Shift summary: last 8 hours')
        self.assertTrue(any('ShiftSummary' in x for x in LogEntry.objects.values_list('object_repr', flat=True)))

    def test_bad_hours_fall_back_and_other_roles_refused(self):
        self.client.force_login(self.cop)
        self.assertContains(self.client.get('/reports/shift/?hours=99999'), 'last 12 hours')
        self.client.force_login(self.nia)
        self.assertEqual(self.client.get('/reports/shift/').status_code, 403)

    def test_anonymous_redirected(self):
        self.assertEqual(self.client.get('/reports/shift/').status_code, 302)


class HotspotViewTests(TestCase):
    def setUp(self):
        from core.tests.test_api_security import make_user
        from core import policy as _p
        cache.clear()
        self.cop = make_user('hot_cop', _p.POLICE)
        self.nia = make_user('hot_nia', _p.NIA)

    def test_police_can_view_and_it_is_audited(self):
        from auditlog.models import LogEntry
        Incident.objects.create(incident_type='CRIME', severity='HIGH', description='x',
                                region='AS', location_description='Near Kumasi')
        self.client.force_login(self.cop)
        r = self.client.get('/reports/hotspots/?hours=24')
        self.assertContains(r, 'Hotspot outlook: next 24 hours')
        self.assertTrue(any('HotspotOutlook' in x for x in LogEntry.objects.values_list('object_repr', flat=True)))

    def test_empty_database_renders(self):
        self.client.force_login(self.cop)
        self.assertContains(self.client.get('/reports/hotspots/'), 'nothing to base an outlook on')

    def test_other_roles_refused(self):
        self.client.force_login(self.nia)
        self.assertEqual(self.client.get('/reports/hotspots/').status_code, 403)
