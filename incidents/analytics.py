"""
Incident trend analytics (pure Python, no Django).

What this is: simple, explainable anomaly detection for resource
pre-positioning. For one region it compares the most recent week's incident
count with the weekly counts of the preceding weeks and flags a surge when
the recent count is well above that baseline.

What this is not: a predictor of crime, and nothing about individuals. It
describes where incident volume is unusual so fire, ambulance and patrol
resources can be moved before they are asked for.

Method
------
    baseline mean   mu    = mean of the previous weekly counts
    baseline spread sigma = sample standard deviation of those counts
    effective spread s    = max(sigma, sqrt(mu), 1.0)
    score z               = (recent - mu) / s

The `sqrt(mu)` floor is the Poisson standard deviation. Without it, a region
whose baseline happened to be flat (sigma = 0) would flag a surge on a single
extra incident. A surge also needs at least `min_recent` incidents.
"""

import math

SURGE = 'surge'
ELEVATED = 'elevated'
NORMAL = 'normal'


def assess_region(recent, baseline_weeks, z_surge=2.0, z_elevated=1.0, min_recent=3):
    """
    Assess one region.

    Args:
        recent: incidents in the most recent complete window (e.g. last 7 days)
        baseline_weeks: list of weekly counts for the preceding weeks
        z_surge: z-score at/above which the region is a 'surge'
        z_elevated: z-score at/above which it is 'elevated'
        min_recent: minimum recent count for a 'surge' (small numbers are noise)

    Returns a dict with recent, baseline_mean, baseline_std, score, status.
    """
    n = len(baseline_weeks)
    mean = (sum(baseline_weeks) / n) if n else 0.0
    if n > 1:
        variance = sum((c - mean) ** 2 for c in baseline_weeks) / (n - 1)
        std = math.sqrt(variance)
    else:
        std = 0.0

    spread = max(std, math.sqrt(mean), 1.0)
    score = (recent - mean) / spread

    if score >= z_surge and recent >= min_recent:
        status = SURGE
    elif score >= z_elevated and recent >= 2:
        status = ELEVATED
    else:
        status = NORMAL

    return {
        'recent': recent,
        'baseline_mean': round(mean, 2),
        'baseline_std': round(std, 2),
        'score': round(score, 2),
        'status': status,
    }
