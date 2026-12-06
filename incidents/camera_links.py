"""
"Possible same movement" between cameras. Pure Python (no Django).

Given detections from different cameras, this finds chains such as
    Camera A at 14:02  ->  Camera B at 14:09  ->  Camera C at 14:20
where the time and distance between them are physically plausible for the kind of detection (a crowd or a fire
cannot travel; a person or a vehicle can). It is a *lead for an operator*, never an identification:

  * It does not look at faces or bodies and knows nothing about who or what was seen.
  * It only uses where the cameras are, when each detection happened, and what kind it was.
  * Each chain says how many other explanations are possible, and an operator must look at the footage.
"""

import math

# kind -> maximum plausible speed (km/h). Kinds not listed here cannot move, so they are never linked.
MOVING_KINDS = {
    'COLLISION': 120.0,           # a vehicle leaving the scene
    'PERSON_DOWN': None,          # a person who is down is not travelling
    'INTRUSION': 20.0,            # someone on foot or a bicycle
    'LOITERING': 20.0,
    'VIOLENCE_SUSPECTED': 20.0,
    'WEAPON_SUSPECTED': 20.0,
    'OTHER': 20.0,
}
MAX_GAP_MIN = 30            # a later detection more than this after the previous one is not linked
MIN_GAP_S = 20              # two detections closer in time than this are not a journey between cameras
MAX_HOP_KM = 25.0
MIN_SPEED_FLOOR_KMH = 0.0


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def plausible(a, b):
    """Could the same moving thing have gone from detection a to detection b? Returns (ok, km, kmh)."""
    if a['camera'] == b['camera'] or a['kind'] != b['kind']:
        return False, 0.0, 0.0
    cap = MOVING_KINDS.get(a['kind'])
    if cap is None:
        return False, 0.0, 0.0
    dt = (b['at'] - a['at']).total_seconds()
    if dt < MIN_GAP_S or dt > MAX_GAP_MIN * 60:
        return False, 0.0, 0.0
    km = haversine_km(a['lat'], a['lon'], b['lat'], b['lon'])
    if km > MAX_HOP_KM:
        return False, km, 0.0
    kmh = km / (dt / 3600.0)
    return kmh <= cap, km, kmh


def find_chains(events, max_chains=40):
    """
    events: dicts with id, camera, name, lat, lon, kind, at (datetime), status.
    Returns the chains of two or more cameras, most recent first:
      {'kind', 'points': [{id, camera, name, lat, lon, at, status}, ...], 'hops': [{km, kmh, minutes}], 'strength'}
    Each detection joins at most one chain, and each links onward to the nearest plausible later one.
    """
    rows = sorted((e for e in events if e.get('kind') in MOVING_KINDS), key=lambda e: e['at'])
    nxt = {}
    taken = set()
    for i, a in enumerate(rows):
        best = None
        for j in range(i + 1, len(rows)):
            b = rows[j]
            if j in taken:
                continue
            ok, km, kmh = plausible(a, b)
            if ok and (best is None or km < best[1]):
                best = (j, km, kmh)
        if best:
            nxt[i] = best
            taken.add(best[0])
    starts = [i for i in nxt if i not in taken]
    chains = []
    for s in starts:
        pts, hops, i = [rows[s]], [], s
        while i in nxt:
            j, km, kmh = nxt[i]
            hops.append({'km': round(km, 2), 'kmh': round(kmh, 1),
                         'minutes': round((rows[j]['at'] - rows[i]['at']).total_seconds() / 60.0, 1)})
            pts.append(rows[j])
            i = j
        cap = MOVING_KINDS[rows[s]['kind']]
        worst = max((h['kmh'] for h in hops), default=0.0)
        strength = 'plausible' if worst <= cap * 0.5 else 'stretched'     # near the speed limit is a weaker lead
        chains.append({'kind': rows[s]['kind'], 'strength': strength, 'hops': hops,
                       'points': [{k: p[k] for k in ('id', 'camera', 'name', 'lat', 'lon', 'at', 'status')} for p in pts]})
    chains.sort(key=lambda c: c['points'][-1]['at'], reverse=True)
    return chains[:max_chains]
