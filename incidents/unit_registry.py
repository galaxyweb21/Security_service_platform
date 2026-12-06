"""Bridge between the ResponseUnit table and the pure dispatch engine."""

from django.utils import timezone

from . import tracking_rules as tr
from .models import ResponseUnit, UnitLocation


def position_of(unit, now=None):
    """
    Where the unit is right now for dispatch, routing and the map: a fresh shared
    position if there is one, otherwise the station. Returns a dict.
    """
    now = now or timezone.now()
    cached = unit._state.fields_cache
    if 'live_location' in cached:            # loaded together with the unit (select_related): no extra query
        loc = cached['live_location']
    else:                                    # always ask the database rather than trust a stale in-memory answer
        loc = UnitLocation.objects.filter(unit_id=unit.pk).first()
    live = (loc.latitude, loc.longitude, loc.reported_at.timestamp()) if loc else None
    lat, lon, source, age = tr.effective_position((unit.latitude, unit.longitude), live, now.timestamp())
    return {'lat': lat, 'lon': lon, 'source': source, 'age': age,
            'freshness': tr.freshness(age) if source == 'live' else 'none',
            'accuracy': loc.accuracy_m if (loc and source == 'live') else None,
            'trail': [[p[0], p[1]] for p in (loc.trail if (loc and source == 'live') else [])]}


def unit_to_dict(unit):
    pos = position_of(unit)
    return {
        'id': unit.code,
        'agency': unit.agency,
        'name': unit.name,
        'region': unit.region,
        'lat': pos['lat'],
        'lon': pos['lon'],
        'position_source': pos['source'],
        'status': unit.status,
        'status_updated': unit.status_updated_at.isoformat() if unit.status_updated_at else None,
    }


def load_registry():
    """
    (units, label) for dispatch.recommend(). `units` is None when the registry is
    empty, so the engine falls back to the synthetic placeholder list.
    Busy and offline units are included here; the engine reports and skips them.
    """
    rows = list(ResponseUnit.objects.filter(is_active=True).select_related('live_location'))
    if not rows:
        return None, None
    label = 'station registry (database)'
    if all(u.is_demo for u in rows):
        label += ' - demo placeholder data, not real stations'
    return [unit_to_dict(u) for u in rows], label
