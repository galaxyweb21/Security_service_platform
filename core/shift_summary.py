"""
Aggregation for the end-of-shift summary. Pure Python (no Django): it takes
plain dicts, so it is unit-tested without a database.

Inputs
  incidents: [{'type','severity','region','resolved': bool, 'reported_at': datetime}]
  responses: [{'unit','status','assigned_at','en_route_at','on_scene_at','cleared_at'}]
"""

from datetime import timedelta

SEVERITY_ORDER = ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')
ALLOWED_HOURS = (4, 8, 12, 24, 48, 72)
DEFAULT_HOURS = 12


def clean_hours(value, default=DEFAULT_HOURS):
    """Only whitelisted shift lengths are accepted, so the query can never be made huge."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return n if n in ALLOWED_HOURS else default


def window(now, hours):
    return now - timedelta(hours=hours), now


def median(values):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    mid = len(vals) // 2
    return vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2.0


def percentile(values, pct):
    """Nearest-rank percentile (pct 0-100)."""
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    k = max(0, min(len(vals) - 1, int(-(-pct * len(vals) // 100)) - 1))
    return vals[k]


def _secs(a, b):
    if a is None or b is None or b < a:
        return None
    return (b - a).total_seconds()


def count_by(rows, key, order=None):
    counts = {}
    for r in rows:
        counts[r[key]] = counts.get(r[key], 0) + 1
    keys = list(order) if order else sorted(counts, key=lambda k: (-counts[k], str(k)))
    return [(k, counts.get(k, 0)) for k in keys if counts.get(k, 0)]


def response_times(responses):
    """Seconds from dispatch to 'on scene' (the figure that matters), plus travel and on-scene time."""
    to_scene, travel, on_scene = [], [], []
    for r in responses:
        to_scene.append(_secs(r.get('assigned_at'), r.get('on_scene_at')))
        travel.append(_secs(r.get('en_route_at'), r.get('on_scene_at')))
        on_scene.append(_secs(r.get('on_scene_at'), r.get('cleared_at')))
    clean = lambda xs: [x for x in xs if x is not None]   # noqa: E731
    to_scene = clean(to_scene)
    return {
        'n': len(to_scene),
        'median': median(to_scene), 'p90': percentile(to_scene, 90),
        'slowest': max(to_scene) if to_scene else None,
        'median_travel': median(clean(travel)), 'median_on_scene': median(clean(on_scene)),
    }


def summarise(incidents, responses, now, hours, unattended_after_minutes=15):
    """
    One dict with everything the report shows.
    `unattended`: incidents still open with no unit assigned, older than the threshold.
    """
    open_inc = [i for i in incidents if not i['resolved']]
    assigned_ids = {r['incident_id'] for r in responses if r.get('incident_id') is not None}
    cutoff = now - timedelta(minutes=unattended_after_minutes)
    unattended = [i for i in open_inc if i.get('id') not in assigned_ids and i['reported_at'] <= cutoff]
    by_status = count_by(responses, 'status')
    return {
        'hours': hours,
        'total': len(incidents),
        'open': len(open_inc),
        'resolved': len(incidents) - len(open_inc),
        'critical': sum(1 for i in incidents if i['severity'] == 'CRITICAL'),
        'by_type': count_by(incidents, 'type'),
        'by_severity': count_by(incidents, 'severity', SEVERITY_ORDER),
        'by_region': count_by(incidents, 'region'),
        'responses': len(responses),
        'responses_by_status': by_status,
        'times': response_times(responses),
        'units_used': len({r['unit'] for r in responses}),
        'unattended': unattended,
    }
