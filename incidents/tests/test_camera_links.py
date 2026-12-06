from datetime import datetime, timedelta

from incidents import camera_links as cl

T0 = datetime(2026, 12, 5, 14, 0, 0)


def ev(i, cam, lat, lon, minutes, kind='INTRUSION'):
    return {'id': i, 'camera': cam, 'name': cam, 'lat': lat, 'lon': lon, 'kind': kind,
            'at': T0 + timedelta(minutes=minutes), 'status': 'PENDING'}


def test_walking_distance_in_time_links():
    # about 1.1 km in 10 minutes = 6.7 km/h
    chains = cl.find_chains([ev(1, 'A', 5.600, -0.200, 0), ev(2, 'B', 5.610, -0.200, 10)])
    assert len(chains) == 1 and [p['camera'] for p in chains[0]['points']] == ['A', 'B']
    assert chains[0]['strength'] == 'plausible'


def test_impossible_speed_not_linked():
    # 11 km in 2 minutes on foot
    assert cl.find_chains([ev(1, 'A', 5.60, -0.20, 0), ev(2, 'B', 5.70, -0.20, 2)]) == []


def test_same_camera_or_other_kind_not_linked():
    assert cl.find_chains([ev(1, 'A', 5.6, -0.2, 0), ev(2, 'A', 5.61, -0.2, 10)]) == []
    assert cl.find_chains([ev(1, 'A', 5.6, -0.2, 0), ev(2, 'B', 5.61, -0.2, 10, 'LOITERING')]) == []


def test_kinds_that_cannot_move_are_never_linked():
    assert cl.find_chains([ev(1, 'A', 5.6, -0.2, 0, 'FIRE_SMOKE'), ev(2, 'B', 5.601, -0.2, 10, 'FIRE_SMOKE')]) == []
    assert cl.find_chains([ev(1, 'A', 5.6, -0.2, 0, 'CROWD'), ev(2, 'B', 5.601, -0.2, 10, 'CROWD')]) == []
    assert cl.find_chains([ev(1, 'A', 5.6, -0.2, 0, 'PERSON_DOWN'), ev(2, 'B', 5.601, -0.2, 10, 'PERSON_DOWN')]) == []


def test_too_long_a_gap_or_too_close_in_time():
    assert cl.find_chains([ev(1, 'A', 5.6, -0.2, 0), ev(2, 'B', 5.601, -0.2, 45)]) == []
    assert cl.find_chains([ev(1, 'A', 5.6, -0.2, 0), ev(2, 'B', 5.601, -0.2, 0.1)]) == []


def test_three_camera_chain_and_one_chain_per_detection():
    events = [ev(1, 'A', 5.600, -0.200, 0), ev(2, 'B', 5.610, -0.200, 10), ev(3, 'C', 5.620, -0.200, 20)]
    chains = cl.find_chains(events)
    assert len(chains) == 1 and len(chains[0]['points']) == 3 and len(chains[0]['hops']) == 2


def test_vehicle_collision_allows_higher_speed_but_marked_stretched_near_limit():
    # 20 km in 12 min = 100 km/h, within 120 but above half the limit
    chains = cl.find_chains([ev(1, 'A', 5.60, -0.20, 0, 'COLLISION'), ev(2, 'B', 5.78, -0.20, 12, 'COLLISION')])
    assert len(chains) == 1 and chains[0]['strength'] == 'stretched'
