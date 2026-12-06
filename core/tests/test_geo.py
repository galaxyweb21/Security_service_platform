import random

from core import geo

SQUARE = {'type': 'Polygon', 'coordinates': [[[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]]}   # lon, lat


def test_region_names_map_to_codes():
    assert geo.region_code_for_name('Ashanti Region') == 'AS'
    assert geo.region_code_for_name('greater accra') == 'GA'
    assert geo.region_code_for_name('Western North Region') == 'WE'
    assert geo.region_code_for_name('Atlantis') is None
    assert geo.region_code_for_name(None) is None


def test_point_in_ring_and_outer_rings_swap_axes():
    rings = geo.outer_rings(SQUARE)
    assert len(rings) == 1
    assert geo.in_any(1, 1, rings)
    assert not geo.in_any(3, 1, rings)
    assert not geo.in_any(1, -0.1, rings)


def test_multipolygon_and_feature_collection():
    multi = {'type': 'MultiPolygon', 'coordinates': [SQUARE['coordinates'], [[[10, 10], [11, 10], [11, 11], [10, 11], [10, 10]]]]}
    fc = {'type': 'FeatureCollection', 'features': [{'type': 'Feature', 'geometry': multi}]}
    rings = geo.outer_rings(fc)
    assert len(rings) == 2
    assert geo.in_any(10.5, 10.5, rings)


def test_region_rings_and_random_point_stay_inside():
    fc = {'type': 'FeatureCollection', 'features': [
        {'type': 'Feature', 'properties': {'shapeName': 'Ashanti Region'}, 'geometry': SQUARE},
        {'type': 'Feature', 'properties': {'shapeName': 'Unknown'}, 'geometry': SQUARE}]}
    rr = geo.region_rings(fc)
    assert list(rr) == ['AS']
    rng = random.Random(1)
    for _ in range(50):
        lat, lon = geo.random_point_in(rr['AS'], rng)
        assert 0 < lat < 2 and 0 < lon < 2
    assert geo.random_point_in([]) is None


def test_near_region_centre_is_close():
    lat, lon = geo.near_region_centre('AS', random.Random(2))
    assert abs(lat - 6.6885) <= 0.1 and abs(lon + 1.6244) <= 0.1


def test_region_at_and_place_in_region_use_the_real_shapes(tmp_path):
    import json
    from core import geo_files
    # Two squares standing in for two regions; Kumasi (6.69, -1.62) sits in the "Ashanti" one.
    def sq(lat0, lon0, lat1, lon1):
        return {'type': 'Polygon', 'coordinates': [[[lon0, lat0], [lon1, lat0], [lon1, lat1], [lon0, lat1], [lon0, lat0]]]}
    fc = {'type': 'FeatureCollection', 'features': [
        {'type': 'Feature', 'properties': {'shapeName': 'Ashanti Region'}, 'geometry': sq(5.8, -2.5, 7.5, -0.5)},
        {'type': 'Feature', 'properties': {'shapeName': 'Volta Region'}, 'geometry': sq(5.8, -0.4, 8.0, 1.2)}]}
    path = tmp_path / 'regions.geojson'
    path.write_text(json.dumps(fc))
    rings = geo_files.load_region_rings(path)
    assert geo_files.region_at(6.69, -1.62, rings) == 'AS'
    assert geo_files.region_at(6.5, 0.5, rings) == 'VR'
    assert geo_files.region_at(4.0, 0.0, rings) is None
    rng = random.Random(3)
    for _ in range(30):
        lat, lon, where = geo_files.place_in_region('AS', rings, rng)
        assert geo_files.region_at(lat, lon, rings) == 'AS'
        assert where.startswith('Near ') or where == 'Within the region'
    assert any(name == 'Kumasi' for name, *_ in geo_files.places_in('AS', rings))
