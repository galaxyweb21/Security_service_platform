"""Small geometry helpers for Ghana's boundary files. Pure Python (no Django)."""

import random
import re

from .regions import REGION_CENTROIDS, REGION_NAMES

GHANA_LAT_RANGE = (4.5, 11.5)
GHANA_LON_RANGE = (-3.5, 1.5)


def _normalise(name):
    return re.sub(r'[^a-z]', '', re.sub(r'\bregion\b', '', str(name or '').lower()))


_CODE_BY_NAME = {_normalise(name): code for code, name in REGION_NAMES.items()}


def region_code_for_name(name):
    """'Ashanti Region' -> 'AS' (None if the name is not one of the 16 regions)."""
    return _CODE_BY_NAME.get(_normalise(name))


def point_in_ring(lat, lon, ring):
    """Ray casting. `ring` is a list of (lat, lon) pairs."""
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        yi, xi = ring[i]
        yj, xj = ring[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def outer_rings(geometry):
    """Outer rings of a GeoJSON Polygon/MultiPolygon/Feature, as lists of (lat, lon)."""
    if not geometry:
        return []
    kind = geometry.get('type')
    if kind == 'Feature':
        return outer_rings(geometry.get('geometry'))
    if kind == 'FeatureCollection':
        rings = []
        for feature in geometry.get('features', []):
            rings.extend(outer_rings(feature))
        return rings
    if kind == 'Polygon':
        polygons = [geometry.get('coordinates') or []]
    elif kind == 'MultiPolygon':
        polygons = geometry.get('coordinates') or []
    else:
        return []
    return [[(p[1], p[0]) for p in poly[0]] for poly in polygons if poly and poly[0]]


def in_any(lat, lon, rings):
    return any(point_in_ring(lat, lon, ring) for ring in rings)


def region_rings(regions_geojson):
    """{'AS': [ring, ...], ...} from the geoBoundaries ADM1 file (matched by name)."""
    out = {}
    for feature in (regions_geojson or {}).get('features', []):
        props = feature.get('properties') or {}
        code = region_code_for_name(props.get('shapeName') or props.get('name'))
        if code:
            out.setdefault(code, []).extend(outer_rings(feature))
    return out


def random_point_in(rings, rng=None, tries=200):
    """A random (lat, lon) inside the rings, or None if none was found."""
    rng = rng or random
    if not rings:
        return None
    points = [p for ring in rings for p in ring]
    lat_lo, lat_hi = min(p[0] for p in points), max(p[0] for p in points)
    lon_lo, lon_hi = min(p[1] for p in points), max(p[1] for p in points)
    for _ in range(tries):
        lat, lon = rng.uniform(lat_lo, lat_hi), rng.uniform(lon_lo, lon_hi)
        if in_any(lat, lon, rings):
            return round(lat, 5), round(lon, 5)
    return None


def near_region_centre(code, rng=None, spread=0.1):
    """Fallback without boundary data: a point close to the region's centre."""
    rng = rng or random
    lat, lon = REGION_CENTROIDS[code]
    return round(lat + rng.uniform(-spread, spread), 5), round(lon + rng.uniform(-spread, spread), 5)
