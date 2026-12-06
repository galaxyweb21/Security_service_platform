"""
Pure-Python tests for the basemap configuration (no Django needed):

    python -m pytest core/tests/test_map_providers.py
"""

from core import map_providers as m


def test_default_providers_need_no_key_and_are_complete():
    cfg = m.build_config()
    assert cfg['default'] == 'esri-street'
    ids = [p['id'] for p in cfg['providers']]
    assert len(ids) == len(set(ids)) >= 4
    for p in cfg['providers']:
        assert p['url'].startswith('https://')
        assert all(t in p['url'] for t in ('{z}', '{x}', '{y}'))
        assert p['attribution']
        assert 'key' not in p['url'].lower() and 'token' not in p['url'].lower()


def test_custom_tile_server_is_added_first_and_becomes_default():
    cfg = m.build_config('http://tiles.internal/{z}/{x}/{y}.png', 'a', 'Our tiles')
    assert cfg['providers'][0]['id'] == 'custom'
    assert cfg['default'] == 'custom'
    assert cfg['providers'][0]['attribution'] == 'Our tiles'


def test_carto_urls_are_ignored_because_they_now_need_a_key():
    cfg = m.build_config('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png')
    assert cfg['default'] == 'esri-street'
    assert all('cartocdn' not in p['url'] for p in cfg['providers'])


def test_invalid_or_duplicate_custom_url_is_ignored():
    assert m.build_config('javascript:alert(1)')['default'] == 'esri-street'
    assert m.build_config('https://example.com/no-placeholders.png')['default'] == 'esri-street'
    same = m.BASEMAPS[0]['url']
    cfg = m.build_config(same)
    assert all(p['id'] != 'custom' for p in cfg['providers'])


def test_default_can_be_chosen_or_set_to_no_map_and_unknown_falls_back():
    assert m.build_config(default_id='esri-street')['default'] == 'esri-street'
    assert m.build_config(default_id='none')['default'] == 'none'
    assert m.build_config(default_id='nonsense')['default'] == 'none'


def test_outline_is_a_plausible_closed_ring_inside_ghana():
    ring = m.GHANA_OUTLINE
    assert ring[0] == ring[-1]
    assert len(ring) >= 30
    assert all(4.5 <= lat <= 11.5 and -3.5 <= lon <= 1.5 for lat, lon in ring)
