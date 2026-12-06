import math

from django.conf import settings
from django.core.cache import cache
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response

from . import directions
from .audit import log_access
from .geo import GHANA_LAT_RANGE, GHANA_LON_RANGE
from .permissions import CanReadIncidents
from .throttles import LookupThrottle

CACHE_SECONDS = 120


def _point(request, prefix):
    try:
        lat = float(request.query_params[f'{prefix}_lat'])
        lon = float(request.query_params[f'{prefix}_lon'])
    except (KeyError, TypeError, ValueError):
        raise ValueError(f'Give {prefix}_lat and {prefix}_lon as numbers.')
    if not (math.isfinite(lat) and math.isfinite(lon)
            and GHANA_LAT_RANGE[0] <= lat <= GHANA_LAT_RANGE[1] and GHANA_LON_RANGE[0] <= lon <= GHANA_LON_RANGE[1]):
        raise ValueError(f'The {prefix} point is outside Ghana.')
    return lat, lon


@api_view(['GET'])
@permission_classes([CanReadIncidents])
@throttle_classes([LookupThrottle])
def route(request):
    """
    Directions between two points in Ghana (GET ?from_lat=&from_lon=&to_lat=&to_lon=).

    Goes through the server so responders' browsers never talk to the routing service and the
    service can be swapped for a self-hosted one (ROUTING_URL). Coordinates only are sent on.
    """
    try:
        flat, flon = _point(request, 'from')
        tlat, tlon = _point(request, 'to')
    except ValueError as exc:
        return Response({'error': str(exc)}, status=400)

    key = 'route:%.4f,%.4f:%.4f,%.4f' % (flat, flon, tlat, tlon)
    result = cache.get(key)
    if result is None:
        result = directions.directions(getattr(settings, 'ROUTING_URL', ''), flat, flon, tlat, tlon,
                                       timeout=getattr(settings, 'ROUTING_TIMEOUT', 6))
        if result['source'] == 'road-routing':          # never cache a fallback: the server may be back in a moment
            cache.set(key, result, CACHE_SECONDS)
    log_access(request, 'Directions', 'route', source=result['source'],
               distance_km=round(result['distance_m'] / 1000.0, 1))
    return Response(result)
