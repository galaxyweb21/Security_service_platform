"""Raise a warning for camera alerts nobody has reviewed. Run every minute or two (Task Scheduler / cron)."""

from django.core.cache import cache
from django.core.management.base import BaseCommand
from django.utils import timezone

from core.alert_service import broadcast_alert
from incidents import camera_rules, camera_stats
from incidents.models import CameraEvent


class Command(BaseCommand):
    help = 'Warn operators about camera alerts pending longer than the limit (once per alert).'

    def add_arguments(self, parser):
        parser.add_argument('--minutes', type=int, default=camera_stats.OVERDUE_MINUTES)

    def handle(self, *args, **o):
        now = timezone.now()
        rows = [{'id': e.pk, 'status': e.status, 'received_at': e.received_at, 'kind': e.kind, 'camera': e.camera.name}
                for e in CameraEvent.objects.select_related('camera').filter(status='PENDING')]
        sent = 0
        for e in camera_stats.overdue(rows, now, o['minutes']):
            if not cache.add(f'camera-escalated:{e["id"]}', 1, 24 * 3600):
                continue
            broadcast_alert('incident', 'critical', f'Camera alert unreviewed: {e["camera"]}',
                            f'{camera_rules.label(e["kind"])} has waited over {o["minutes"]} minutes',
                            {'camera_event_id': e['id']})
            sent += 1
        self.stdout.write(self.style.SUCCESS('Escalated %d alert(s).' % sent))
