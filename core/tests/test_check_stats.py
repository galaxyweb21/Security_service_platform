from datetime import datetime, timedelta, timezone

from core import check_stats as cs

T = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
m = lambda n: T + timedelta(minutes=n)


def row(sent=2, place=9, rep=14, status='REPORTED', outcome='REAL', decision='', kind='CAMERA', alert=0):
    return {'source_kind': kind, 'status': status, 'outcome': outcome if status == 'REPORTED' else '', 'decision': decision,
            'alert_at': m(alert), 'sent_at': m(sent), 'at_place_at': m(place) if place is not None else None,
            'reported_at': m(rep) if rep is not None else None}


def test_times_and_outcomes():
    rows = [row(), row(sent=4, place=15, rep=20, outcome='FALSE_ALARM'), row(sent=3, place=None, rep=None, status='CANCELLED')]
    s = cs.summarise(rows, m(60))
    assert s['sent'] == 3 and s['cancelled'] == 1 and s['reported'] == 2
    assert s['alert_to_sent_median'] == 3 * 60                       # 2, 4, 3 minutes
    assert s['to_place_median'] == (7 * 60 + 11 * 60) / 2
    assert s['outcomes'] == {'REAL': 1, 'FALSE_ALARM': 1, 'UNCLEAR': 0} and s['false_alarm_pct'] == 50


def test_stuck_checks_are_counted_not_hidden():
    rows = [row(sent=0, place=None, rep=None, status='EN_ROUTE'), row(sent=50, place=None, rep=None, status='SENT')]
    s = cs.summarise(rows, m(60))
    assert s['open'] == 2 and s['stuck'] == 1 and s['reported'] == 0 and s['false_alarm_pct'] is None


def test_overruled_means_the_dispatcher_decided_against_the_units_finding():
    rows = [row(outcome='REAL', decision='DISMISS'), row(outcome='FALSE_ALARM', decision='CONFIRM'),
            row(outcome='REAL', decision='CONFIRM'), row(outcome='REAL', decision='')]
    s = cs.summarise(rows, m(60))
    assert s['decided'] == 3 and s['overruled'] == 2 and s['confirmed'] == 2 and s['dismissed'] == 1


def test_missing_or_reversed_times_are_ignored_and_empty_is_safe():
    r = row()
    r['alert_at'] = m(10)                                           # alert after the send: bad data, not a negative time
    assert cs.summarise([r], m(60))['alert_to_sent_median'] is None
    s = cs.summarise([], m(60))
    assert s['sent'] == 0 and s['to_place_median'] is None and s['by_kind'] == {'CAMERA': 0, 'REPORT': 0}
