"""
Pure-Python tests for the built-in towns and cities layer:

    python -m pytest core/tests/test_places.py
"""

from core import boundary, map_providers, places, regions


def test_places_are_unique_inside_ghana_and_tiered():
    names = [p[0] for p in places.PLACES]
    assert len(names) == len(set(names))
    min_lat, min_lon, max_lat, max_lon = boundary.GHANA_BBOX
    for name, lat, lon, tier in places.PLACES:
        assert min_lat <= lat <= max_lat and min_lon <= lon <= max_lon, name
        assert tier in (1, 2), name


def test_every_regional_capital_is_a_tier_one_place():
    tier1 = {p[0] for p in places.PLACES if p[3] == 1}
    for capital in ('Accra', 'Kumasi', 'Tamale', 'Sekondi-Takoradi', 'Cape Coast', 'Ho', 'Koforidua', 'Sunyani',
                    'Bolgatanga', 'Wa', 'Techiman', 'Dambai', 'Damongo', 'Nalerigu', 'Goaso', 'Sefwi Wiawso'):
        assert capital in tier1, capital
    assert len(regions.REGION_NAMES) == 16           # 16 capitals above = 16 regions


def test_map_config_carries_places_and_boundary_settings():
    cfg = map_providers.build_config(boundary_url='/static/core/ghana.geojson', regions_url='/static/core/ghana_regions.geojson')
    assert len(cfg['places']) == len(places.PLACES)
    assert cfg['min_boundary_points'] == boundary.MIN_DETAILED_POINTS
    assert cfg['regions_url'].endswith('ghana_regions.geojson')
    assert cfg['label_overlay']['url'].startswith('https://')
    assert cfg['tier2_zoom'] == places.TIER2_MIN_ZOOM
