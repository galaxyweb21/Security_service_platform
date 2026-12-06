from datetime import datetime, timedelta

import pytest

from incidents import response_rules as r


def test_the_only_forward_path():
    assert r.next_statuses('ASSIGNED') == ('EN_ROUTE', 'CANCELLED')
    assert r.next_statuses('ON_SCENE') == ('CLEARED',)
    assert r.next_statuses('CLEARED') == () and r.next_statuses('CANCELLED') == ()
    assert r.next_statuses('nonsense') == ()


@pytest.mark.parametrize('cur,new,ok', [
    ('ASSIGNED', 'EN_ROUTE', True), ('EN_ROUTE', 'ON_SCENE', True), ('ON_SCENE', 'CLEARED', True),
    ('ASSIGNED', 'CANCELLED', True), ('EN_ROUTE', 'CANCELLED', True),
    ('ASSIGNED', 'ON_SCENE', False),          # cannot skip a stage
    ('EN_ROUTE', 'ASSIGNED', False),          # cannot go back
    ('ON_SCENE', 'CANCELLED', False),         # already there
    ('CLEARED', 'EN_ROUTE', False), ('CANCELLED', 'ASSIGNED', False),
    ('ASSIGNED', 'ASSIGNED', False), ('ASSIGNED', 'FLYING', False),
])
def test_transitions(cur, new, ok):
    assert (r.check_transition(cur, new) is None) is ok
    if not ok:
        assert r.check_transition(cur, new)


def test_unit_availability_follows_the_response():
    for s in r.OPEN_STATUSES:
        assert r.unit_status_after(s, other_open_responses=False) == 'BUSY'
    assert r.unit_status_after('CLEARED', other_open_responses=False) == 'AVAILABLE'
    assert r.unit_status_after('CANCELLED', other_open_responses=True) == 'BUSY'   # still on another job


def test_timings():
    t0 = datetime(2026, 12, 2, 12, 0, 0)
    t = r.timings(t0, t0 + timedelta(minutes=2), t0 + timedelta(minutes=14), None)
    assert t == {'to_depart': 120, 'travel': 720, 'response': 840, 'on_scene': None}
    assert r.timings(t0, None, None, None)['response'] is None
    assert r.seconds_between(t0, t0 - timedelta(seconds=5)) == 0


def test_stale_warnings():
    t0 = datetime(2026, 12, 2, 12, 0, 0)
    assert r.stale_warning('ASSIGNED', t0, None, t0 + timedelta(minutes=5)) == ''
    assert 'not yet moving' in r.stale_warning('ASSIGNED', t0, None, t0 + timedelta(minutes=11))
    assert 'En route for over' in r.stale_warning('EN_ROUTE', t0, t0, t0 + timedelta(minutes=95))
    assert r.stale_warning('ON_SCENE', t0, t0, t0 + timedelta(hours=9)) == ''


def test_clean_note():
    assert r.clean_note('  smoke   visible \n from road ') == 'smoke visible from road'
    assert len(r.clean_note('x' * 500)) == 200
    assert r.clean_note(None) == ''
