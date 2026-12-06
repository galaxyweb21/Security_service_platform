"""
Pure-Python tests for boundary validation:

    python -m pytest core/tests/test_boundary.py
"""

import json

import pytest

from core import boundary


def ring(lat0=5.0, lat1=11.0, lon0=-3.0, lon1=1.0, n=40):
    pts = []
    for i in range(n):
        t = i / n
        pts.append([lon0 + (lon1 - lon0) * t, lat0])
    pts += [[lon1, lat1], [lon0, lat1], [lon0 + (lon1 - lon0) * 0.0, lat0]]
    return pts


def feature(coords, kind='Polygon'):
    return {'type': 'Feature', 'properties': {}, 'geometry': {'type': kind, 'coordinates': coords}}


def test_polygon_feature_is_converted_to_lat_lon():
    rings = boundary.validate(feature([ring()]))
    assert rings[0][0] == [5.0, -3.0]                      # [lat, lon]


def test_multipolygon_and_collection_and_json_string_are_accepted():
    multi = feature([[ring()], [ring(5.0, 6.0)]], 'MultiPolygon')
    assert len(boundary.outer_rings(multi)) == 2
    collection = {'type': 'FeatureCollection', 'features': [feature([ring()])]}
    assert len(boundary.validate(json.dumps(collection))) == 1


@pytest.mark.parametrize('bad', [
    {'type': 'Point', 'coordinates': [0, 0]},
    feature([ring(lat0=40, lat1=50)]),                      # not in Ghana
    feature([ring(lat0=5.0, lat1=5.5, lon0=-0.5, lon1=0.0)]),   # far too small
    feature([[[0, 5], [1, 5], [1, 6], [0, 5]]]),            # too few points
])
def test_wrong_files_are_rejected(bad):
    with pytest.raises(ValueError):
        boundary.validate(bad)


def test_a_coarse_but_real_outline_is_accepted_and_min_points_is_adjustable():
    coarse = feature([ring(n=14)])                        # ~17 points, like a world-countries file
    assert boundary.count_points(boundary.validate(coarse)) >= 12
    with pytest.raises(ValueError):
        boundary.validate(coarse, min_points=500)


def test_lfs_stub_is_detected():
    assert boundary.is_lfs_pointer('version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 61159\n')
    assert not boundary.is_lfs_pointer('{"type": "Feature"}')


def test_rough_outline_is_below_the_detail_threshold():
    rough = boundary.validate(feature([ring(n=22)]))        # ~25 points, like the world-countries file
    assert boundary.count_points(rough) < boundary.MIN_DETAILED_POINTS


def regions(n=16, shift=0.0):
    feats = []
    for i in range(n):
        lat = 5.0 + (i % 8) * 0.7
        lon = -2.5 + (i // 8) * 1.5 + shift
        poly = [[lon, lat], [lon + 1, lat], [lon + 1, lat + 0.6], [lon, lat + 0.6], [lon, lat]]
        feats.append(feature([poly]))
    return {'type': 'FeatureCollection', 'features': feats}


def test_region_file_is_validated():
    assert boundary.validate_regions(regions()) == 16
    with pytest.raises(ValueError):
        boundary.validate_regions(regions(n=3))
    with pytest.raises(ValueError):
        boundary.validate_regions(regions(shift=20))        # far outside Ghana
    with pytest.raises(ValueError):
        boundary.validate_regions(feature([ring()]))        # not a FeatureCollection
