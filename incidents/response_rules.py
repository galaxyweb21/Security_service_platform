"""
Rules for tracking a unit's response to an incident. Pure Python (no Django).

ASSIGNED -> EN_ROUTE -> ON_SCENE -> CLEARED, and a response can be CANCELLED
until the unit is on scene. Nothing can move backwards or skip a stage, so the
timestamps always tell a true story.
"""

from datetime import timedelta

ASSIGNED, EN_ROUTE, ON_SCENE, CLEARED, CANCELLED = 'ASSIGNED', 'EN_ROUTE', 'ON_SCENE', 'CLEARED', 'CANCELLED'

STATUSES = (ASSIGNED, EN_ROUTE, ON_SCENE, CLEARED, CANCELLED)
OPEN_STATUSES = (ASSIGNED, EN_ROUTE, ON_SCENE)

TRANSITIONS = {
    ASSIGNED: (EN_ROUTE, CANCELLED),
    EN_ROUTE: (ON_SCENE, CANCELLED),
    ON_SCENE: (CLEARED,),
    CLEARED: (),
    CANCELLED: (),
}

LABELS = {ASSIGNED: 'Assigned', EN_ROUTE: 'En route', ON_SCENE: 'On scene', CLEARED: 'Cleared', CANCELLED: 'Cancelled'}

# Which timestamp field each status sets.
TIME_FIELD = {EN_ROUTE: 'en_route_at', ON_SCENE: 'on_scene_at', CLEARED: 'cleared_at', CANCELLED: 'cleared_at'}

STALE_ASSIGNED_MINUTES = 10      # assigned but not yet moving
STALE_EN_ROUTE_MINUTES = 90      # travelling for far too long


def is_open(status):
    return status in OPEN_STATUSES


def next_statuses(status):
    return TRANSITIONS.get(status, ())


def check_transition(current, new):
    """None if allowed, otherwise a message saying why not."""
    if new not in STATUSES:
        return 'Unknown status.'
    if new == current:
        return f'Already {LABELS[current].lower()}.'
    if new not in TRANSITIONS.get(current, ()):
        if not TRANSITIONS.get(current):
            return f'This response is already {LABELS[current].lower()}.'
        return f'A response that is {LABELS[current].lower()} can go to: ' + ', '.join(LABELS[s] for s in TRANSITIONS[current]) + '.'
    return None


def unit_status_after(new_status, other_open_responses):
    """Availability the unit should have after this change."""
    if new_status in OPEN_STATUSES:
        return 'BUSY'
    return 'BUSY' if other_open_responses else 'AVAILABLE'


def seconds_between(start, end):
    if start is None or end is None:
        return None
    return max(0, int((end - start).total_seconds()))


def timings(assigned_at, en_route_at, on_scene_at, cleared_at):
    """Seconds for each leg (None when not reached yet)."""
    return {
        'to_depart': seconds_between(assigned_at, en_route_at),
        'travel': seconds_between(en_route_at, on_scene_at),
        'response': seconds_between(assigned_at, on_scene_at),          # assignment to arrival
        'on_scene': seconds_between(on_scene_at, cleared_at),
    }


def stale_warning(status, assigned_at, en_route_at, now):
    """A short warning when a response looks stuck, else ''."""
    if status == ASSIGNED and (seconds_between(assigned_at, now) or 0) > STALE_ASSIGNED_MINUTES * 60:
        return f'Assigned over {STALE_ASSIGNED_MINUTES} min ago and not yet moving'
    if status == EN_ROUTE and (seconds_between(en_route_at, now) or 0) > STALE_EN_ROUTE_MINUTES * 60:
        return f'En route for over {STALE_EN_ROUTE_MINUTES} min'
    return ''


def clean_note(note, limit=200):
    return ' '.join(str(note or '').split())[:limit]


MAX_LATE = timedelta(hours=6)       # a tap made offline is believed for this long, no longer
FUTURE_SLACK = timedelta(seconds=60)


def resolve_happened_at(claimed, now, floor=None):
    """
    When did the officer really tap? An update sent late carries the time of the tap. We believe it only if it is
    not in the future, not older than MAX_LATE, and not before the response's own earlier stage (floor).
    Returns (time_to_record, seconds_late). A claim we cannot believe is ignored and the server time is used.
    """
    if claimed is None or claimed > now + FUTURE_SLACK or now - claimed > MAX_LATE or (floor is not None and claimed < floor):
        return now, 0
    return min(claimed, now), max(0, int((now - claimed).total_seconds()))
