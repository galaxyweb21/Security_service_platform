"""
One incident, in order: what happened, when, and who did it. Pure Python (no Django).

Events are plain dicts: ts (aware datetime), kind, title, who (a staff username or ''), detail. Citizens are never named: a citizen
report appears by its reference only. Long gaps between two steps are marked so a supervisor can see where time went. The gap limit is a
PLACEHOLDER for the agencies to set.
"""

LONG_GAP_SECONDS = 10 * 60

KIND_ORDER = {'report': 0, 'camera': 1, 'camera_review': 2, 'report_handled': 3, 'incident': 4, 'assigned': 5, 'en_route': 6,
              'on_scene': 7, 'cleared': 8, 'cancelled': 8}


def build(events, long_gap=LONG_GAP_SECONDS):
    """Sort events and add: since_start and since_prev (seconds) and long_gap (True when the wait before this step was long)."""
    ordered = sorted((e for e in events if e.get('ts') is not None), key=lambda e: (e['ts'], KIND_ORDER.get(e['kind'], 9), e['title']))
    out, first, prev = [], None, None
    for e in ordered:
        first = first or e['ts']
        since_prev = None if prev is None else max(0, int((e['ts'] - prev).total_seconds()))
        out.append(dict(e, since_start=max(0, int((e['ts'] - first).total_seconds())), since_prev=since_prev,
                        long_gap=since_prev is not None and since_prev >= long_gap))
        prev = e['ts']
    return out


def summary(timeline):
    """Headline numbers: first signal to incident opened, to first unit on scene, and to the last step."""
    def first_ts(kinds):
        return next((e['since_start'] for e in timeline if e['kind'] in kinds), None)
    return {
        'steps': len(timeline),
        'to_incident': first_ts({'incident'}), 'to_first_arrival': first_ts({'on_scene'}),
        'to_last_step': timeline[-1]['since_start'] if timeline else None,
        'long_gaps': sum(1 for e in timeline if e['long_gap']),
    }


def response_events(r):
    """Events for one unit's response. r: dict with unit, assigned_at, assigned_by, en_route_at, on_scene_at, cleared_at, status, updated_by, note."""
    u = r['unit']
    out = [{'ts': r['assigned_at'], 'kind': 'assigned', 'title': u + ' assigned', 'who': r.get('assigned_by') or '', 'detail': ''}]
    if r.get('en_route_at'):
        out.append({'ts': r['en_route_at'], 'kind': 'en_route', 'title': u + ' on its way', 'who': r.get('updated_by') or '', 'detail': ''})
    if r.get('on_scene_at'):
        out.append({'ts': r['on_scene_at'], 'kind': 'on_scene', 'title': u + ' on scene', 'who': r.get('updated_by') or '', 'detail': ''})
    if r.get('cleared_at'):
        cancelled = r.get('status') == 'CANCELLED'
        out.append({'ts': r['cleared_at'], 'kind': 'cancelled' if cancelled else 'cleared',
                    'title': u + (' stood down (cancelled)' if cancelled else ' cleared'), 'who': r.get('updated_by') or '', 'detail': r.get('note') or ''})
    return out
