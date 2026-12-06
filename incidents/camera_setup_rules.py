"""Validation for registering a camera from the browser (administrators only). No Django here."""

import re

from core.geo import GHANA_LAT_RANGE, GHANA_LON_RANGE
from core.regions import REGION_NAMES

from . import camera_rules

CODE_RE = re.compile(r'^[A-Z0-9][A-Z0-9_-]{2,23}$')


def _float(value):
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if x == x and abs(x) != float('inf') else None


def validate_new(data, existing_codes=()):
    """Returns (clean, errors). errors maps a field name to a message the administrator can act on."""
    errors, clean = {}, {}
    if not isinstance(data, dict):
        return None, {'detail': 'Send the camera details as JSON.'}
    code = str(data.get('code', '')).strip().upper()
    if not CODE_RE.match(code):
        errors['code'] = 'Use 3 to 24 letters, digits, - or _ (for example CAM-ACC-0012).'
    elif code in existing_codes:
        errors['code'] = 'A camera with this code already exists.'
    clean['code'] = code
    name = str(data.get('name', '')).strip()
    if not 3 <= len(name) <= 80:
        errors['name'] = 'Give the camera a name of 3 to 80 characters (for example "Kwame Nkrumah Circle, north").'
    clean['name'] = name
    region = str(data.get('region', '')).strip().upper()
    if region not in REGION_NAMES:
        errors['region'] = 'Choose a region.'
    clean['region'] = region
    lat, lon = _float(data.get('lat')), _float(data.get('lon'))
    if lat is None or lon is None:
        errors['lat'] = 'Enter the camera\'s latitude and longitude, or press "Use my location".'
    elif not (GHANA_LAT_RANGE[0] <= lat <= GHANA_LAT_RANGE[1] and GHANA_LON_RANGE[0] <= lon <= GHANA_LON_RANGE[1]):
        errors['lat'] = 'Those coordinates are outside Ghana.'
    clean['lat'], clean['lon'] = lat, lon
    raw_url = str(data.get('view_url', '')).strip()
    url = camera_rules.clean_view_url(raw_url) if raw_url else ''
    if raw_url and not url:
        errors['view_url'] = 'Use an http(s) address with no username or password inside it. Browsers cannot play RTSP.'
    clean['view_url'] = url
    mode = str(data.get('view_mode') or camera_rules.VIEW_MODES[0])
    if mode not in camera_rules.VIEW_MODES:
        errors['view_mode'] = 'Choose a viewing mode.'
    clean['view_mode'] = mode
    clean['is_demo'] = bool(data.get('is_demo'))
    return (None if errors else clean), errors
