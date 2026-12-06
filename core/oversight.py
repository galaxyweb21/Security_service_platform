"""
Oversight review: what the audit trail says about how the platform is being used. Pure Python (no Django).

It points a human reviewer at things worth a look. It never says anyone did wrong: a busy shift, a night duty or a
training day can all trip these rules. Every number below is a PLACEHOLDER threshold for the agencies to set.
"""

from collections import Counter, defaultdict
from datetime import timedelta

SENSITIVE = frozenset({
    'PersonLookup', 'PersonList', 'PersonView', 'WantedList', 'VehicleLookup', 'VehicleList', 'StolenVehicleList',
    'WantedVehicleList', 'FaceMatch', 'FaceQuery', 'CitizenPhotoView', 'EvidenceExport', 'CameraCapture', 'CameraView',
    'OversightExport', 'TimelineExport',
})
DENIED = 'AccessDenied'
EXPORT = 'EvidenceExport'
THRESHOLDS = {
    'burst_count': 30,          # sensitive reads by one person inside one hour
    'night_count': 5,           # sensitive reads between 22:00 and 05:59 UTC (Ghana time is UTC)
    'denied_count': 5,          # refused requests by one person in the period
    'export_count': 5,          # evidence packs exported by one person in the period
}
NIGHT_HOURS = frozenset(list(range(22, 24)) + list(range(0, 6)))
ALLOWED_DAYS = (1, 7, 14, 30)
DEFAULT_DAYS = 7
ANON = '(not signed in)'


def clean_days(value, default=DEFAULT_DAYS):
    try:
        v = int(value)
    except (TypeError, ValueError):
        return default
    return v if v in ALLOWED_DAYS else default


def kind_of(object_repr):
    """'PersonLookup[GHA-***]' -> 'PersonLookup'."""
    return (object_repr or '').split('[', 1)[0].strip() or 'Other'


def _busiest_hour(times, window=timedelta(hours=1)):
    """Most entries inside any one-hour window (two pointers over sorted times)."""
    times = sorted(times)
    best, lo = 0, 0
    for hi, t in enumerate(times):
        while t - times[lo] >= window:
            lo += 1
        best = max(best, hi - lo + 1)
    return best


def summarise(entries, now, days=DEFAULT_DAYS, thresholds=None):
    """entries: dicts with ts (aware datetime), kind, user (None for nobody)."""
    th = dict(THRESHOLDS, **(thresholds or {}))
    since = now - timedelta(days=days)
    rows = [e for e in entries if since <= e['ts'] <= now]
    by_kind = Counter(e['kind'] for e in rows)
    users = defaultdict(lambda: {'total': 0, 'sensitive': 0, 'denied': 0, 'exports': 0, 'night': 0, 'times': []})
    for e in rows:
        u = users[e['user'] or ANON]
        u['total'] += 1
        if e['kind'] == DENIED:
            u['denied'] += 1
        if e['kind'] in SENSITIVE:
            u['sensitive'] += 1
            u['times'].append(e['ts'])
            if e['ts'].hour in NIGHT_HOURS:
                u['night'] += 1
        if e['kind'] == EXPORT:
            u['exports'] += 1

    findings = []
    for name, u in users.items():
        peak = _busiest_hour(u['times'])
        if peak >= th['burst_count']:
            findings.append({'level': 'review', 'user': name, 'title': 'Burst of sensitive lookups',
                             'detail': '%d sensitive reads inside one hour (threshold %d).' % (peak, th['burst_count'])})
        if u['night'] >= th['night_count']:
            findings.append({'level': 'note', 'user': name, 'title': 'Night-time sensitive reads',
                             'detail': '%d sensitive reads between 22:00 and 05:59 (threshold %d).' % (u['night'], th['night_count'])})
        if u['denied'] >= th['denied_count']:
            findings.append({'level': 'review', 'user': name, 'title': 'Repeated refused requests',
                             'detail': '%d requests were refused (threshold %d).' % (u['denied'], th['denied_count'])})
        if u['exports'] >= th['export_count']:
            findings.append({'level': 'note', 'user': name, 'title': 'Many evidence exports',
                             'detail': '%d evidence packs exported (threshold %d).' % (u['exports'], th['export_count'])})
    findings.sort(key=lambda f: (f['level'] != 'review', f['user'], f['title']))

    people = sorted(({'user': n, 'total': u['total'], 'sensitive': u['sensitive'], 'denied': u['denied'],
                      'exports': u['exports'], 'peak_hour': _busiest_hour(u['times'])} for n, u in users.items()),
                    key=lambda p: (-p['sensitive'], -p['total'], p['user']))
    daily = Counter(e['ts'].date() for e in rows)
    return {
        'total': len(rows), 'sensitive': sum(1 for e in rows if e['kind'] in SENSITIVE),
        'people': people[:15], 'n_people': len(people),
        'by_kind': sorted(by_kind.items(), key=lambda kv: (-kv[1], kv[0]))[:15],
        'daily': sorted(daily.items()), 'findings': findings, 'thresholds': th,
    }
