import json

import pytest

from core import directions as d

OSRM = {
    'code': 'Ok',
    'routes': [{
        'distance': 5230.4, 'duration': 702.2,
        'geometry': {'type': 'LineString', 'coordinates': [[-0.19, 5.56], [-0.18, 5.57], [-0.17, 5.58]]},
        'legs': [{'steps': [
            {'name': 'Ring Road', 'distance': 1200, 'duration': 150,
             'maneuver': {'type': 'depart', 'location': [-0.19, 5.56], 'bearing_after': 45}},
            {'name': 'Independence Avenue', 'distance': 4000, 'duration': 500,
             'maneuver': {'type': 'turn', 'modifier': 'left', 'location': [-0.18, 5.57]}},
            {'name': '', 'distance': 0, 'duration': 0,
             'maneuver': {'type': 'arrive', 'modifier': 'right', 'location': [-0.17, 5.58]}},
        ]}],
    }],
}


def test_parse_osrm_converts_axes_and_builds_steps():
    r = d.parse_osrm(OSRM)
    assert r['distance_m'] == 5230 and r['duration_s'] == 702
    assert r['geometry'][0] == [5.56, -0.19]                       # lat, lon (OSRM sends lon, lat)
    assert [s['text'] for s in r['steps']] == [
        'Head north-east on Ring Road', 'Turn left onto Independence Avenue', 'Arrive at the destination (right side)']
    assert r['steps'][1]['lat'] == 5.57


def test_parse_osrm_rejects_no_route():
    with pytest.raises(d.RoutingError):
        d.parse_osrm({'code': 'NoRoute', 'message': 'Impossible route'})
    with pytest.raises(d.RoutingError):
        d.parse_osrm({'code': 'Ok', 'routes': []})


@pytest.mark.parametrize('step,text', [
    ({'name': 'N1', 'maneuver': {'type': 'turn', 'modifier': 'straight'}}, 'Continue straight on N1'),
    ({'name': '', 'maneuver': {'type': 'turn', 'modifier': 'uturn'}}, 'Make a U-turn'),
    ({'name': 'Oxford St', 'maneuver': {'type': 'roundabout', 'exit': 2}}, 'At the roundabout take exit 2 onto Oxford St'),
    ({'name': 'A1', 'maneuver': {'type': 'fork', 'modifier': 'slight left'}}, 'Keep slight left at the fork onto A1'),
    ({'name': '', 'maneuver': {'type': 'new name'}}, 'Continue'),
])
def test_instruction_wording(step, text):
    assert d.instruction(step) == text


def test_formatting():
    assert d.fmt_distance(8) == '8 m'
    assert d.fmt_distance(347) == '350 m'
    assert d.fmt_distance(12340) == '12.3 km'
    assert d.fmt_duration(20) == '1 min'
    assert d.fmt_duration(3900) == '1 h 05 min'


def test_bearing_and_compass():
    assert d.compass(d.bearing_deg(5.0, 0.0, 6.0, 0.0)) == 'north'
    assert d.compass(d.bearing_deg(5.0, 0.0, 5.0, 1.0)) == 'east'
    assert d.compass(359) == 'north'


def test_straight_line_fallback_is_marked_rough():
    r = d.straight_line(5.6, -0.2, 6.7, -1.6)
    assert r['distance_m'] > 150000 and r['duration_s'] > 0
    assert 'north-west' in r['steps'][0]['text']
    assert r['geometry'] == [[5.6, -0.2], [6.7, -1.6]]


def test_links_with_and_without_a_start_point():
    both = d.external_links(6.69, -1.62, 5.6, -0.19)
    assert set(both) == {'google', 'openstreetmap', 'apple', 'waze'}
    assert 'origin=5.600000%2C-0.190000' in both['google'] and 'destination=6.690000%2C-1.620000' in both['google']
    only_dest = d.external_links(6.69, -1.62)
    assert 'origin' not in only_dest['google'] and 'openstreetmap' not in only_dest


def test_route_url_only_accepts_http_servers():
    url = d.route_url('https://router.example.org/', 5.6, -0.2, 6.7, -1.6)
    assert url.startswith('https://router.example.org/route/v1/driving/-1.600000,6.700000'.replace('-1.600000,6.700000', '-0.200000,5.600000;-1.600000,6.700000'))
    assert 'steps=true' in url
    for bad in ('', 'file:///etc/passwd', 'ftp://x', 'javascript:alert(1)', 'router.example.org'):
        with pytest.raises(d.RoutingError):
            d.route_url(bad, 5.6, -0.2, 6.7, -1.6)


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return self.body


def test_directions_uses_the_server_when_it_answers():
    r = d.directions('https://r.example', 5.56, -0.19, 5.58, -0.17,
                     opener=lambda req, timeout: FakeResponse(json.dumps(OSRM).encode()))
    assert r['source'] == 'road-routing' and r['summary'] == '5.2 km, about 12 min'
    assert r['steps'][0]['distance_text'] == '1.2 km' and 'google' in r['links']


def test_directions_falls_back_when_the_server_fails_or_is_missing():
    def boom(req, timeout):
        raise OSError('down')
    for base, opener in (('https://r.example', boom), ('', None)):
        r = d.directions(base, 5.56, -0.19, 5.58, -0.17, opener=opener)
        assert r['source'] == 'straight-line' and 'straight-line estimate' in r['note']
        assert 'google' in r['links']


def test_directions_handles_garbage_and_oversize():
    for body in (b'not json', b'x' * (d.MAX_BYTES + 5)):
        r = d.directions('https://r.example', 5.56, -0.19, 5.58, -0.17, opener=lambda req, timeout, b=body: FakeResponse(b))
        assert r['source'] == 'straight-line'
