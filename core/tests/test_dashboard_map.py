"""
Integration tests for the dashboard map. These need Django:

    DJANGO_DEBUG=1 python manage.py test core.tests.test_dashboard_map
"""

import json
import re

from core.tests.test_api_security import SecurityTestCase


class DashboardMapTests(SecurityTestCase):
    def config(self):
        html = self.client.get('/dashboard/').content.decode()
        match = re.search(r'<script id="map-config-data" type="application/json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(match)
        return json.loads(match.group(1)), html

    def test_map_config_lists_free_providers_and_the_boundary_file(self):
        self.login('Police')
        cfg, html = self.config()
        ids = [p['id'] for p in cfg['providers']]
        self.assertEqual(cfg['default'], 'esri-street')      # streets, masked to Ghana
        self.assertNotIn('carto-dark', ids)
        self.assertTrue(cfg['boundary_url'].endswith('core/ghana.geojson'))
        self.assertIn('map-panel', html)          # the panel stretches to the row height

    def test_map_config_includes_places_and_region_file(self):
        self.login('Police')
        cfg, _ = self.config()
        self.assertGreaterEqual(len(cfg['places']), 50)
        self.assertTrue(cfg['regions_url'].endswith('core/ghana_regions.geojson'))
        self.assertEqual(cfg['min_boundary_points'], 150)

    def test_map_shows_ghana_only_with_regions(self):
        self.login('Police')
        cfg, html = self.config()
        self.assertEqual(cfg['default'], 'esri-street')
        self.assertIn('Ghana regions only', html)       # tile-free view stays available
        self.assertIn('--ghana-ratio', html)            # frame is shaped like Ghana
        self.assertIn('fillOpacity: 1', html)           # neighbouring countries fully masked

    def test_live_incidents_are_embedded_for_dispatch_roles_only(self):
        from incidents.models import Incident
        Incident.objects.create(incident_type='FIRE', severity='CRITICAL', description='x', region='AS',
                                location_description='Kejetia', latitude=6.69, longitude=-1.62)
        Incident.objects.create(incident_type='CRIME', severity='LOW', description='y', region='AS',
                                location_description='no pin')
        self.login('Police')
        html = self.client.get('/dashboard/').content.decode()
        match = re.search(r'<script id="live-incidents-data" type="application/json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(match)
        rows = json.loads(match.group(1))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['location_description'], 'Kejetia')
        self.assertIn('let liveMissing = 1;', html)

    def test_live_feed_api_is_role_gated_and_light(self):
        from incidents.models import Incident
        Incident.objects.create(incident_type='FIRE', severity='HIGH', description='secret text', region='GA',
                                location_description='Osu', latitude=5.55, longitude=-0.18)
        self.login('Police')
        data = self.client.get('/api/incidents/live/').json()
        self.assertEqual(len(data['incidents']), 1)
        self.assertNotIn('description', data['incidents'][0])       # no free text on the map feed
        self.assertEqual(data['without_position'], 0)
        self.client.logout()
        self.login('DVLA_Operator')
        self.assertEqual(self.client.get('/api/incidents/live/').status_code, 403)

    def test_region_follows_the_coordinates_when_shapes_are_installed(self):
        from unittest import mock

        def sq(lat0, lon0, lat1, lon1):
            return [[(lat0, lon0), (lat0, lon1), (lat1, lon1), (lat1, lon0)]]
        shapes = {'AS': sq(5.8, -2.5, 7.5, -0.5), 'VR': sq(5.8, -0.4, 8.0, 1.2)}
        body = {'incident_type': 'FIRE', 'severity': 'HIGH', 'description': 'smoke seen near the market',
                'region': 'VR', 'location_description': 'Kejetia', 'latitude': 6.69, 'longitude': -1.62}
        self.login('Police')
        with mock.patch('core.geo_files.region_rings_cached', return_value=shapes):
            ok = self.client.post('/api/incidents/', body, format='json')
            self.assertEqual(ok.status_code, 201, ok.content)
            self.assertEqual(ok.json()['region'], 'AS')            # the position, not the typed region, decides
            sea = self.client.post('/api/incidents/', dict(body, latitude=4.9, longitude=-1.0), format='json')
            self.assertEqual(sea.status_code, 400)

    def test_directions_endpoint_validates_gates_and_falls_back(self):
        from unittest import mock
        url = '/api/directions/?from_lat=5.6&from_lon=-0.19&to_lat=6.69&to_lon=-1.62'
        self.assertIn(self.client.get(url).status_code, (401, 403))
        self.login('DVLA_Operator')
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        self.login('Police')
        with mock.patch('core.directions_views.directions.directions') as fake:
            fake.return_value = {'source': 'straight-line', 'distance_m': 250000, 'duration_s': 22000,
                                 'geometry': [], 'steps': [], 'links': {}, 'summary': 'x', 'note': 'n'}
            ok = self.client.get(url)
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.json()['source'], 'straight-line')
        self.assertEqual(self.client.get('/api/directions/?from_lat=abc&from_lon=0&to_lat=6&to_lon=-1').status_code, 400)
        self.assertEqual(self.client.get('/api/directions/?from_lat=5.6&from_lon=-0.19&to_lat=40&to_lon=-1.6').status_code, 400)
        self.assertEqual(self.client.get('/api/directions/?from_lat=5.6&from_lon=-0.19').status_code, 400)

    def test_dashboard_loads_the_voice_guidance_script_and_names_regions(self):
        from incidents.models import Incident
        Incident.objects.create(incident_type='FIRE', severity='LOW', description='x', region='ZZ',
                                location_description='odd')
        self.login('Police')
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('core/guidance.js', html)
        self.assertIn('ZZ (unknown code)', html)          # an unknown region code is shown, not hidden
