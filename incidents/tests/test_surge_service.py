"""
Pure-Python tests for the surge service (no Django needed):

    python -m pytest incidents/tests/test_surge_service.py
"""

from datetime import datetime, timedelta, timezone

from incidents.analytics import NORMAL, SURGE
from incidents.surge_service import BASELINE_WEEKS, assess_regions, weekly_counts

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


def days_ago(n, hours=0):
    return NOW - timedelta(days=n, hours=hours)


def test_rows_are_bucketed_into_seven_day_windows():
    rows = [
        ('GA', days_ago(0)),        # window 0 (most recent)
        ('GA', days_ago(6, 23)),    # still window 0
        ('GA', days_ago(7)),        # exactly 7 days old -> window 1
        ('GA', days_ago(20)),       # window 2
    ]
    recent, baseline = weekly_counts(rows, NOW)['GA']
    assert recent == 2
    assert baseline[0] == 1 and baseline[1] == 1
    assert len(baseline) == BASELINE_WEEKS


def test_future_and_too_old_rows_are_ignored():
    rows = [
        ('GA', NOW + timedelta(hours=1)),                         # clock skew / bad data
        ('GA', NOW - timedelta(days=7 * (BASELINE_WEEKS + 1))),   # just outside the baseline
        ('AS', days_ago(1)),
    ]
    counts = weekly_counts(rows, NOW)
    assert 'GA' not in counts
    assert counts['AS'][0] == 1


def test_a_sudden_spike_is_flagged_as_a_surge_with_a_region_name():
    rows = [('GA', days_ago(d)) for d in (1, 1, 2, 2, 3, 3, 4)]                 # 7 this week
    rows += [('GA', days_ago(7 * w + 3)) for w in range(1, 9)]                   # 1 per baseline week
    rows += [('AS', days_ago(3)), ('AS', days_ago(10)), ('AS', days_ago(17))]     # quiet

    results = assess_regions(rows, NOW)

    assert results[0]['region'] == 'GA'
    assert results[0]['region_name'] == 'Greater Accra'
    assert results[0]['status'] == SURGE
    assert {r['region']: r['status'] for r in results}['AS'] == NORMAL


def test_results_are_sorted_most_unusual_first():
    rows = [('NR', days_ago(1))] * 5 + [('UE', days_ago(1))] * 2 + [('NR', days_ago(9))]
    scores = [r['score'] for r in assess_regions(rows, NOW)]
    assert scores == sorted(scores, reverse=True)


def test_no_incidents_gives_no_regions():
    assert assess_regions([], NOW) == []
