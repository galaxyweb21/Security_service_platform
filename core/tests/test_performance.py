from datetime import datetime, timedelta, timezone

from core import performance as p

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def resp(minutes_to_scene, sev='HIGH', agency='POLICE', region='GA', status='CLEARED', ago_days=1, **kw):
    a = NOW - timedelta(days=ago_days)
    return dict(incident_id=1, unit='U1', agency=agency, region=region, severity=sev, status=status, assigned_at=a,
                on_scene_at=None if minutes_to_scene is None else a + timedelta(minutes=minutes_to_scene), **kw)


def test_clean_days():
    assert p.clean_days('30') == 30 and p.clean_days('5') == p.DEFAULT_DAYS and p.clean_days(None) == p.DEFAULT_DAYS


def test_median_p90_and_target_share():
    rows = [resp(5), resp(10), resp(14), resp(40)]               # HIGH target 15 min: 3 of 4 on time
    o = p.summarise(rows, NOW)['overall']
    assert o['n'] == 4 and o['reached'] == 4 and o['met'] == 3 and o['met_pct'] == 75
    assert o['median'] == (10 + 14) / 2 * 60


def test_slow_unreached_open_response_counts_against_the_target_not_hidden():
    rows = [resp(5), resp(None, status='EN_ROUTE', ago_days=1)]   # open for a day with a 15 min target
    o = p.summarise(rows, NOW)['overall']
    assert o['reached'] == 1 and o['late_unreached'] == 1 and o['met_pct'] == 50


def test_fresh_open_response_is_not_judged_and_cancelled_never_is():
    fresh = dict(resp(None, status='EN_ROUTE'), assigned_at=NOW - timedelta(minutes=3))
    o = p.summarise([fresh, resp(None, status='CANCELLED')], NOW)['overall']
    assert o['judged'] == 0 and o['met_pct'] is None and o['cancelled'] == 1


def test_window_and_groups_and_severity_targets():
    s = p.summarise([resp(8, 'CRITICAL'), resp(12, 'CRITICAL', agency='GNFS', region='AS'), resp(20, 'LOW', ago_days=100)], NOW, days=30)
    assert s['overall']['n'] == 2                                  # the 100-day-old one is outside the window
    assert {g['key'] for g in s['by_agency']} == {'POLICE', 'GNFS'}
    crit = [g for g in s['by_severity'] if g['key'] == 'CRITICAL'][0]
    assert crit['met'] == 1 and crit['met_pct'] == 50              # 8 min <= 10, 12 min > 10


def test_weekly_trend_and_slowest():
    s = p.summarise([resp(5, ago_days=1), resp(30, ago_days=9), resp(50, ago_days=10)], NOW, days=30)
    assert len(s['weekly']) >= 2 and s['weekly'] == sorted(s['weekly'], key=lambda w: w['week'])
    assert s['slowest'][0]['seconds'] == 50 * 60


def test_empty():
    s = p.summarise([], NOW)
    assert s['overall']['n'] == 0 and s['overall']['met_pct'] is None and s['weekly'] == []
