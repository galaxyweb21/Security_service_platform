from datetime import datetime, timedelta, timezone

from core import oversight as o

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def e(kind, user='officer', minutes_ago=10, hour=None):
    ts = NOW - timedelta(minutes=minutes_ago)
    if hour is not None:
        ts = NOW.replace(hour=hour, minute=0) - timedelta(days=1)
    return {'ts': ts, 'kind': kind, 'user': user}


def test_kind_of_and_clean_days():
    assert o.kind_of('PersonLookup[GHA-***]') == 'PersonLookup' and o.kind_of('') == 'Other'
    assert o.clean_days('14') == 14 and o.clean_days('3') == o.DEFAULT_DAYS and o.clean_days(None) == o.DEFAULT_DAYS


def test_burst_is_flagged_only_when_inside_one_hour():
    fast = [e('PersonLookup', minutes_ago=i) for i in range(30)]
    slow = [e('PersonLookup', user='slow', minutes_ago=i * 10) for i in range(30)]   # spread over five hours
    titles = {(f['user'], f['title']) for f in o.summarise(fast + slow, NOW)['findings']}
    assert ('officer', 'Burst of sensitive lookups') in titles
    assert ('slow', 'Burst of sensitive lookups') not in titles


def test_night_reads_denied_and_exports_are_flagged_and_review_comes_first():
    rows = [e('PersonView', 'night', hour=23) for _ in range(5)] + [e('AccessDenied', 'nosy') for _ in range(5)] \
        + [e('EvidenceExport', 'exporter', minutes_ago=i) for i in range(5)]
    f = o.summarise(rows, NOW)['findings']
    assert {x['title'] for x in f} >= {'Night-time sensitive reads', 'Repeated refused requests', 'Many evidence exports'}
    assert f[0]['level'] == 'review'


def test_quiet_use_raises_nothing_and_old_entries_are_outside_the_window():
    s = o.summarise([e('PersonLookup') for _ in range(3)] + [e('PersonLookup', minutes_ago=60 * 24 * 30)], NOW, days=7)
    assert s['total'] == 3 and s['findings'] == [] and s['n_people'] == 1


def test_anonymous_entries_are_grouped_and_thresholds_can_change():
    s = o.summarise([dict(e('AccessDenied'), user=None) for _ in range(2)], NOW, thresholds={'denied_count': 2})
    assert s['people'][0]['user'] == o.ANON and len(s['findings']) == 1
