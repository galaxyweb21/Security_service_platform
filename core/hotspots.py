"""
Simple, explainable hotspot outlook. Pure Python (no Django).

This is a statistical baseline, not machine learning and not a prediction of
individual crimes. For each region it combines:

  * recent activity   - incidents in the look-back window, newer ones weighted
                        more (half-life HALF_LIFE_DAYS);
  * time of day       - how much of that activity falls in each 4-hour band,
                        smoothed so one odd night does not dominate;
  * trend             - last 7 days against the 7 days before.

The outlook is "expected incidents in the next N hours". Regions are ranked
against each other, and every row says how much data stands behind it, so a
region with only a handful of records is marked low-confidence instead of
looking certain.
"""

import math
from datetime import timedelta

LOOKBACK_DAYS = 28
HALF_LIFE_DAYS = 14.0
BANDS = 6                      # 4-hour bands
MIN_INCIDENTS = 10             # below this a region is "low confidence"
ALLOWED_HORIZONS = (6, 12, 24)
DEFAULT_HORIZON = 12


def clean_horizon(value, default=DEFAULT_HORIZON):
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return n if n in ALLOWED_HORIZONS else default


def band(hour):
    return (hour % 24) // 4


def _weight(age_days):
    return 0.5 ** (max(age_days, 0.0) / HALF_LIFE_DAYS)


def region_outlook(times, now, horizon):
    """
    times: datetimes of one region's incidents (any order, within or beyond the look-back).
    Returns dict(expected, trend, count, confidence, peak_band).
    """
    start = now - timedelta(days=LOOKBACK_DAYS)
    recent = [t for t in times if start <= t <= now]
    count = len(recent)
    weights = [_weight((now - t).total_seconds() / 86400.0) for t in recent]
    total_w = sum(weights)

    # Weighted incidents per hour, normalised by the weighted length of the window.
    window_w = sum(_weight(d / 24.0) for d in range(LOOKBACK_DAYS * 24))
    rate = total_w / window_w if window_w else 0.0

    per_band = [0.0] * BANDS
    for t, w in zip(recent, weights):
        per_band[band(t.hour)] += w
    mean_band = total_w / BANDS if total_w else 0.0
    factors = [(per_band[b] + 1.0) / (mean_band + 1.0) for b in range(BANDS)]   # +1 smooths small samples

    expected = 0.0
    for h in range(horizon):
        hour = (now + timedelta(hours=h + 1)).hour
        expected += rate * factors[band(hour)]

    last7 = sum(1 for t in recent if t > now - timedelta(days=7))
    prev7 = sum(1 for t in recent if now - timedelta(days=14) < t <= now - timedelta(days=7))
    if last7 + prev7 < 4:
        trend = 'flat'
    elif last7 >= prev7 * 1.3 + 1:
        trend = 'rising'
    elif prev7 >= last7 * 1.3 + 1:
        trend = 'falling'
    else:
        trend = 'flat'

    peak = max(range(BANDS), key=lambda b: per_band[b]) if total_w else None
    return {
        'expected': expected, 'trend': trend, 'count': count,
        'confidence': 'ok' if count >= MIN_INCIDENTS else 'low', 'peak_band': peak,
    }


def band_label(b):
    return None if b is None else '%02d:00-%02d:00' % (b * 4, (b * 4 + 4) % 24)


def rank(by_region, now, horizon):
    """
    by_region: {region_code: [datetime, ...]}.
    Returns rows sorted by expected incidents, each with a relative level:
    'high' (>= 1.5x the average of regions with activity), 'medium' (>= 0.75x), else 'low'.
    """
    rows = []
    for code, times in by_region.items():
        o = region_outlook(times, now, horizon)
        o['region'] = code
        o['peak_label'] = band_label(o['peak_band'])
        rows.append(o)
    active = [r['expected'] for r in rows if r['expected'] > 0]
    avg = sum(active) / len(active) if active else 0.0
    for r in rows:
        if avg and r['expected'] >= 1.5 * avg:
            r['level'] = 'high'
        elif avg and r['expected'] >= 0.75 * avg:
            r['level'] = 'medium'
        else:
            r['level'] = 'low'
        r['expected'] = round(r['expected'], 2)
    rows.sort(key=lambda r: (-r['expected'], r['region']))
    return rows
