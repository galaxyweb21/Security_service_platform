"""
Pure-Python tests for dispatch recommendations (no Django needed):

    python -m pytest incidents/tests/test_dispatch.py
"""

import pytest

from incidents import dispatch as d


def loc(lat, lon):
    return d.resolve_location(lat, lon)


def agencies(result):
    return [r['agency'] for r in result['recommendations']]


def test_haversine_known_distance():
    # Accra to Kumasi is about 200 km in a straight line.
    assert 195 < d.haversine_km(5.6037, -0.1870, 6.6885, -1.6244) < 205
    assert d.haversine_km(5.0, 0.0, 5.0, 0.0) == 0


def test_fire_in_kumasi_sends_the_kumasi_fire_unit_first():
    result = d.recommend('FIRE', 'MEDIUM', loc(6.70, -1.62))
    primary = result['recommendations'][0]
    assert primary['agency'] == d.GNFS and primary['role'] == 'primary'
    assert 'Kumasi' in primary['units'][0]['name']
    assert primary['units'][0]['eta_minutes'] <= 5


def test_units_are_sorted_nearest_first_and_etas_follow_distance():
    units = d.recommend('CRIME', 'LOW', loc(5.60, -0.19))['recommendations'][0]['units']
    distances = [u['road_km_estimate'] for u in units]
    assert distances == sorted(distances)
    assert 'Accra' in units[0]['name']


def test_support_agencies_depend_on_severity():
    low = d.recommend('FIRE', 'LOW', loc(6.7, -1.6))
    high = d.recommend('FIRE', 'HIGH', loc(6.7, -1.6))
    assert agencies(low) == [d.GNFS]
    assert agencies(high) == [d.GNFS, d.AMBULANCE, d.POLICE]


def test_primary_unit_count_scales_with_severity_support_sends_one():
    critical = d.recommend('FIRE', 'CRITICAL', loc(6.7, -1.6))['recommendations']
    assert critical[0]['units_recommended'] == 3
    assert all(r['units_recommended'] == 1 for r in critical[1:])
    assert d.recommend('FIRE', 'LOW', loc(6.7, -1.6))['recommendations'][0]['units_recommended'] == 1


def test_medical_goes_to_ambulance_only():
    assert agencies(d.recommend('MEDICAL', 'CRITICAL', loc(9.4, -0.85))) == [d.AMBULANCE]


def test_nothing_in_range_warns_and_recommends_zero_units():
    far_corner = {'lat': 4.6, 'lon': -3.4, 'basis': 'exact'}
    sparse = [u for u in d.SYNTHETIC_UNITS if u['region'] == 'NE']          # one remote region only
    result = d.recommend('CRIME', 'LOW', far_corner, units=sparse)
    assert result['recommendations'][0]['units_recommended'] == 0
    assert any('escalate' in w for w in result['warnings'])


def test_region_fallback_is_flagged_as_low_precision():
    location = d.resolve_location(region='AS')
    assert location['basis'] == 'region_centre'
    result = d.recommend('CRIME', 'LOW', location)
    assert any('region centre' in w for w in result['warnings'])


def test_unknown_incident_type_gives_a_warning_not_a_guess():
    result = d.recommend('ALIEN_LANDING', 'HIGH', loc(6.7, -1.6))
    assert result['recommendations'] == [] and result['warnings']


def test_unknown_severity_is_treated_as_medium():
    assert d.recommend('ACCIDENT', 'WHATEVER', loc(6.7, -1.6))['recommendations'][1]['agency'] == d.AMBULANCE


@pytest.mark.parametrize('lat,lon', [(0, 0), (50, 1), ('x', 1), (float('nan'), 0), (None, 0)])
def test_bad_coordinates_are_rejected(lat, lon):
    with pytest.raises(ValueError):
        d.resolve_location(lat, lon)


def test_missing_location_is_rejected():
    with pytest.raises(ValueError):
        d.resolve_location()
    with pytest.raises(ValueError):
        d.resolve_location(region='ZZ')


def test_result_is_clearly_advisory_and_discloses_assumptions():
    result = d.recommend('FIRE', 'HIGH', loc(6.7, -1.6))
    assert result['advisory_only'] is True
    assert 'synthetic' in result['assumptions']['registry']
    assert all('[synthetic]' in u['name'] for r in result['recommendations'] for u in r['units'])


def test_registry_covers_all_three_agencies_in_every_region_with_unique_ids():
    ids = [u['id'] for u in d.SYNTHETIC_UNITS]
    assert len(ids) == len(set(ids))
    for region in d.REGION_NAMES:
        for agency in (d.POLICE, d.GNFS, d.AMBULANCE):
            assert any(u['region'] == region and u['agency'] == agency for u in d.SYNTHETIC_UNITS), (region, agency)


# ---- real registry (units carry a status) -----------------------------------

def registry(*specs):
    out = []
    for code, agency, lat, lon, status in specs:
        out.append({'id': code, 'agency': agency, 'name': code, 'region': 'AS',
                    'lat': lat, 'lon': lon, 'status': status, 'status_updated': None})
    return out


def test_busy_and_offline_units_are_skipped_and_reported():
    units = registry(('G-near', d.GNFS, 6.70, -1.62, 'BUSY'),
                     ('G-mid', d.GNFS, 6.75, -1.62, 'OFFLINE'),
                     ('G-far', d.GNFS, 6.90, -1.62, 'AVAILABLE'))
    result = d.recommend('FIRE', 'LOW', loc(6.70, -1.62), units, 'test registry')
    listed = [u['id'] for u in result['recommendations'][0]['units']]
    assert listed == ['G-far']
    assert any('2 Ghana National Fire Service unit(s) are busy or offline' in w for w in result['warnings'])


def test_real_registry_is_labelled_and_synthetic_is_not_claimed():
    units = registry(('P1', d.POLICE, 6.70, -1.62, 'AVAILABLE'))
    result = d.recommend('SUSPICIOUS', 'LOW', loc(6.70, -1.62), units, 'test registry')
    assert result['assumptions']['registry'] == 'test registry'
    assert 'synthetic' not in result['assumptions']['availability']
    assert d.recommend('SUSPICIOUS', 'LOW', loc(6.70, -1.62))['assumptions']['registry'].startswith('synthetic')


def test_all_units_busy_escalates_instead_of_inventing_one():
    units = registry(('P1', d.POLICE, 6.70, -1.62, 'BUSY'))
    result = d.recommend('SUSPICIOUS', 'LOW', loc(6.70, -1.62), units, 'r')
    assert result['recommendations'][0]['units_recommended'] == 0
    assert any('escalate' in w for w in result['warnings'])
