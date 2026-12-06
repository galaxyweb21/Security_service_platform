"""
Face search and tracking for a serious-crime case. Pure Python (no Django).

WHAT THIS IS: a way for authorised staff to take a face captured at a crime scene, get a ranked list of POSSIBLE matches from the
registry, decide as a person whether one of them is right, and, with a second person's approval, follow later sightings of that same
face across cameras for a short time.

WHAT IT IS NOT: it never names anyone by itself, never scans for people nobody asked about, and never acts. Every score is a
similarity between two number lists, not a probability that two photos show the same person. This build uses SYNTHETIC embeddings;
real use needs NIA authorisation (L.I. 2523), a data protection impact assessment, and an accuracy and bias test on real faces.
All numbers below are PLACEHOLDERS for the agencies and the Data Protection Commission to set.
"""

import math
import random

import incidents.camera_links as links

MIN_SCORE = 0.80                 # below this a registry face is not shown as a candidate
STRONG, POSSIBLE = 0.95, 0.88    # wording bands only; they are not probabilities
MAX_CANDIDATES = 5
TRACK_MATCH_SCORE = 0.90         # a later sighting must be at least this similar to the confirmed person's registry face
TRACK_HOURS = 12                 # an approved track ends by itself
SIGHTING_RETENTION_HOURS = 24    # raw face data from cameras is deleted after this
MAX_TRACK_POINTS = 60
FLEE_SPEED_CAP_KMH = 120.0       # faster than this between two cameras cannot be one person
MIN_CASE_REF = 6
MIN_REASON = 20
MIN_NOTE = 20
EMBEDDING_SIZE = 128


def similarity(a, b):
    """Pearson correlation of two equal-length lists, in [-1, 1]. Bad input scores 0.0 (never raises)."""
    try:
        n = len(a)
        if n < 2 or n != len(b):
            return 0.0
        fa, fb = [float(x) for x in a], [float(x) for x in b]
    except (TypeError, ValueError):
        return 0.0
    ma, mb = sum(fa) / n, sum(fb) / n
    da, db = [x - ma for x in fa], [x - mb for x in fb]
    na, nb = math.sqrt(sum(x * x for x in da)), math.sqrt(sum(x * x for x in db))
    if na == 0 or nb == 0 or not (math.isfinite(na) and math.isfinite(nb)):
        return 0.0
    return sum(x * y for x, y in zip(da, db)) / (na * nb)


def valid_embedding(value):
    """A camera or officer sends 128 finite numbers. Anything else is refused."""
    if not isinstance(value, (list, tuple)) or len(value) != EMBEDDING_SIZE:
        return False
    return all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and -1e6 < x < 1e6 for x in value)


def band(score):
    return 'strong' if score >= STRONG else 'possible' if score >= POSSIBLE else 'weak'


def rank_candidates(probe, registry, min_score=MIN_SCORE, limit=MAX_CANDIDATES):
    """registry: dicts with id and embedding. Returns the best matches, highest score first, each with a wording band."""
    scored = [{'id': r['id'], 'score': round(similarity(probe, r['embedding']), 4)} for r in registry]
    scored = [s for s in scored if s['score'] >= min_score]
    scored.sort(key=lambda s: (-s['score'], s['id']))
    return [dict(s, band=band(s['score'])) for s in scored[:limit]]


def build_track(subject_embedding, sightings, since, until, min_score=TRACK_MATCH_SCORE, limit=MAX_TRACK_POINTS):
    """
    sightings: dicts with id, camera, name, lat, lon, at (datetime), embedding.
    Keeps those in the window whose face is close enough to the confirmed person's registry face, in time order, and marks any
    step that no person could have made between two cameras. Returns (points, summary).
    """
    hits = []
    for s in sightings:
        if not (since <= s['at'] <= until):
            continue
        score = similarity(subject_embedding, s['embedding'])
        if score >= min_score:
            hits.append({'id': s['id'], 'camera': s['camera'], 'name': s['name'], 'lat': s['lat'], 'lon': s['lon'], 'at': s['at'],
                         'score': round(score, 4)})
    hits.sort(key=lambda h: (h['at'], h['camera']))
    points, prev = [], None
    for h in hits[:limit]:
        km = kmh = None
        implausible = False
        if prev is not None and prev['camera'] != h['camera']:
            dt = (h['at'] - prev['at']).total_seconds()
            km = links.haversine_km(prev['lat'], prev['lon'], h['lat'], h['lon'])
            kmh = km / (dt / 3600.0) if dt > 0 else None
            implausible = dt <= 0 or (kmh is not None and kmh > FLEE_SPEED_CAP_KMH)
        points.append(dict(h, km_from_previous=None if km is None else round(km, 2), kmh=None if kmh is None else round(kmh, 1),
                           implausible=implausible))
        prev = h
    summary = {'points': len(points), 'cameras': len({p['camera'] for p in points}), 'implausible': sum(1 for p in points if p['implausible']),
               'first': points[0]['at'] if points else None, 'last': points[-1]['at'] if points else None}
    return points, summary


def check_case_text(case_ref, reason):
    """Returns an error message, or '' when the case reference and reason are acceptable."""
    if len((case_ref or '').strip()) < MIN_CASE_REF:
        return 'Give the case reference (at least %d characters).' % MIN_CASE_REF
    if len((reason or '').strip()) < MIN_REASON:
        return 'Say why this search is needed (at least %d characters). It is recorded in the audit trail.' % MIN_REASON
    return ''


def check_confirmation(note, saw_footage, saw_registry):
    """The person confirming a candidate must say they looked at both faces, and write what they based it on."""
    if not (saw_footage and saw_registry):
        return 'Confirm that you compared the camera image with the registry photo yourself.'
    if len((note or '').strip()) < MIN_NOTE:
        return 'Write what you based this on (at least %d characters).' % MIN_NOTE
    return ''


def demo_noisy(embedding, seed, amount=0.05):
    """Demo only: the same synthetic face as seen by a camera (the registry face plus a little noise)."""
    rng = random.Random(seed)
    return [float(x) + rng.uniform(-amount, amount) for x in embedding]

LOOKBACK_MINUTES = 60            # a track may include sightings from this long before the case was opened (the escape began earlier)
