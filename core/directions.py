"""
Turn-by-turn directions for responders. Pure Python (no Django).

Routes come from any OSRM-compatible routing server (ROUTING_URL). If it is not
configured or cannot be reached, a straight-line fallback (distance, compass
heading, rough road time) is returned so the screen is never empty. Links that
open Google Maps, OpenStreetMap, Apple Maps and Waze are always included.
"""

import json
import math
import urllib.parse
import urllib.request

ROAD_FACTOR = 1.3            # roads are longer than straight lines
FALLBACK_KMH = 40            # rough average speed for the fallback only
MAX_BYTES = 2_000_000
COMPASS = ['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west']


class RoutingError(Exception):
    pass


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0088 * 2 * math.asin(math.sqrt(a))


def bearing_deg(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def compass(bearing):
    return COMPASS[int((bearing % 360) / 45 + 0.5) % 8]


def fmt_distance(metres):
    if metres < 1000:
        return f'{int(round(metres / 10.0) * 10)} m' if metres >= 20 else f'{int(round(metres))} m'
    return f'{metres / 1000:.1f} km'


def fmt_duration(seconds):
    minutes = max(1, int(round(seconds / 60.0)))
    if minutes < 60:
        return f'{minutes} min'
    return f'{minutes // 60} h {minutes % 60:02d} min'


def instruction(step):
    """English text for one OSRM step."""
    m = step.get('maneuver') or {}
    kind, mod = m.get('type'), m.get('modifier')
    name = (step.get('name') or '').strip()
    onto = f' onto {name}' if name else ''
    on = f' on {name}' if name else ''
    if kind == 'depart':
        heading = compass(m['bearing_after']) if m.get('bearing_after') is not None else None
        return f'Head {heading}{on}' if heading else f'Start{on}'
    if kind == 'arrive':
        side = f' ({mod} side)' if mod in ('left', 'right') else ''
        return f'Arrive at the destination{side}'
    if mod == 'uturn':
        return f'Make a U-turn{on}'
    if kind == 'turn':
        return f'Continue straight{on}' if mod == 'straight' else f'Turn {mod}{onto}'
    if kind == 'end of road':
        return f'At the end of the road turn {mod}{onto}' if mod else f'At the end of the road{onto}'
    if kind == 'fork':
        return f'Keep {mod} at the fork{onto}' if mod else f'Take the fork{onto}'
    if kind == 'merge':
        return f'Merge{onto}'
    if kind in ('on ramp', 'off ramp'):
        return f'Take the ramp{onto}'
    if kind in ('roundabout', 'rotary'):
        exit_no = m.get('exit')
        return f'At the roundabout take exit {exit_no}{onto}' if exit_no else f'Enter the roundabout{onto}'
    if kind in ('roundabout turn', 'exit roundabout', 'exit rotary'):
        return f'At the roundabout turn {mod}{onto}' if mod else f'Leave the roundabout{onto}'
    return f'Continue{on}'


def parse_osrm(data):
    """OSRM /route response -> our own shape. Raises RoutingError if there is no route."""
    if not isinstance(data, dict) or data.get('code') != 'Ok' or not data.get('routes'):
        raise RoutingError((data or {}).get('message') or 'No route found.')
    route = data['routes'][0]
    geometry = [[c[1], c[0]] for c in (route.get('geometry') or {}).get('coordinates', [])]      # lat, lon
    steps = []
    for leg in route.get('legs', []):
        for step in leg.get('steps', []):
            loc = (step.get('maneuver') or {}).get('location') or [None, None]
            steps.append({
                'text': instruction(step),
                'distance_m': round(step.get('distance', 0)),
                'duration_s': round(step.get('duration', 0)),
                'lat': loc[1], 'lon': loc[0],
                'road': (step.get('name') or '').strip(),
            })
    return {'distance_m': round(route.get('distance', 0)), 'duration_s': round(route.get('duration', 0)),
            'geometry': geometry, 'steps': steps}


def straight_line(flat, flon, tlat, tlon):
    km = haversine_km(flat, flon, tlat, tlon)
    heading = compass(bearing_deg(flat, flon, tlat, tlon))
    road_km = km * ROAD_FACTOR
    return {
        'distance_m': round(road_km * 1000),
        'duration_s': round(road_km / FALLBACK_KMH * 3600),
        'geometry': [[flat, flon], [tlat, tlon]],
        'steps': [
            {'text': f'Head {heading}: the destination is {km:.1f} km away in a straight line '
                     f'(about {road_km:.1f} km by road)', 'distance_m': round(road_km * 1000),
             'duration_s': round(road_km / FALLBACK_KMH * 3600), 'lat': flat, 'lon': flon, 'road': ''},
            {'text': 'Arrive at the destination', 'distance_m': 0, 'duration_s': 0, 'lat': tlat, 'lon': tlon, 'road': ''},
        ],
    }


def external_links(tlat, tlon, flat=None, flon=None):
    dest = f'{tlat:.6f},{tlon:.6f}'
    links = {
        'waze': 'https://waze.com/ul?' + urllib.parse.urlencode({'ll': dest, 'navigate': 'yes'}),
    }
    if flat is not None and flon is not None:
        origin = f'{flat:.6f},{flon:.6f}'
        links['google'] = 'https://www.google.com/maps/dir/?' + urllib.parse.urlencode(
            {'api': 1, 'origin': origin, 'destination': dest, 'travelmode': 'driving'})
        links['openstreetmap'] = ('https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route='
                                  + urllib.parse.quote(f'{origin};{dest}', safe=',;'))
        links['apple'] = 'https://maps.apple.com/?' + urllib.parse.urlencode({'saddr': origin, 'daddr': dest, 'dirflg': 'd'})
    else:        # no start point: the map app uses the phone's own position
        links['google'] = 'https://www.google.com/maps/dir/?' + urllib.parse.urlencode(
            {'api': 1, 'destination': dest, 'travelmode': 'driving'})
        links['apple'] = 'https://maps.apple.com/?' + urllib.parse.urlencode({'daddr': dest, 'dirflg': 'd'})
    return links


def route_url(base, flat, flon, tlat, tlon):
    """OSRM request URL. Only plain http(s) servers are accepted."""
    parsed = urllib.parse.urlparse(base or '')
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        raise RoutingError('Routing server is not configured.')
    path = f'/route/v1/driving/{flon:.6f},{flat:.6f};{tlon:.6f},{tlat:.6f}'
    query = urllib.parse.urlencode({'overview': 'full', 'geometries': 'geojson', 'steps': 'true'})
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path.rstrip('/')}{path}?{query}"


