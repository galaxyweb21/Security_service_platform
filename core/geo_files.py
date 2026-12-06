"""Loads the installed Ghana region shapes (if any); finds and places points by region."""

import json
import random
from pathlib import Path

from . import geo
from .places import PLACES

REGIONS_FILE = Path(__file__).resolve().parent / 'static' / 'core' / 'ghana_regions.geojson'

_cache = {'stamp': None, 'rings': {}}


def load_region_rings(path=REGIONS_FILE):
    """{'AS': [rings]} from the region file, or {} when it has not been installed."""
    try:
        return geo.region_rings(json.loads(Path(path).read_text(encoding='utf-8')))
    except (OSError, ValueError):
        return {}


def region_rings_cached(path=REGIONS_FILE):
    """Same as load_region_rings, read once and re-read only if the file changes."""
    try:
        stamp = Path(path).stat().st_mtime
    except OSError:
        return {}
    if _cache['stamp'] != stamp:
        _cache['rings'] = load_region_rings(path)
        _cache['stamp'] = stamp
    return _cache['rings']


def region_at(lat, lon, rings=None):
    """Region code whose real shape contains the point; None if outside every region or shapes are not installed."""
    rings = region_rings_cached() if rings is None else rings
    for code, shapes in rings.items():
        if geo.in_any(lat, lon, shapes):
            return code
    return None


def places_in(code, rings):
    """Built-in towns that lie inside the region's real shape."""
    shapes = rings.get(code) or []
    return [p for p in PLACES if geo.in_any(p[1], p[2], shapes)]


def place_in_region(code, rings, rng=None):
    """(lat, lon, description): a point near a real town inside the region, so the text matches the map."""
    rng = rng or random
    shapes = rings.get(code) or []
    towns = places_in(code, rings)
    for _ in range(20):
        if not towns:
            break
        name, lat, lon, _tier = rng.choice(towns)
        plat, plon = lat + rng.uniform(-0.02, 0.02), lon + rng.uniform(-0.02, 0.02)
        if geo.in_any(plat, plon, shapes):
            return round(plat, 5), round(plon, 5), f'Near {name}'
    point = geo.random_point_in(shapes, rng) if shapes else None
    if point:
        return point[0], point[1], 'Within the region'
    lat, lon = geo.near_region_centre(code, rng)
    return lat, lon, 'Near the region centre'
