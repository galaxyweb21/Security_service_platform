from datetime import datetime, timedelta

from core import shift_summary as ss

NOW = datetime(2026, 12, 3, 12, 0)


def inc(i, typ='FIRE', sev='HIGH', region='AS', resolved=False, minutes_ago=60):
    return {'id': i, 'type': typ, 'severity': sev, 'region': region, 'resolved': resolved,
            'reported_at': NOW - timedelta(minutes=minutes_ago)}


def resp(inc_id, unit='U1', status='CLEARED', a=60, e=58, s=50, c=20):
    t = lambda m: None if m is None else NOW - timedelta(minutes=m)   # noqa: E731
    return {'incident_id': inc_id, 'unit': unit, 'status': status,
            'assigned_at': t(a), 'en_route_at': t(e), 'on_scene_at': t(s), 'cleared_at': t(c)}


def test_clean_hours_whitelist():
    assert ss.clean_hours('8') == 8
    assert ss.clean_hours('9999') == ss.DEFAULT_HOURS
    assert ss.clean_hours('abc') == ss.DEFAULT_HOURS
    assert ss.clean_hours(None) == ss.DEFAULT_HOURS


def test_median_and_percentile():
    assert ss.median([]) is None
    assert ss.median([3, 1, 2]) == 2
    assert ss.median([1, 2, 3, 4]) == 2.5
    assert ss.median([None, 5]) == 5
    assert ss.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90) == 9
    assert ss.percentile([7], 90) == 7


def test_counts_and_order():
    rows = [inc(1, sev='LOW'), inc(2, sev='CRITICAL'), inc(3, sev='CRITICAL')]
    s = ss.summarise(rows, [], NOW, 12)
    assert s['by_severity'] == [('CRITICAL', 2), ('LOW', 1)]    # fixed order, empty levels hidden
    assert s['total'] == 3 and s['critical'] == 2


def test_response_times():
    s = ss.summarise([inc(1)], [resp(1, a=60, s=50), resp(1, unit='U2', a=60, s=40)], NOW, 12)
    t = s['times']
    assert t['n'] == 2 and t['median'] == 15 * 60 and t['slowest'] == 20 * 60
    assert s['units_used'] == 2


def test_incomplete_responses_are_not_counted_as_zero():
    r = resp(1, status='ASSIGNED', e=None, s=None, c=None)
    s = ss.summarise([inc(1)], [r], NOW, 12)
    assert s['times']['n'] == 0 and s['times']['median'] is None


def test_backwards_timestamps_ignored():
    r = resp(1, a=10, s=50)      # on scene "before" assigned: bad data
    assert ss.summarise([inc(1)], [r], NOW, 12)['times']['n'] == 0


def test_unattended_open_incidents_only():
    rows = [inc(1, minutes_ago=30),                       # open, no unit, old enough -> flagged
            inc(2, minutes_ago=5),                        # too recent
            inc(3, minutes_ago=30, resolved=True),        # resolved
            inc(4, minutes_ago=30)]                       # has a unit
    s = ss.summarise(rows, [resp(4)], NOW, 12)
    assert [i['id'] for i in s['unattended']] == [1]
    assert s['open'] == 3 and s['resolved'] == 1
