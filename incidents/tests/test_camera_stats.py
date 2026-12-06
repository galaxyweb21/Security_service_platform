from datetime import datetime, timedelta

from incidents import camera_stats as st

NOW = datetime(2026, 12, 4, 12, 0)


def ev(status, camera='C1', kind='FIRE_SMOKE', mins_ago=1, review_after=None):
    rec = NOW - timedelta(minutes=mins_ago)
    return {'id': 1, 'camera': camera, 'kind': kind, 'status': status, 'received_at': rec,
            'reviewed_at': rec + timedelta(seconds=review_after) if review_after is not None else None}


def test_health_bands():
    assert st.health(None, NOW) == ('never', None)
    assert st.health(NOW - timedelta(minutes=2), NOW)[0] == 'online'
    assert st.health(NOW - timedelta(minutes=30), NOW)[0] == 'stale'
    assert st.health(NOW - timedelta(hours=5), NOW)[0] == 'offline'
    assert st.health(NOW + timedelta(minutes=1), NOW)[0] == 'online'     # clock skew does not go negative


def test_precision_and_sample_size():
    assert st.precision(0, 0) is None
    assert st.precision(3, 1) == 0.75
    assert st.confidence_label(5) == 'too few to judge'
    assert st.confidence_label(20) == 'enough to judge'


def test_tally_counts_each_status():
    rows = [ev('CONFIRMED'), ev('DISMISSED'), ev('DISMISSED'), ev('PENDING'), ev('LINKED'), ev('CONFIRMED', camera='C2')]
    t = st.tally(rows, 'camera')
    assert t['C1'] == {'confirmed': 1, 'dismissed': 2, 'pending': 1, 'linked': 1,
                       'decided': 3, 'precision': 1 / 3, 'sample': 'too few to judge'}
    assert t['C2']['precision'] == 1.0


def test_pending_and_linked_do_not_count_as_decisions():
    t = st.tally([ev('PENDING'), ev('LINKED')], 'camera')['C1']
    assert t['decided'] == 0 and t['precision'] is None


def test_review_times_and_median():
    rows = [ev('CONFIRMED', review_after=30), ev('DISMISSED', review_after=90), ev('PENDING')]
    assert st.review_seconds(rows) == [30.0, 90.0]
    assert st.median(st.review_seconds(rows)) == 60.0
    assert st.median([]) is None


def test_overdue_only_old_pending_oldest_first():
    rows = [ev('PENDING', mins_ago=2), ev('PENDING', mins_ago=20), ev('PENDING', mins_ago=9), ev('CONFIRMED', mins_ago=30)]
    late = st.overdue(rows, NOW)
    assert [(NOW - e['received_at']).seconds // 60 for e in late] == [20, 9]
