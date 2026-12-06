"""
Turn raw incident timestamps into per-region surge assessments.

Pure Python (no Django): the view feeds it (region, reported_at) rows, which
keeps this unit-testable. The statistics live in incidents/analytics.py.

Windows are counted back from `now` in 7-day blocks: block 0 is the most
recent week and blocks 1..N are the baseline weeks. Rows in the future (bad
clocks, bad data) and rows older than the baseline are ignored.
"""

from datetime import timedelta

from core.regions import region_name

from .analytics import assess_region

WINDOW_DAYS = 7
BASELINE_WEEKS = 8
LOOKBACK_DAYS = WINDOW_DAYS * (BASELINE_WEEKS + 1)


def weekly_counts(rows, now, baseline_weeks=BASELINE_WEEKS, window_days=WINDOW_DAYS):
    """
    {region: (recent_count, [baseline weekly counts, most recent first])}

    Only regions with at least one incident in range appear.
    """
    window = timedelta(days=window_days)
    buckets = {}
    for region, reported_at in rows:
        age = now - reported_at
        if age < timedelta(0):
            continue
        index = int(age / window)
        if index > baseline_weeks:
            continue
        counts = buckets.setdefault(region, [0] * (baseline_weeks + 1))
        counts[index] += 1
    return {region: (counts[0], counts[1:]) for region, counts in buckets.items()}


def assess_regions(rows, now, baseline_weeks=BASELINE_WEEKS):
    """Assess every region in `rows`; highest score first."""
    assessments = []
    for region, (recent, baseline) in weekly_counts(rows, now, baseline_weeks).items():
        result = assess_region(recent, baseline)
        result['region'] = region
        result['region_name'] = region_name(region)
        assessments.append(result)
    assessments.sort(key=lambda a: (a['score'], a['recent']), reverse=True)
    return assessments
