"""
Ghana boundary handling (pure Python, no Django).

The dashboard map can dim everything outside Ghana. That needs an accurate
boundary, which is not bundled (see `python manage.py fetch_ghana_boundary`).
This module checks a downloaded GeoJSON before it is used.
"""

import json

GHANA_BBOX = (4.5, -3.5, 11.5, 1.5)       # min lat, min lon, max lat, max lon


def outer_rings(geojson):
    """
    Outer rings of a Polygon / MultiPolygon in a Geometry, Feature or
    FeatureCollection, as lists of [lat, lon]. Holes are ignored. Raises ValueError.
    """
    if isinstance(geojson, str):
        geojson = json.loads(geojson)
    kind = geojson.get('type') if isinstance(geojson, dict) else None
    if kind == 'FeatureCollection':
        rings = []
        for feature in geojson.get('features', []):
            rings.extend(outer_rings(feature))
        return rings
    if kind == 'Feature':
        return outer_rings(geojson.get('geometry') or {})
    if kind == 'Polygon':
        polygons = [geojson['coordinates']]
    elif kind == 'MultiPolygon':
        polygons = geojson['coordinates']
    else:
        raise ValueError('GeoJSON must contain a Polygon or MultiPolygon.')
    rings = []
    for polygon in polygons:
        if polygon:
            rings.append([[point[1], point[0]] for point in polygon[0]])
    return rings


def validate(geojson, min_points=12):
    """Return the outer rings if they plausibly describe Ghana, else raise ValueError."""
    rings = outer_rings(geojson)
    points = [p for ring in rings for p in ring]
    if len(points) < min_points:
        raise ValueError('Boundary has too few points to be usable.')
    min_lat, min_lon, max_lat, max_lon = GHANA_BBOX
    if not all(min_lat <= lat <= max_lat and min_lon <= lon <= max_lon for lat, lon in points):
        raise ValueError('Boundary extends outside Ghana; this is not the Ghana boundary file.')
    lats = [p[0] for p in points]
    lons = [p[1] for p in points]
    if max(lats) - min(lats) < 4 or max(lons) - min(lons) < 2.5:
        raise ValueError('Boundary is too small to be Ghana.')
    return rings


def count_points(rings):
    return sum(len(r) for r in rings)


# A boundary with fewer points than this is a rough sketch (world-countries files
# draw Ghana with ~25). It is NOT used to dim the outside of the country, because
# its edges would cut through real Ghana territory.
MIN_DETAILED_POINTS = 150


def is_lfs_pointer(text):
    """Git LFS stub text instead of the real file (what a plain git clone downloads)."""
    return text.lstrip().startswith('version https://git-lfs')


def validate_regions(geojson, min_regions=10):
    """Check a region-boundaries FeatureCollection. Returns the number of regions."""
    if isinstance(geojson, str):
        geojson = json.loads(geojson)
    if not isinstance(geojson, dict) or geojson.get('type') != 'FeatureCollection':
        raise ValueError('Region file must be a FeatureCollection.')
    features = geojson.get('features', [])
    if len(features) < min_regions:
        raise ValueError(f'Region file has {len(features)} regions; expected at least {min_regions}.')
    min_lat, min_lon, max_lat, max_lon = GHANA_BBOX
    for feature in features:
        for ring in outer_rings(feature):
            if not all(min_lat <= lat <= max_lat and min_lon <= lon <= max_lon for lat, lon in ring):
                raise ValueError('A region extends outside Ghana; wrong file.')
    return len(features)
