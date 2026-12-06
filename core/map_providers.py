"""
Free basemap providers for the dashboard map. Pure Python (no Django).

Provider terms change. CARTO's public basemaps, for example, now require an API
key. Verify the basemaps in a browser before relying on them, and prefer
self-hosted tiles for production.

None of these needs an account, key or payment. Each has fair-use terms, so for a
production deployment either self-host tiles (OpenStreetMap data extract for
Ghana + any open tile server) or confirm the terms suit your usage. The map keeps
working with no provider at all: choosing "No map" (or all providers failing)
shows the incident markers over a schematic outline of Ghana.
"""

from . import places
from .boundary import MIN_DETAILED_POINTS

BASEMAPS = [
    {
        'id': 'esri-dark', 'label': 'Dark gray (Esri)',
        'url': 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}',
        'subdomains': '', 'max_zoom': 16,
        'attribution': 'Tiles &copy; Esri &mdash; Esri, DeLorme, HERE',
    },
    {
        'id': 'esri-street', 'label': 'Streets (Esri)',
        'url': 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}',
        'subdomains': '', 'max_zoom': 19,
        'attribution': 'Tiles &copy; Esri &mdash; Source: Esri, HERE, Garmin, OpenStreetMap contributors',
    },
    {
        'id': 'esri-satellite', 'label': 'Satellite (Esri)',
        'url': 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
        'subdomains': '', 'max_zoom': 18,
        'attribution': 'Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community',
    },
    {
        'id': 'opentopo', 'label': 'Terrain (OpenTopoMap)',
        'url': 'https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png',
        'subdomains': 'abc', 'max_zoom': 17,
        'attribution': 'Map data &copy; OpenStreetMap contributors, SRTM | Style &copy; OpenTopoMap (CC-BY-SA)',
    },
]

# Optional extra labels (city names) that can be switched on over the dark basemap.
LABEL_OVERLAY = {
    'label': 'Place names (Esri)',
    'url': 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}',
    'max_zoom': 16,
    'attribution': 'Labels &copy; Esri',
}

NO_MAP_ID = 'none'

# Schematic outline of Ghana: [lat, lon], clockwise from the south-east coast.
# Deliberately coarse (about 40 points). It is a visual aid for the offline mode,
# NOT survey data: do not use it to decide which side of a border something is on.
GHANA_OUTLINE = [
    [6.10, 1.19], [5.92, 0.98], [5.75, 0.60], [5.62, 0.02], [5.55, -0.22], [5.35, -0.62],
    [5.10, -1.25], [4.89, -1.76], [4.74, -2.09], [4.87, -2.24], [5.05, -2.88], [5.10, -2.95],
    [5.50, -3.06], [6.10, -3.25], [6.60, -3.25], [7.00, -3.00], [7.60, -3.00], [8.00, -2.80],
    [8.50, -2.60], [9.00, -2.70], [9.50, -2.70], [10.20, -2.85], [11.00, -2.90], [11.15, -2.00],
    [11.15, -1.00], [11.10, -0.15], [11.00, 0.00], [10.60, 0.00], [10.00, 0.30], [9.50, 0.35],
    [9.00, 0.50], [8.50, 0.60], [8.00, 0.60], [7.50, 0.60], [7.00, 0.55], [6.50, 0.75],
    [6.10, 1.19],
]


# Hosts that used to serve free tiles but now answer "API KEY REQUIRED" with a
# watermarked image (which loads "successfully", so no fallback would trigger).
_KEYED_HOSTS = ('basemaps.cartocdn.com',)


def _valid_tile_url(url):
    return (url.startswith(('https://', 'http://'))
            and all(token in url for token in ('{z}', '{x}', '{y}'))
            and not any(host in url for host in _KEYED_HOSTS))


def build_config(custom_url='', custom_subdomains='abc', custom_attribution='',
                 default_id='esri-street', boundary_url='', regions_url=''):
    """
    What the dashboard needs: the provider list, which one is shown first and the
    offline outline. An operator-supplied tile URL (for example a self-hosted
    server) is added as "Custom" and becomes the default; a bad URL is ignored.
    """
    providers = [dict(p) for p in BASEMAPS]
    custom_url = (custom_url or '').strip()
    if custom_url and _valid_tile_url(custom_url) and all(p['url'] != custom_url for p in providers):
        providers.insert(0, {
            'id': 'custom', 'label': 'Custom', 'url': custom_url,
            'subdomains': custom_subdomains or 'abc', 'max_zoom': 19,
            'attribution': custom_attribution or '',
        })
        default_id = 'custom'
    ids = [p['id'] for p in providers]
    if default_id not in ids and default_id != NO_MAP_ID:
        default_id = NO_MAP_ID          # unknown choice: Ghana regions only, which needs no tiles
    return {'providers': providers, 'default': default_id, 'outline': GHANA_OUTLINE,
            'boundary_url': boundary_url, 'regions_url': regions_url, 'label_overlay': LABEL_OVERLAY,
            'min_boundary_points': MIN_DETAILED_POINTS,
            'places': places.as_config(), 'tier2_zoom': places.TIER2_MIN_ZOOM}
