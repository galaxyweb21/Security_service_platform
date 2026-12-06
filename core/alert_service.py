"""
Service for broadcasting alerts over WebSocket.

Safe to call from both sync and async contexts:

- From Django views, signal handlers and management commands (sync):
  `broadcast_alert(...)`.
- From Channels consumers (async): `await abroadcast_alert(...)`.

Every alert is stored as an AlertEvent row (so a browser refresh can replay the
recent feed) and then pushed to the channel group. Who actually *receives* an
alert is decided per connection by core/policy.py (ALERT_CATEGORY_ROLES): the
group carries everything, the consumer drops what its user may not see.
"""

import asyncio
import logging

from asgiref.sync import async_to_sync, sync_to_async
from channels.layers import get_channel_layer
from django.core.cache import cache
from django.utils import timezone

from .net import mask_pin

logger = logging.getLogger(__name__)

ALERT_GROUP = 'security_alerts'

# Number of past alerts to replay on WebSocket connect.
DEFAULT_REPLAY_LIMIT = 20


def _message(category, severity, title, detail, metadata):
    return {
        'type': 'alert_message',
        'category': category,
        'severity': severity,
        'title': title,
        'detail': detail,
        'timestamp': timezone.now().isoformat(),
        'metadata': metadata or {},
    }


def _persist(category, severity, title, detail, metadata):
    """Store the alert BEFORE broadcasting so a replay always finds it."""
    try:
        from .models import AlertEvent
        AlertEvent.objects.create(
            category=category, severity=severity, title=title,
            detail=detail, metadata=metadata or {},
        )
    except Exception:
        logger.exception('Failed to persist alert event')


def should_alert(key, seconds=30):
    """
    True at most once per `seconds` for the same key.

    Stops a burst of identical events (a scanner hammering a URL, a password
    spray) from flooding every operator's screen and the AlertEvent table. The
    underlying audit entries are still written for each event.
    """
    return cache.add('alert-throttle:' + key, 1, seconds)


# ----------------------------------------------------------------------
# Async core
# ----------------------------------------------------------------------

async def abroadcast_alert(category, severity, title, detail='', metadata=None):
    """Async version of broadcast_alert, for Channels consumers and async views."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        logger.warning('No channel layer configured; alert dropped.')
        return

    await sync_to_async(_persist)(category, severity, title, detail, metadata)
    try:
        await channel_layer.group_send(
            ALERT_GROUP, _message(category, severity, title, detail, metadata))
        logger.info('Alert broadcast (async): [%s/%s] %s', category, severity, title)
    except Exception:
        logger.exception('Failed to broadcast alert (async)')


# ----------------------------------------------------------------------
# Sync wrapper
# ----------------------------------------------------------------------

def _running_in_event_loop():
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def broadcast_alert(category, severity, title, detail='', metadata=None):
    """
    Sync version of abroadcast_alert.

    Raises RuntimeError if called from inside a running event loop; use
    `await abroadcast_alert(...)` there.
    """
    if _running_in_event_loop():
        raise RuntimeError(
            'broadcast_alert() cannot be called from within an async '
            'event loop. Use `await abroadcast_alert(...)` instead. '
            f'(category={category!r}, title={title!r})'
        )

    channel_layer = get_channel_layer()
    if channel_layer is None:
        logger.warning('No channel layer configured; alert dropped.')
        return

    _persist(category, severity, title, detail, metadata)
    try:
        async_to_sync(channel_layer.group_send)(
            ALERT_GROUP, _message(category, severity, title, detail, metadata))
        logger.info('Alert broadcast (sync): [%s/%s] %s', category, severity, title)
    except Exception:
        logger.exception('Failed to broadcast alert (sync)')


# ----------------------------------------------------------------------
# Convenience wrappers (sync)
# ----------------------------------------------------------------------

def alert_new_incident(incident):
    severity_map = {'CRITICAL': 'critical', 'HIGH': 'warn', 'MEDIUM': 'warn', 'LOW': 'info'}
    broadcast_alert(
        category='incident',
        severity=severity_map.get(incident.severity, 'info'),
        title=f'{incident.get_incident_type_display()} — {incident.get_severity_display()}',
        detail=incident.description[:200] if incident.description else '',
        metadata={
            'incident_id': incident.id,
            'region': incident.region,
            'location': incident.location_description,
            'severity': incident.severity,
            'incident_type': incident.incident_type,
        },
    )


def alert_stolen_vehicle(vehicle):
    broadcast_alert(
        category='vehicle',
        severity='critical',
        title=f'STOLEN VEHICLE FLAGGED — {vehicle.registration_number}',
        detail=f'{vehicle.make} {vehicle.model} ({vehicle.color})',
        metadata={
            'vehicle_id': vehicle.id,
            'registration': vehicle.registration_number,
            'make': vehicle.make,
            'model': vehicle.model,
        },
    )


def alert_wanted_person(person):
    # Alerts are stored and replayed, so they carry a masked PIN only.
    masked = mask_pin(person.ghana_card_pin)
    broadcast_alert(
        category='person',
        severity='critical',
        title=f'WANTED PERSON FLAGGED — {person.full_name}',
        detail=f'Ghana Card: {masked} | Region: {person.region}',
        metadata={'person_id': person.id, 'ghana_card_pin_masked': masked, 'region': person.region},
    )


def alert_face_query(user, image_hash, face_count):
    broadcast_alert(
        category='face_query',
        severity='info',
        title=f'Face query executed — {face_count} face(s) detected',
        detail=f'Operator: {user.username if user and user.is_authenticated else "anonymous"}',
        metadata={'image_hash': image_hash, 'face_count': face_count},
    )


def alert_access_denied(user, method, path, status_code):
    broadcast_alert(
        category='security',
        severity='warn',
        title=f'Access denied — {method} {path}',
        detail=(
            f'User: {user.username if user and user.is_authenticated else "anonymous"} '
            f'| Status: {status_code}'
        ),
        metadata={'method': method, 'path': path, 'status': status_code},
    )


# ----------------------------------------------------------------------
# Replay
# ----------------------------------------------------------------------

def get_recent_alerts(limit=DEFAULT_REPLAY_LIMIT, categories=None):
    """
    Most recent alerts, oldest first (so the client's prepend logic leaves the
    newest at the top). `categories`, when given, restricts the result to the
    categories the connected user is allowed to see.
    """
    try:
        from .models import AlertEvent
        qs = AlertEvent.objects.order_by('-created_at')
        if categories is not None:
            qs = qs.filter(category__in=list(categories))
        events = list(qs[:limit])
    except Exception:
        logger.exception('Failed to query AlertEvent for replay')
        return []

    alerts = [event.to_payload() for event in events]
    alerts.reverse()
    return alerts
