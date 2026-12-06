"""
Response performance over weeks, by agency, region and severity. Pure Python (no Django).

Time that counts: from a unit being assigned to its "on scene" press. Responses that were cancelled are counted
separately, and responses still open past the target are shown as "not reached yet" rather than being hidden, because
leaving out the slow ones would flatter the numbers.

The target times below are PLACEHOLDERS to show how the report works. They are not official standards: the Police
Service, GNFS and the National Ambulance Service must set their own, and then they are changed in one place (TARGETS_MIN
here, or PERFORMANCE_TARGETS_MIN in the settings).
"""

from datetime import timedelta

from .shift_summary import median, percentile

TARGETS_MIN = {'CRITICAL': 10, 'HIGH': 15, 'MEDIUM': 30, 'LOW': 60}
ALLOWED_DAYS = (7, 14, 30, 60, 90)
DEFAULT_DAYS = 30
CANCELLED = 'CANCELLED'


def clean_days(value, default=DEFAULT_DAYS):
    try:
        v = int(value)
    except (TypeError, ValueError):
        return default
    return v if v in ALLOWED_DAYS else default


def _secs(a, b):
    if a is None or b is None or b < a:
        return None
    return (b - a).total_seconds()


def _stats(rows, targets, now):
    reached = [r for r in rows if r['response'] is not None]
    n_open_late = 0
    met = 0
    for r in rows:
        limit = targets.get(r['severity'], 60) * 60
        if r['response'] is not None:
            if r['response'] <= limit:
                met += 1
        elif r['status'] != CANCELLED and r['age'] is not None and r['age'] > limit:
            n_open_late += 1
    judged = len(reached) + n_open_late            # on time or late: a response still inside its target is not judged yet
    times = [r['response'] for r in reached]
    return {
        'n': len(rows), 'reached': len(reached), 'cancelled': sum(1 for r in rows if r['status'] == CANCELLED),
        'median': median(times), 'p90': percentile(times, 90),
        'met': met, 'judged': judged, 'met_pct': round(100.0 * met / judged) if judged else None,
        'late_unreached': n_open_late,
    }


def _prepare(responses, now):
    out = []
    for r in responses:
        out.append({
            'incident': r.get('incident_id'), 'unit': r.get('unit'), 'agency': r.get('agency') or '?',
            'region': r.get('region') or '?', 'severity': r.get('severity') or 'MEDIUM', 'status': r.get('status'),
            'assigned_at': r['assigned_at'], 'response': _secs(r['assigned_at'], r.get('on_scene_at')),
            'age': _secs(r['assigned_at'], now)})
    return out


def _group(rows, key, targets, now, order=None):
    groups = {}
    for r in rows:
        groups.setdefault(r[key], []).append(r)
    keys = list(order) if order else sorted(groups, key=lambda k: (-len(groups[k]), str(k)))
    return [dict(key=k, **_stats(groups[k], targets, now)) for k in keys if k in groups]


def week_start(d):
    d = d.date() if hasattr(d, 'date') else d
    return d - timedelta(days=d.weekday())


def summarise(responses, now, days=DEFAULT_DAYS, targets=None):
    """responses: dicts with incident_id, unit, agency, region, severity, status, assigned_at, on_scene_at (datetimes)."""
    targets = targets or TARGETS_MIN
    since = now - timedelta(days=days)
    rows = _prepare([r for r in responses if r['assigned_at'] >= since], now)
    weeks = {}
    for r in rows:
        weeks.setdefault(week_start(r['assigned_at']), []).append(r)
    weekly = [dict(week=w, **_stats(weeks[w], targets, now)) for w in sorted(weeks)]
    slowest = sorted((r for r in rows if r['response'] is not None), key=lambda r: -r['response'])[:5]
    return {
        'days': days, 'targets': dict(targets), 'overall': _stats(rows, targets, now),
        'by_agency': _group(rows, 'agency', targets, now),
        'by_region': _group(rows, 'region', targets, now),
        'by_severity': _group(rows, 'severity', targets, now, order=('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')),
        'weekly': weekly,
        'slowest': [{'incident': r['incident'], 'unit': r['unit'], 'severity': r['severity'], 'seconds': r['response']} for r in slowest],
    }
