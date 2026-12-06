"""
Live unit tracking tests (need Django):  python manage.py test incidents.tests.test_tracking
"""

import json
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from core import policy
from core.tests.test_api_security import make_user
from core.tests.test_units import make_unit
from incidents.models import UnitLocation
from incidents.unit_registry import load_registry, position_of


class TrackingTests(TestCase):
    def setUp(self):
        cache.clear()
        self.unit = make_unit('POL-AS-1', 'POLICE', lat=6.69, lon=-1.62)
        self.gnfs_unit = make_unit('GNFS-AS-1', 'GNFS', lat=6.70, lon=-1.60)
        self.cop = make_user('trk_cop', policy.POLICE)
        self.nia = make_user('trk_nia', policy.NIA)
        self.fire = make_user('trk_fire', policy.GNFS)

    def post(self, unit, path='position', **body):
        return self.client.post(f'/api/units/{unit.pk}/{path}/', json.dumps(body), content_type='application/json')

    def test_own_agency_can_share_and_map_shows_live_position(self):
        self.client.force_login(self.cop)
        r = self.post(self.unit, lat=6.7001, lon=-1.6101, accuracy=10)
        self.assertEqual((r.status_code, r.json()['stored']), (200, True))
        u = [x for x in self.client.get('/api/units/map/').json()['units'] if x['id'] == 'POL-AS-1'][0]
        self.assertTrue(u['live'])
        self.assertAlmostEqual(u['lat'], 6.7001)
        self.assertEqual(u['freshness'], 'live')

    def test_other_agency_and_other_roles_refused(self):
        self.client.force_login(self.cop)
        self.assertEqual(self.post(self.gnfs_unit, lat=6.7, lon=-1.6).status_code, 403)
        self.client.force_login(self.nia)
        self.assertEqual(self.post(self.unit, lat=6.7, lon=-1.6).status_code, 403)
        self.client.force_login(self.fire)
        self.assertEqual(self.post(self.gnfs_unit, lat=6.7, lon=-1.6).status_code, 200)
        self.assertFalse(UnitLocation.objects.filter(unit=self.unit).exists())

    def test_anonymous_refused(self):
        self.assertIn(self.post(self.unit, lat=6.7, lon=-1.6).status_code, (401, 403))

    def test_bad_positions_refused(self):
        self.client.force_login(self.cop)
        self.assertEqual(self.post(self.unit, lat=51.5, lon=-0.1).status_code, 400)
        self.assertEqual(self.post(self.unit, lat=6.7, lon=-1.6, accuracy=800).status_code, 400)
        self.assertEqual(self.post(self.unit, lat='x', lon=1).status_code, 400)
        self.assertEqual(UnitLocation.objects.count(), 0)

    def test_teleport_is_refused_and_does_not_move_the_unit(self):
        self.client.force_login(self.cop)
        self.post(self.unit, lat=6.70, lon=-1.62)
        UnitLocation.objects.update(reported_at=timezone.now() - timedelta(seconds=10))
        r = self.post(self.unit, lat=9.40, lon=-0.85)          # Tamale, ~300 km away, 10 s later
        self.assertEqual(r.status_code, 409)
        self.assertAlmostEqual(UnitLocation.objects.get().latitude, 6.70)

    def test_too_frequent_updates_are_ignored(self):
        self.client.force_login(self.cop)
        self.post(self.unit, lat=6.70, lon=-1.62)
        r = self.post(self.unit, lat=6.7001, lon=-1.62)
        self.assertEqual(r.json(), {'stored': False, 'reason': 'too_soon'})

    def test_trail_builds_up_while_moving(self):
        self.client.force_login(self.cop)
        for i in range(3):
            self.post(self.unit, lat=6.70 + i * 0.002, lon=-1.62)
            UnitLocation.objects.update(reported_at=timezone.now() - timedelta(seconds=20))
        self.assertEqual(len(UnitLocation.objects.get().trail), 3)

    def test_stop_deletes_position_immediately(self):
        self.client.force_login(self.cop)
        self.post(self.unit, lat=6.70, lon=-1.62)
        self.assertEqual(self.post(self.unit, 'position-stop').status_code, 200)
        self.assertFalse(UnitLocation.objects.exists())
        u = [x for x in self.client.get('/api/units/map/').json()['units'] if x['id'] == 'POL-AS-1'][0]
        self.assertFalse(u['live'])
        self.assertAlmostEqual(u['lat'], 6.69)                 # back to the station

    def test_stale_position_is_ignored_for_dispatch(self):
        self.client.force_login(self.cop)
        r = self.post(self.unit, lat=6.75, lon=-1.50)
        self.assertEqual((r.status_code, r.json().get('stored')), (200, True), r.content)
        unit = type(self.unit).objects.get(pk=self.unit.pk)
        self.assertEqual(UnitLocation.objects.count(), 1)
        self.assertEqual(position_of(unit)['source'], 'live')
        units, _ = load_registry()
        self.assertAlmostEqual([u for u in units if u['id'] == 'POL-AS-1'][0]['lat'], 6.75)
        UnitLocation.objects.update(reported_at=timezone.now() - timedelta(minutes=10))
        unit = type(self.unit).objects.get(pk=self.unit.pk)
        self.assertEqual(position_of(unit)['source'], 'station')

    def test_routing_uses_live_position(self):
        from incidents.models import Incident, IncidentResponse
        inc = Incident.objects.create(incident_type='FIRE', severity='HIGH', description='x', region='AS',
                                      location_description='y', latitude=6.7, longitude=-1.6)
        IncidentResponse.objects.create(incident=inc, unit=self.unit)
        self.client.force_login(self.cop)
        self.post(self.unit, lat=6.75, lon=-1.50)
        row = self.client.get('/api/responses/?active=1').json()
        row = (row['results'] if isinstance(row, dict) else row)[0]
        self.assertAlmostEqual(row['unit_lat'], 6.75)
        self.assertTrue(row['unit_live'])

    def test_tracker_page_roles(self):
        self.client.force_login(self.cop)
        page = self.client.get('/unit/track/')
        self.assertContains(page, 'Share my unit')
        self.assertContains(page, 'My unit')
        self.client.force_login(self.nia)
        self.assertEqual(self.client.get('/unit/track/').status_code, 403)

    def test_prune_command(self):
        from io import StringIO
        from django.core.management import call_command
        self.client.force_login(self.cop)
        self.post(self.unit, lat=6.70, lon=-1.62)
        UnitLocation.objects.update(reported_at=timezone.now() - timedelta(hours=20))
        out = StringIO()
        call_command('prune_unit_positions', stdout=out)
        self.assertIn('Deleted 1', out.getvalue())
        self.assertEqual(UnitLocation.objects.count(), 0)
