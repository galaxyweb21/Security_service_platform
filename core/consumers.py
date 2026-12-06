"""
WebSocket consumers for real-time alerts.

    /ws/alerts/      every alert category the signed-in user is allowed to see
    /ws/incidents/   the same, restricted to incident events

Security properties:
  * The handshake is refused for anonymous users and for roles that may not
    receive any alert category (policy.ALERT_CATEGORY_ROLES).
  * Each connection only receives (and is only replayed) the categories its
    user's roles allow - fire service staff never see face-query or security
    events, for example.
  * Clients cannot inject alerts, except System_Admin triggering clearly
    labelled demo alerts while settings.ALLOW_DEMO_ALERTS is on.
  * Origin is checked in asgi.py (AllowedHostsOriginValidator).

Authentication happens once at connect: a socket stays open until it closes,
even if the user is signed out elsewhere. Heartbeats let clients notice drops.
"""

import asyncio
import json
import logging

from asgiref.sync import sync_to_async
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings
from django.utils import timezone

from . import policy

logger = logging.getLogger(__name__)

CLOSE_UNAUTHENTICATED = 4401
CLOSE_FORBIDDEN = 4403
MAX_CLIENT_MESSAGE = 4096
VALID_SEVERITIES = {'info', 'warn', 'critical'}


class AlertConsumer(AsyncWebsocketConsumer):
    GROUP_NAME = 'security_alerts'
    HEARTBEAT_INTERVAL = 30   # seconds
    REPLAY_LIMIT = 20         # number of recent alerts to replay on connect
    ONLY_CATEGORIES = None    # subclasses may narrow what is delivered

    async def connect(self):
        self._joined = False
        self.heartbeat_task = None

        user = self.scope.get('user')
        if user is None or not user.is_authenticated:
            await self.close(code=CLOSE_UNAUTHENTICATED)
            return

        from . import twofactor
        needs_2fa = await database_sync_to_async(twofactor.required_for)(user)
        if needs_2fa and not twofactor.verified_in(self.scope.get('session') or {}):
            await self.close(code=CLOSE_FORBIDDEN)
            return

        roles = await database_sync_to_async(policy.user_roles)(user)
        categories = policy.alert_categories_for(roles, user.is_superuser)
        if self.ONLY_CATEGORIES is not None:
            categories &= set(self.ONLY_CATEGORIES)
        if not categories:
            await self.close(code=CLOSE_FORBIDDEN)
            return

        self.categories = categories
        self.can_trigger_demo = bool(
            getattr(settings, 'ALLOW_DEMO_ALERTS', False)
            and (user.is_superuser or policy.ADMIN in roles)
        )

        await self.channel_layer.group_add(self.GROUP_NAME, self.channel_name)
        self._joined = True
        await self.accept()

        await self.send_json({
            'type': 'connection_established',
            'message': 'Connected to security alerts stream.',
            'channel': self.GROUP_NAME,
            'categories': sorted(self.categories),
            'server_time': timezone.now().isoformat(),
        })

        await self._replay_recent_alerts()
        self.heartbeat_task = asyncio.ensure_future(self._heartbeat_loop())

    async def disconnect(self, close_code):
        if self.heartbeat_task is not None:
            self.heartbeat_task.cancel()
        if self._joined:
            await self.channel_layer.group_discard(self.GROUP_NAME, self.channel_name)

    async def _replay_recent_alerts(self):
        try:
            from .alert_service import get_recent_alerts
            recent = await sync_to_async(get_recent_alerts)(
                limit=self.REPLAY_LIMIT, categories=self.categories)
        except Exception:
            logger.exception('Failed to fetch recent alerts for replay')
            return

        for alert in recent:
            try:
                await self.send_json(alert)
            except Exception:
                logger.exception('Failed to send replayed alert')
                return

    async def _heartbeat_loop(self):
        """Send a heartbeat every N seconds so clients know the feed is live."""
        try:
            while True:
                await asyncio.sleep(self.HEARTBEAT_INTERVAL)
                await self.send_json({
                    'type': 'heartbeat',
                    'server_time': timezone.now().isoformat(),
                })
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception('Heartbeat loop terminated unexpectedly')

    async def receive(self, text_data=None, bytes_data=None):
        """
        Client-to-server messages. The only supported action is
        'trigger_demo_alert', for System_Admin while demo alerts are enabled.
        """
        if not text_data or len(text_data) > MAX_CLIENT_MESSAGE:
            return
        try:
            data = json.loads(text_data)
        except (ValueError, TypeError):
            return
        if not isinstance(data, dict):
            return

        if data.get('action') == 'trigger_demo_alert' and self.can_trigger_demo:
            from .alert_service import abroadcast_alert
            severity = data.get('severity')
            await abroadcast_alert(
                category='demo',                       # clients cannot pick a real category
                severity=severity if severity in VALID_SEVERITIES else 'warn',
                title=str(data.get('title') or 'Demo alert triggered')[:200],
                detail=str(data.get('detail') or 'This is a manually triggered demo alert.')[:500],
                metadata={'triggered_by': 'dashboard', 'demo': True},
            )

    async def send_json(self, payload):
        await self.send(text_data=json.dumps(payload))

    async def alert_message(self, event):
        if event.get('category', 'general') not in self.categories:
            return
        await self.send_json({
            'type': 'alert',
            'category': event.get('category', 'general'),
            'severity': event.get('severity', 'info'),
            'title': event.get('title', ''),
            'detail': event.get('detail', ''),
            'timestamp': event.get('timestamp', ''),
            'metadata': event.get('metadata', {}),
        })


class IncidentConsumer(AlertConsumer):
    """Same as AlertConsumer but only incident events (live and replayed)."""

    ONLY_CATEGORIES = frozenset({'incident'})
