"""
Rules that turn "people seen in this frame" into camera detections. Pure Python (no OpenCV), so it is unit-tested.

Everything is anonymous: people are only points (the centre of a detected body) that are followed from frame to frame
with a short-lived id such as "trk-4". No face, name, plate or appearance data is kept, and ids vanish when the person
leaves the picture.

Coordinates are normalised 0..1 across the picture (x to the right, y downward), so zones do not depend on resolution.
"""

import math

DEFAULTS = {
    'crowd_min': 6,             # this many people at once counts as a crowd...
    'crowd_seconds': 5.0,       # ...if it lasts this long
    'intrusion_seconds': 2.0,   # someone inside a restricted zone for this long
    'loiter_seconds': 60.0,     # someone staying in view (or in the loiter zone) this long
    'restricted_zones': [],     # list of polygons [[x, y], ...]
    'loiter_zone': None,        # polygon, or None for "anywhere in view"
}


def point_in_polygon(x, y, poly):
    """Ray casting. poly: list of [x, y]. Points exactly on an edge may go either way."""
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def in_any(x, y, polygons):
    return any(point_in_polygon(x, y, p) for p in polygons)


def clean_config(raw):
    """Merge user config over defaults and refuse nonsense (so a typo cannot silently disable a rule)."""
    cfg = dict(DEFAULTS)
    cfg.update(raw or {})
    for key in ('crowd_min',):
        cfg[key] = int(cfg[key])
        if cfg[key] < 2:
            raise ValueError('crowd_min must be at least 2')
    for key in ('crowd_seconds', 'intrusion_seconds', 'loiter_seconds'):
        cfg[key] = float(cfg[key])
        if cfg[key] <= 0:
            raise ValueError(key + ' must be positive')
    zones = list(cfg['restricted_zones'] or [])
    if cfg['loiter_zone']:
        zones = zones + [cfg['loiter_zone']]
    for poly in zones:
        if len(poly) < 3 or any(not (0 <= p[0] <= 1 and 0 <= p[1] <= 1) for p in poly):
            raise ValueError('zones need 3+ points with x and y between 0 and 1')
    return cfg


class CentroidTracker:
    """Follows points between frames by nearest distance. A track is forgotten after `max_missing_s` unseen."""

    def __init__(self, max_dist=0.12, max_missing_s=3.0):
        self.max_dist = max_dist
        self.max_missing_s = max_missing_s
        self.tracks = {}          # id -> {'x','y','first','last'}
        self._n = 0

    def update(self, points, now):
        unmatched = list(range(len(points)))
        pairs = sorted(((math.hypot(t['x'] - points[i][0], t['y'] - points[i][1]), tid, i)
                        for tid, t in self.tracks.items() for i in unmatched), key=lambda p: p[0])
        used_t, used_p = set(), set()
        for dist, tid, i in pairs:
            if dist > self.max_dist or tid in used_t or i in used_p:
                continue
            t = self.tracks[tid]
            t['x'], t['y'], t['last'] = points[i][0], points[i][1], now
            used_t.add(tid)
            used_p.add(i)
        for i, (x, y) in enumerate(points):
            if i not in used_p:
                self._n += 1
                self.tracks['trk-%d' % self._n] = {'x': x, 'y': y, 'first': now, 'last': now}
        for tid in [k for k, t in self.tracks.items() if now - t['last'] > self.max_missing_s]:
            del self.tracks[tid]
        return {tid: t for tid, t in self.tracks.items() if t['last'] == now}


class RuleEngine:
    def __init__(self, config=None):
        self.cfg = clean_config(config)
        self._crowd_since = None
        self._inside_since = {}      # track id -> time first seen inside a restricted zone

    def evaluate(self, visible, now):
        """visible: {track_id: {'x','y','first','last'}} as returned by CentroidTracker.update. Returns detections."""
        c = self.cfg
        out = []

        # Crowd: enough people at once, for long enough.
        if len(visible) >= c['crowd_min']:
            if self._crowd_since is None:
                self._crowd_since = now
            if now - self._crowd_since >= c['crowd_seconds']:
                conf = min(0.9, 0.55 + 0.05 * (len(visible) - c['crowd_min']))
                out.append(('CROWD', round(conf, 2), ''))
        else:
            self._crowd_since = None

        # Intrusion: inside a restricted zone for a moment (so one noisy frame does not alarm).
        zones = c['restricted_zones']
        seen_inside = set()
        for tid, t in visible.items():
            if zones and in_any(t['x'], t['y'], zones):
                seen_inside.add(tid)
                since = self._inside_since.setdefault(tid, now)
                if now - since >= c['intrusion_seconds']:
                    out.append(('INTRUSION', 0.7, tid))
        for tid in list(self._inside_since):
            if tid not in seen_inside:
                del self._inside_since[tid]

        # Loitering: the same person stays for a long time (in the loiter zone, or anywhere in view).
        lz = c['loiter_zone']
        for tid, t in visible.items():
            if lz and not point_in_polygon(t['x'], t['y'], lz):
                continue
            if now - t['first'] >= c['loiter_seconds']:
                out.append(('LOITERING', 0.6, tid))
        return out


class Cooldown:
    """Lets each (kind, track) through at most once per `seconds`."""

    def __init__(self, seconds=30.0):
        self.seconds = seconds
        self._last = {}

    def allow(self, kind, track, now):
        key = (kind, track if kind != 'CROWD' else '')
        if now - self._last.get(key, -1e18) < self.seconds:
            return False
        self._last[key] = now
        return True
