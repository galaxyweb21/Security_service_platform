"""
Dispatch recommendations: which units should respond to an incident, nearest first.
Pure Python (no Django) so it is unit-tested on its own.

READ THIS BEFORE TRUSTING A NUMBER
----------------------------------
* The unit registry below is SYNTHETIC. Locations are placeholders at regional
  and district capitals, offset slightly per agency. They are not real stations.
  Replace `build_synthetic_units()` with the real station registry (or a live
  feed) before any operational use.
* Distance is straight-line (haversine) multiplied by a road factor, and ETA
  uses a flat average speed per agency. There is no road network, traffic or
  terrain, so ETAs are rough ordering aids, not promises.
* Availability is unknown: every unit is assumed free. Nothing here knows
  whether a unit is already on a call.
* It RECOMMENDS. A dispatcher decides. Nothing is sent to any unit.

Rules for who responds live in AGENCY_RULES, so they are easy to review with the
agencies themselves.
"""

import math

from core.regions import REGION_CENTROIDS, REGION_NAMES

DISPATCH_VERSION = 'nearest-2'
AVAILABLE = 'AVAILABLE'

POLICE, GNFS, AMBULANCE = 'POLICE', 'GNFS', 'AMBULANCE'
AGENCY_LABELS = {POLICE: 'Ghana Police Service', GNFS: 'Ghana National Fire Service',
                 AMBULANCE: 'National Ambulance Service'}

LOW, MEDIUM, HIGH, CRITICAL = 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'
_ORDER = (LOW, MEDIUM, HIGH, CRITICAL)

ROAD_FACTOR = 1.4                       # road distance ~ 1.4 x straight line
SPEED_KMH = {POLICE: 50, GNFS: 40, AMBULANCE: 50}
OUT_OF_RANGE_KM = 150                   # beyond this, escalate instead of recommending

# incident type -> [(agency, role, lowest severity at which it is included)]
AGENCY_RULES = {
    'FIRE':       [(GNFS, 'primary', LOW), (AMBULANCE, 'support', HIGH), (POLICE, 'support', HIGH)],
    'ACCIDENT':   [(POLICE, 'primary', LOW), (AMBULANCE, 'support', MEDIUM), (GNFS, 'support', HIGH)],
    'MEDICAL':    [(AMBULANCE, 'primary', LOW)],
    'CRIME':      [(POLICE, 'primary', LOW), (AMBULANCE, 'support', HIGH)],
    'SUSPICIOUS': [(POLICE, 'primary', LOW)],
}

# How many units of the PRIMARY agency to send, by severity (support agencies send one).
PRIMARY_UNITS = {LOW: 1, MEDIUM: 1, HIGH: 2, CRITICAL: 3}

# Bounding box of Ghana, for input validation.
LAT_RANGE = (4.5, 11.5)
LON_RANGE = (-3.5, 1.5)

# (name, region, lat, lon): placeholder bases at regional and district capitals.
_BASES = [
    ('Accra', 'GA', 5.6037, -0.1870), ('Tema', 'GA', 5.6698, 0.0166),
    ('Kumasi', 'AS', 6.6885, -1.6244), ('Obuasi', 'AS', 6.2000, -1.6667),
    ('Takoradi', 'WR', 4.8962, -1.7554), ('Tarkwa', 'WR', 5.3000, -1.9833),
    ('Koforidua', 'ER', 6.0941, -0.2593), ('Nsawam', 'ER', 5.8000, -0.3500),
    ('Tamale', 'NR', 9.4075, -0.8534), ('Yendi', 'NR', 9.4333, -0.0167),
    ('Ho', 'VR', 6.6008, 0.4713), ('Hohoe', 'VR', 7.1500, 0.4700), ('Keta', 'VR', 5.9167, 0.9833),
    ('Cape Coast', 'CR', 5.1053, -1.2466), ('Kasoa', 'CR', 5.5349, -0.4167),
    ('Bolgatanga', 'UE', 10.7856, -0.8514), ('Bawku', 'UE', 11.0600, -0.2400),
    ('Wa', 'UW', 10.0601, -2.5099),
    ('Sunyani', 'BA', 7.3349, -2.3123), ('Goaso', 'AH', 6.8014, -2.5185),
    ('Techiman', 'BO', 7.5876, -1.9330), ('Dambai', 'OT', 8.0667, 0.1833),
    ('Nalerigu', 'NE', 10.5239, -0.3689), ('Damongo', 'SA', 9.0833, -1.8167),
    ('Sefwi Wiawso', 'WE', 6.2056, -2.4858),
]
# Small fixed offsets so an agency's base is not at exactly the same point as another's.
_OFFSETS = {POLICE: (0.0, 0.0), GNFS: (0.012, -0.010), AMBULANCE: (-0.010, 0.008)}


