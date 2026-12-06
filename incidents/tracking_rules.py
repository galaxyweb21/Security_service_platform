"""
Rules for live unit tracking. Pure Python (no Django).

A responder's phone sends its position while they choose to share it. The server
only trusts a position that is inside Ghana, reasonably accurate and physically
possible, and it stops using a position once it gets old, falling back to the
station's fixed location.
"""

import math
from datetime import datetime  # noqa: F401  (documented types)

GHANA_LAT = (3.9, 12.0)         # Ghana's box plus a small margin
GHANA_LON = (-4.0, 2.0)
MAX_ACCURACY_M = 150.0          # a fix worse than this is refused (cell-tower guesses, indoors)
MIN_INTERVAL_S = 4.0            # faster than this is ignored
MAX_SPEED_KMH = 250.0           # anything faster between two fixes is a jump, not travel
LIVE_SECONDS = 120              # "live" dot
FRESH_SECONDS = 300             # position still used for dispatch and routing
NEW_SESSION_GAP_S = 15 * 60     # a fix after this long a gap is audited as a new tracking session
TRAIL_MAX_POINTS = 60
TRAIL_MIN_MOVE_M = 25.0
RETENTION_HOURS = 12


def haversine_m(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _num(value):
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def validate_fix(data):
    """(cleaned, error). Accuracy, speed and heading are optional."""
    if not isinstance(data, dict):
        return None, 'Body must be a JSON object.'
    lat, lon = _num(data.get('lat')), _num(data.get('lon'))
    if lat is None or lon is None:
        return None, 'lat and lon must be numbers.'
    if not (GHANA_LAT[0] <= lat <= GHANA_LAT[1] and GHANA_LON[0] <= lon <= GHANA_LON[1]):
        return None, 'That position is outside Ghana.'
    acc = _num(data.get('accuracy'))
    if acc is not None and acc < 0:
        return None, 'accuracy cannot be negative.'
    if acc is not None and acc > MAX_ACCURACY_M:
        return None, 'Position too imprecise (%d m). Move outside or wait for a better GPS fix.' % round(acc)
    speed = _num(data.get('speed'))
    heading = _num(data.get('heading'))
    return {
        'lat': round(lat, 6), 'lon': round(lon, 6),
        'accuracy': None if acc is None else round(acc, 1),
        'speed': None if speed is None or speed < 0 else round(speed, 1),   # metres per second
        'heading': None if heading is None or not (0 <= heading <= 360) else round(heading, 0),
    }, None


def check_movement(prev, new, dt_seconds):
    """
    prev/new: (lat, lon). Returns None if fine, else 'too_soon' or 'jump'.
    The very first fix (prev None) is always fine.
    """
    if prev is None:
        return None
    if dt_seconds < MIN_INTERVAL_S:
        return 'too_soon'
    dist = haversine_m(prev[0], prev[1], new[0], new[1])
    if dt_seconds > 0 and dist / dt_seconds * 3.6 > MAX_SPEED_KMH and dist > 500:
        return 'jump'
    return None


def freshness(age_seconds):
    if age_seconds is None:
        return 'none'
    if age_seconds <= LIVE_SECONDS:
        return 'live'
    return 'recent' if age_seconds <= FRESH_SECONDS else 'stale'


def update_trail(trail, lat, lon, ts):
    """Append a breadcrumb only if the unit moved enough; keep the newest TRAIL_MAX_POINTS. ts is epoch seconds."""
    trail = list(trail or [])
    if trail:
        last = trail[-1]
        if haversine_m(last[0], last[1], lat, lon) < TRAIL_MIN_MOVE_M:
            return trail
    trail.append([lat, lon, int(ts)])
    return trail[-TRAIL_MAX_POINTS:]


def effective_position(station, live, now_ts):
    """
    station: (lat, lon). live: None or (lat, lon, reported_ts).
    Returns (lat, lon, source, age_seconds) where source is 'live' (fix within FRESH_SECONDS) or 'station'.
    """
    if live is not None:
        age = max(0.0, now_ts - live[2])
        if age <= FRESH_SECONDS:
            return live[0], live[1], 'live', age
    return station[0], station[1], 'station', None