def fetch_route(base, flat, flon, tlat, tlon, timeout=6, opener=None):
    """Ask the routing server. `opener` is injectable for tests."""
    url = route_url(base, flat, flon, tlat, tlon)
    request = urllib.request.Request(url, headers={'User-Agent': 'GhanaSecurityPlatform/1.0', 'Accept': 'application/json'})
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(request, timeout=timeout) as response:
            body = response.read(MAX_BYTES + 1)
    except Exception as exc:                       # network errors, HTTP errors, timeouts
        raise RoutingError(f'Routing server unavailable ({exc.__class__.__name__}).')
    if len(body) > MAX_BYTES:
        raise RoutingError('Routing response too large.')
    try:
        return parse_osrm(json.loads(body.decode('utf-8')))
    except ValueError:
        raise RoutingError('Routing server returned something unreadable.')


def directions(base, flat, flon, tlat, tlon, timeout=6, opener=None):
    """Best available directions: real route if possible, else the straight-line fallback."""
    note = ''
    try:
        route = fetch_route(base, flat, flon, tlat, tlon, timeout, opener)
        source = 'road-routing'
        note = 'Road route. Times are typical driving times and do not include live traffic.'
    except RoutingError as exc:
        route = straight_line(flat, flon, tlat, tlon)
        source = 'straight-line'
        note = f'{exc} Showing a straight-line estimate only; use a map app link below for road directions.'
    route.update({
        'source': source, 'note': note,
        'summary': f"{fmt_distance(route['distance_m'])}, about {fmt_duration(route['duration_s'])}",
        'links': external_links(tlat, tlon, flat, flon),
    })
    for step in route['steps']:
        step['distance_text'] = fmt_distance(step['distance_m']) if step['distance_m'] else ''
    return route