def build_synthetic_units():
    """The placeholder registry. REPLACE with real stations before operational use."""
    units = []
    for name, region, lat, lon in _BASES:
        for agency, (dlat, dlon) in _OFFSETS.items():
            units.append({
                'id': f'{agency[:3]}-{region}-{name.replace(" ", "").upper()[:4]}',
                'agency': agency,
                'name': f'[synthetic] {AGENCY_LABELS[agency]} - {name}',
                'region': region,
                'lat': lat + dlat,
                'lon': lon + dlon,
            })
    return units


SYNTHETIC_UNITS = build_synthetic_units()


# ----------------------------------------------------------------------
# Maths and helpers
# ----------------------------------------------------------------------

def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in kilometres."""
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def validate_point(lat, lon):
    """(lat, lon) as floats if valid and inside Ghana, else raises ValueError."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        raise ValueError('Latitude and longitude must be numbers.')
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise ValueError('Latitude and longitude must be finite numbers.')
    if not (LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LON_RANGE[0] <= lon <= LON_RANGE[1]):
        raise ValueError('Location is outside Ghana.')
    return lat, lon


def resolve_location(lat=None, lon=None, region=None):
    """
    Where to measure from. Exact coordinates when given; otherwise the region's
    centroid, flagged as low precision. Raises ValueError if neither is usable.
    """
    if lat is not None and lon is not None:
        lat, lon = validate_point(lat, lon)
        return {'lat': lat, 'lon': lon, 'basis': 'exact'}
    if region in REGION_CENTROIDS:
        lat, lon = REGION_CENTROIDS[region]
        return {'lat': lat, 'lon': lon, 'basis': 'region_centre',
                'region': REGION_NAMES.get(region, region)}
    raise ValueError('Give coordinates (lat and lon) or a known region code.')


def _severity_index(severity):
    return _ORDER.index(severity) if severity in _ORDER else _ORDER.index(MEDIUM)


# ----------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------

def recommend(incident_type, severity, location, units=None, registry=None):
    """
    Recommend responding units for an incident.

    `units` is the registry to use. Left out, the synthetic placeholder list is
    used and availability is unknown. When a real registry is passed, units carry
    a `status`; only AVAILABLE ones are recommended (a unit with no status is
    treated as available), and the ones skipped are reported in the warnings.

    `location` comes from resolve_location(). Returns a dict with the location
    used, the assumptions behind the numbers, per-agency recommendations
    (nearest first, the first `units_recommended` are the suggested dispatch) and
    any warnings. Unknown incident types return an empty recommendation list and
    a warning rather than a guess.
    """
    synthetic = units is None
    units = SYNTHETIC_UNITS if synthetic else units
    severity = severity if severity in _ORDER else MEDIUM
    rules = AGENCY_RULES.get(incident_type)

    result = {
        'engine': DISPATCH_VERSION,
        'location': location,
        'assumptions': {
            'road_factor': ROAD_FACTOR, 'speed_kmh': dict(SPEED_KMH),
            'availability': ('unknown - every unit is assumed free' if synthetic
                             else 'as last reported by each unit; may be out of date'),
            'registry': ('synthetic placeholder units, not real stations' if synthetic
                         else (registry or 'station registry')),
            'eta': 'straight-line distance x road factor at a flat speed; no traffic or road network',
        },
        'recommendations': [],
        'warnings': [],
        'advisory_only': True,
    }
    if location.get('basis') == 'region_centre':
        result['warnings'].append(
            'No exact location: distances are measured from the region centre and may be far off.')
    if rules is None:
        result['warnings'].append(f'No dispatch rules for incident type {incident_type!r}.')
        return result

    for agency, role, minimum in rules:
        if _severity_index(severity) < _severity_index(minimum):
            continue

        ranked = []
        unavailable = 0
        for unit in units:
            if unit['agency'] != agency:
                continue
            if unit.get('status', AVAILABLE) != AVAILABLE:
                unavailable += 1
                continue
            straight = haversine_km(location['lat'], location['lon'], unit['lat'], unit['lon'])
            road = straight * ROAD_FACTOR
            ranked.append({
                'id': unit['id'], 'name': unit['name'], 'region': unit['region'],
                'status_updated': unit.get('status_updated'),
                'straight_line_km': round(straight, 1),
                'road_km_estimate': round(road, 1),
                'eta_minutes': max(1, round(road / SPEED_KMH[agency] * 60)),
            })
        ranked.sort(key=lambda u: (u['road_km_estimate'], u['id']))
        in_range = [u for u in ranked if u['road_km_estimate'] <= OUT_OF_RANGE_KM]

        wanted = PRIMARY_UNITS[severity] if role == 'primary' else 1
        result['recommendations'].append({
            'agency': agency,
            'agency_name': AGENCY_LABELS[agency],
            'role': role,
            'units_recommended': min(wanted, len(in_range)),
            'units': in_range[:max(wanted, 3)],
        })
        if unavailable:
            result['warnings'].append(
                f'{unavailable} {AGENCY_LABELS[agency]} unit(s) are busy or offline and were left out.')
        if not in_range:
            result['warnings'].append(
                f'No {AGENCY_LABELS[agency]} unit within {OUT_OF_RANGE_KM} km; escalate to regional command.')
    return result
