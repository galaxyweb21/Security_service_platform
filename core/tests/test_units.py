"""
Integration tests for the response-unit registry. These need Django:

    DJANGO_DEBUG=1 python manage.py test core.tests.test_units
"""

import csv
import os
import tempfile

from django.core.management import call_command
from django.core.management.base import CommandError

from core.tests.test_api_security import SecurityTestCase
from incidents.models import Incident, ResponseUnit


def make_unit(code='POL-AS-1', agency='POLICE', status='AVAILABLE', lat=6.69, lon=-1.62, demo=False):
    return ResponseUnit.objects.create(
        code=code, agency=agency, name=f'Unit {code}', region='AS',
        latitude=lat, longitude=lon, status=status, is_demo=demo)


class UnitApiTests(SecurityTestCase):
    def test_roles_that_read_incidents_can_list_units(self):
        make_unit()
        self.login('GNFS')
        response = self.client.get('/api/units/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['count'], 1)

    def test_other_roles_cannot(self):
        self.login('NIA_Operator')
        self.assertEqual(self.client.get('/api/units/').status_code, 403)

    def test_owner_agency_can_change_status_and_it_is_recorded(self):
        unit = make_unit()
        self.login('Police')
        response = self.client.post(f'/api/units/{unit.pk}/status/', {'status': 'BUSY'}, format='json')
        self.assertEqual(response.status_code, 200)
        unit.refresh_from_db()
        self.assertEqual(unit.status, 'BUSY')
        self.assertEqual(unit.status_updated_by.username, 'police_test')

    def test_another_agency_cannot_change_status(self):
        unit = make_unit()
        self.login('GNFS')
        self.assertEqual(self.client.post(f'/api/units/{unit.pk}/status/', {'status': 'BUSY'}, format='json').status_code, 403)
        unit.refresh_from_db()
        self.assertEqual(unit.status, 'AVAILABLE')

    def test_bad_status_is_rejected(self):
        unit = make_unit()
        self.login('Police')
        self.assertEqual(self.client.post(f'/api/units/{unit.pk}/status/', {'status': 'FLYING'}, format='json').status_code, 400)

    def test_units_are_read_only_through_the_api(self):
        self.login('Police')
        self.assertEqual(self.client.post('/api/units/', {'code': 'X'}, format='json').status_code, 405)


class DispatchUsesRegistryTests(SecurityTestCase):
    def setUp(self):
        super().setUp()
        self.incident = Incident.objects.create(
            incident_type='CRIME', severity='LOW', description='Break-in', region='AS',
            location_description='Adum', latitude=6.69, longitude=-1.62)

    def test_empty_registry_falls_back_to_synthetic_units(self):
        self.login('Police')
        body = self.client.get(f'/api/incidents/{self.incident.pk}/dispatch/').json()
        self.assertTrue(body['assumptions']['registry'].startswith('synthetic'))

    def test_registry_units_are_used_and_busy_ones_are_skipped(self):
        make_unit('POL-AS-1', status='BUSY', lat=6.69, lon=-1.62)
        make_unit('POL-AS-2', status='AVAILABLE', lat=6.75, lon=-1.62)
        self.login('Police')
        body = self.client.get(f'/api/incidents/{self.incident.pk}/dispatch/').json()
        self.assertNotIn('synthetic', body['assumptions']['registry'])
        self.assertEqual([u['id'] for u in body['recommendations'][0]['units']], ['POL-AS-2'])
        self.assertTrue(any('busy or offline' in w for w in body['warnings']))

    def test_inactive_units_are_ignored(self):
        unit = make_unit('POL-AS-1')
        unit.is_active = False
        unit.save()
        self.login('Police')
        body = self.client.get(f'/api/incidents/{self.incident.pk}/dispatch/').json()
        self.assertTrue(body['assumptions']['registry'].startswith('synthetic'))


class LoadUnitsCommandTests(SecurityTestCase):
    def write_csv(self, rows):
        handle = tempfile.NamedTemporaryFile('w', suffix='.csv', delete=False, newline='')
        writer = csv.writer(handle)
        writer.writerow(['code', 'agency', 'name', 'region', 'latitude', 'longitude'])
        writer.writerows(rows)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_valid_csv_loads_and_keeps_status_on_update(self):
        path = self.write_csv([['A1', 'police', 'Adum Police', 'AS', '6.69', '-1.62']])
        call_command('load_units', csv=path, stdout=open(os.devnull, 'w'))
        unit = ResponseUnit.objects.get(code='A1')
        self.assertEqual(unit.agency, 'POLICE')
        self.assertFalse(unit.is_demo)
        unit.status = 'BUSY'
        unit.save()
        call_command('load_units', csv=path, stdout=open(os.devnull, 'w'))
        self.assertEqual(ResponseUnit.objects.get(code='A1').status, 'BUSY')

    def test_one_bad_row_loads_nothing(self):
        path = self.write_csv([['A1', 'POLICE', 'Good', 'AS', '6.69', '-1.62'],
                               ['A2', 'POLICE', 'Offshore', 'AS', '0', '0']])
        with self.assertRaises(CommandError):
            call_command('load_units', csv=path, stdout=open(os.devnull, 'w'))
        self.assertEqual(ResponseUnit.objects.count(), 0)

    def test_synthetic_units_are_marked_as_demo(self):
        call_command('load_units', synthetic=True, stdout=open(os.devnull, 'w'))
        self.assertTrue(ResponseUnit.objects.exists())
        self.assertFalse(ResponseUnit.objects.filter(is_demo=False).exists())


class UnitMapAndAdvisorTests(SecurityTestCase):
    def test_map_endpoint_is_compact_unpaginated_and_role_checked(self):
        for i in range(30):
            make_unit(f'POL-{i}')
        self.login('GNFS')
        body = self.client.get('/api/units/map/').json()
        self.assertEqual(body['count'], 30)
        self.assertEqual(len(body['units']), 30)
        self.client.logout()
        self.login('NIA_Operator')
        self.assertEqual(self.client.get('/api/units/map/').status_code, 403)

    def test_dashboard_shows_advisor_and_unit_toggle_to_incident_roles(self):
        Incident.objects.create(
            incident_type='FIRE', severity='HIGH', description='Market fire', region='AS',
            location_description='Kejetia', latitude=6.69, longitude=-1.62)
        self.login('GNFS')
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('id="advisorPanel"', html)
        self.assertIn('id="showUnits"', html)
        self.assertIn('Kejetia', html)

    def test_oversight_sees_units_but_not_the_advisor(self):
        self.login('Oversight')
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('id="showUnits"', html)
        self.assertNotIn('id="advisorPanel"', html)
