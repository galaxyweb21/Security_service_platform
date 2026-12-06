"""
Check requests: send the nearest available unit to LOOK at an unconfirmed camera alert or citizen report. Pure Python (no Django).

A check is not an incident. It never creates one: the officer reports what they found and a dispatcher still decides.
Distances are straight-line times a road factor, ETAs use a flat speed (see dispatch.py): they order the choices, they do not promise.
"""

import incidents.dispatch as dispatch

SENT, EN_ROUTE, AT_PLACE, REPORTED, CANCELLED = 'SENT', 'EN_ROUTE', 'AT_PLACE', 'REPORTED', 'CANCELLED'
STATUSES = (SENT, EN_ROUTE, AT_PLACE, REPORTED, CANCELLED)
OPEN_STATUSES = (SENT, EN_ROUTE, AT_PLACE)
TRANSITIONS = {SENT: (EN_ROUTE, CANCELLED), EN_ROUTE: (AT_PLACE, CANCELLED), AT_PLACE: (REPORTED, CANCELLED), REPORTED: (), CANCELLED: ()}
LABELS = {SENT: 'Sent', EN_ROUTE: 'On the way', AT_PLACE: 'At the place', REPORTED: 'Reported back', CANCELLED: 'Cancelled'}

REAL, FALSE_ALARM, UNCLEAR = 'REAL', 'FALSE_ALARM', 'UNCLEAR'
OUTCOMES = (REAL, FALSE_ALARM, UNCLEAR)
OUTCOME_LABELS = {REAL: 'Real: needs an incident', FALSE_ALARM: 'False alarm', UNCLEAR: 'Could not tell'}

CAMERA, REPORT = 'CAMERA', 'REPORT'
SOURCE_KINDS = (CAMERA, REPORT)
MAX_OPEN_PER_SOURCE = 3      # placeholder: stops one alert pulling in every unit nearby
MIN_REPORT_NOTE = 10
NEAREST_LIMIT = 5
MAX_KM = 60.0                # a check is a quick look, so units further than this are not offered


def is_open(status):
    return status in OPEN_STATUSES


def next_statuses(status):
    return TRANSITIONS.get(status, ())


def check_transition(current, new):
    """Returns an error message, or '' if the move is allowed."""
    if new not in STATUSES:
        return 'Unknown status.'
    if new == current:
        return 'Already %s.' % LABELS[current].lower()
    if new not in TRANSITIONS.get(current, ()):
        return 'Cannot go from "%s" to "%s".' % (LABELS.get(current, current), LABELS[new])
    return ''


def check_report(outcome, note):
    """When reporting back: an outcome and a few words on what was seen. Returns an error message or ''."""
    if outcome not in OUTCOMES:
        return 'Say what you found: real, false alarm, or could not tell.'
    if len((note or '').strip()) < MIN_REPORT_NOTE:
        return 'Write what you saw (at least %d characters).' % MIN_REPORT_NOTE
    return ''


def clean_note(note, limit=200):
    return ' '.join(str(note or '').split())[:limit]


def primary_agency(incident_type):
    """Which agency would normally respond first to this kind of event. Police when unknown."""
    rules = dispatch.AGENCY_RULES.get(incident_type) or []
    for agency, role, _ in rules:
        if role == 'primary':
            return agency
    return dispatch.POLICE


def nearest_units(lat, lon, units, agency=None, limit=NEAREST_LIMIT, max_km=MAX_KM):
    """
    units: dicts as built by unit_registry.unit_to_dict (id, agency, name, lat, lon, position_source, status).
    Returns (choices nearest first, number skipped because busy or offline). Only AVAILABLE units are offered.
    """
    out, skipped = [], 0
    for u in units:
        if agency and u['agency'] != agency:
            continue
        if u.get('status') != dispatch.AVAILABLE:
            skipped += 1
            continue
        km = dispatch.haversine_km(lat, lon, u['lat'], u['lon'])
        road_km = km * dispatch.ROAD_FACTOR
        if km > max_km:
            continue
        speed = dispatch.SPEED_KMH.get(u['agency'], 40)
        out.append({'code': u['id'], 'name': u['name'], 'agency': u['agency'], 'km': round(road_km, 1),
                    'eta_minutes': max(1, round(road_km / speed * 60)), 'basis': u.get('position_source', 'station')})
    out.sort(key=lambda c: (c['km'], c['code']))
    return out[:limit], skipped
