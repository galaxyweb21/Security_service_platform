from datetime import datetime, timedelta

from core import hotspots as hs

NOW = datetime(2026, 12, 4, 6, 0)


def at(days_ago, hour):
    d = NOW - timedelta(days=days_ago)
    return d.replace(hour=hour, minute=0)


def test_horizon_whitelist():
    assert hs.clean_horizon('24') == 24 and hs.clean_horizon('7') == 12 and hs.clean_horizon(None) == 12


def test_empty_region_is_zero():
    o = hs.region_outlook([], NOW, 12)
    assert o['expected'] == 0 and o['confidence'] == 'low' and o['peak_band'] is None


def test_more_recent_activity_scores_higher():
    recent = [at(1, 20)] * 8
    old = [at(25, 20)] * 8
    assert hs.region_outlook(recent, NOW, 12)['expected'] > hs.region_outlook(old, NOW, 12)['expected']


def test_time_of_day_matters():
    nightly = [at(d, 22) for d in range(1, 15)]          # always 20:00-24:00
    # from 06:00, the next 12 h (07-18) miss the busy band; the next 24 h include it
    short = hs.region_outlook(nightly, NOW, 12)['expected']
    long = hs.region_outlook(nightly, NOW, 24)['expected']
    assert long > short * 1.5
    assert hs.region_outlook(nightly, NOW, 24)['peak_band'] == 5
    assert hs.band_label(5) == '20:00-00:00'


def test_trend():
    rising = [at(1, 10)] * 6 + [at(9, 10)] * 1
    falling = [at(1, 10)] * 1 + [at(9, 10)] * 6
    flat = [at(1, 10)] * 3 + [at(9, 10)] * 3
    assert hs.region_outlook(rising, NOW, 12)['trend'] == 'rising'
    assert hs.region_outlook(falling, NOW, 12)['trend'] == 'falling'
    assert hs.region_outlook(flat, NOW, 12)['trend'] == 'flat'
    assert hs.region_outlook([at(1, 10)], NOW, 12)['trend'] == 'flat'     # too little data


def test_rank_levels_and_confidence():
    data = {'AS': [at(d % 10 + 1, 14) for d in range(40)], 'GA': [at(2, 9)] * 3, 'NR': []}
    rows = hs.rank(data, NOW, 12)
    assert [r['region'] for r in rows][0] == 'AS'
    by = {r['region']: r for r in rows}
    assert by['AS']['confidence'] == 'ok' and by['GA']['confidence'] == 'low'
    assert by['NR']['level'] == 'low' and by['NR']['expected'] == 0


def test_old_incidents_outside_window_ignored():
    assert hs.region_outlook([at(60, 10)] * 20, NOW, 12)['count'] == 0
