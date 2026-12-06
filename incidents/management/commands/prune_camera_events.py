"""Delete old camera detections (data minimisation). Confirmed ones stay linked to their incident."""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from incidents.models import CameraEvent


class Command(BaseCommand):
    help = 'Delete dismissed and unreviewed camera detections older than --days (default 30).'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=30)

    def handle(self, *args, **o):
        cutoff = timezone.now() - timedelta(days=max(1, o['days']))
        n, _ = CameraEvent.objects.filter(received_at__lt=cutoff,
                                          status__in=['DISMISSED', 'PENDING']).delete()
        self.stdout.write(self.style.SUCCESS('Deleted %d camera detection(s).' % n))
