"""
Rules for camera-assisted reporting. Pure Python (no Django).

Design principles
  * A camera NEVER creates an incident by itself. Its software ("edge detector")
    sends a *detection*; a trained operator looks at it and confirms or
    dismisses it. Only a confirmation creates an incident.
  * Detections are about events (smoke, a collision, a crowd, someone entering a
    restricted area), not about identifying people. Nothing in THIS module does face
    recognition. Camera detections (CameraEvent) stay face-free. Faces go through a separate, restricted lane
    (FaceSighting / FaceCase, see incidents/face_case_views.py and core/face_tracking.py).
  * "Tracking" means an anonymous track id supplied by the detector (e.g. "the same
    vehicle") linking later sightings to an incident an operator already confirmed.
"""

import hashlib
import hmac
import re
import secrets
from urllib.parse import urlparse

KEY_PREFIX = 'gsp_cam_'

# kind -> (label, incident type, default severity)
KINDS = {
    'FIRE_SMOKE': ('Fire or smoke', 'FIRE', 'HIGH'),
    'COLLISION': ('Vehicle collision', 'ACCIDENT', 'HIGH'),
    'PERSON_DOWN': ('Person collapsed or down', 'MEDICAL', 'HIGH'),
    'CROWD': ('Unusual crowd gathering', 'SUSPICIOUS', 'MEDIUM'),
    'INTRUSION': ('Entry into a restricted area', 'SUSPICIOUS', 'MEDIUM'),
    'LOITERING': ('Prolonged loitering', 'SUSPICIOUS', 'LOW'),
    'VIOLENCE_SUSPECTED': ('Suspected violence or fight', 'CRIME', 'HIGH'),
    'WEAPON_SUSPECTED': ('Suspected weapon', 'CRIME', 'HIGH'),
    'OTHER': ('Other (see note)', 'SUSPICIOUS', 'LOW'),
}
# Kinds the detector can only guess at: shown to operators with an extra caution.
UNCERTAIN_KINDS = frozenset({'VIOLENCE_SUSPECTED', 'WEAPON_SUSPECTED', 'LOITERING', 'CROWD', 'OTHER'})

MIN_CONFIDENCE = 0.50          # below this a detection is discarded, not queued
DEDUPE_SECONDS = 120           # same camera + same kind within this window is one event
TRACK_LINK_HOURS = 6           # a track can attach to a confirmed incident for this long
MAX_FUTURE_SECONDS = 120       # detections stamped in the future are refused (clock errors)
MAX_AGE_SECONDS = 15 * 60      # ...and so are ones older than this (stale, replayed)
INGEST_PER_MINUTE = 60         # per camera

PENDING, CONFIRMED, DISMISSED, LINKED = 'PENDING', 'CONFIRMED', 'DISMISSED', 'LINKED'
STATUSES = (PENDING, CONFIRMED, DISMISSED, LINKED)

_TRACK_RE = re.compile(r'^[A-Za-z0-9_.:-]{1,40}$')


def new_key():
    return KEY_PREFIX + secrets.token_urlsafe(32)


def hash_key(key):
    return hashlib.sha256(('gsp-camera:' + str(key)).encode()).hexdigest()


def key_matches(key, stored_hash):
    if not key or not stored_hash or not str(key).startswith(KEY_PREFIX):
        return False
    return hmac.compare_digest(hash_key(key), stored_hash)


def label(kind):
    return KINDS.get(kind, KINDS['OTHER'])[0]


def incident_type(kind):
    return KINDS.get(kind, KINDS['OTHER'])[1]


def default_severity(kind):
    return KINDS.get(kind, KINDS['OTHER'])[2]


def caution(kind):
    if kind in UNCERTAIN_KINDS:
        return 'Automatic detection of this kind is unreliable. Check the footage before confirming.'
    return ''


def clean_track_id(value):
    value = str(value or '').strip()
    return value if _TRACK_RE.match(value) else ''


def clean_snapshot_ref(value):
    """Only an http(s) link to where the operator can view the clip or still. Never stored inline."""
    value = str(value or '').strip()[:300]
    try:
        u = urlparse(value)
    except ValueError:
        return ''
    return value if u.scheme in ('http', 'https') and u.netloc else ''


VIEW_MODES = ('mjpeg', 'snapshot')


def clean_view_url(value):
    """
    The address an operator's browser opens to watch a camera. Only http(s), and never with a username or
    password inside the address (it would be sent to every viewer's browser). Returns '' if not acceptable.
    """
    value = str(value or '').strip()[:300]
    try:
        u = urlparse(value)
    except ValueError:
        return ''
    if u.scheme not in ('http', 'https') or not u.netloc or u.username or u.password:
        return ''
    return value


def validate_detection(data, now_ts, detected_ts):
    """
    Check one detection payload. Returns (cleaned, error). `detected_ts` is the
    parsed detection time as epoch seconds (or None if it was missing/invalid).
    """
    if not isinstance(data, dict):
        return None, 'Body must be a JSON object.'
    kind = str(data.get('kind', '')).upper()
    if kind not in KINDS:
        return None, 'Unknown kind. Allowed: ' + ', '.join(sorted(KINDS)) + '.'
    try:
        confidence = float(data.get('confidence'))
    except (TypeError, ValueError):
        return None, 'confidence must be a number between 0 and 1.'
    if not (0.0 <= confidence <= 1.0):
        return None, 'confidence must be between 0 and 1.'
    if detected_ts is None:
        return None, 'detected_at must be an ISO 8601 timestamp.'
    if detected_ts - now_ts > MAX_FUTURE_SECONDS:
        return None, 'detected_at is in the future; check the camera clock.'
    if now_ts - detected_ts > MAX_AGE_SECONDS:
        return None, 'detected_at is too old (more than 15 minutes).'
    return {
        'kind': kind, 'confidence': round(confidence, 3),
        'track_id': clean_track_id(data.get('track_id')),
        'snapshot_ref': clean_snapshot_ref(data.get('snapshot_ref')),
        'below_threshold': confidence < MIN_CONFIDENCE,
    }, None


def description(kind, camera_name, confidence, reviewer):
    return ('Camera-assisted report. %s detected by %s (detector confidence %d%%). '
            'Reviewed and confirmed by %s before this incident was created.'
            % (label(kind), camera_name, round(confidence * 100), reviewer))
