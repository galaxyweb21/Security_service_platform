"""Delete raw camera face data older than the retention period (24 hours by default). Run this every hour."""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from core import face_tracking as ft
from incidents.models import FaceSighting


class Command(BaseCommand):
    help = 'Delete face sightings older than --hours (default 24).'

    def add_arguments(self, parser):
        parser.add_argument('--hours', type=int, default=ft.SIGHTING_RETENTION_HOURS)

    def handle(self, *args, **o):
        cutoff = timezone.now() - timedelta(hours=max(1, o['hours']))
        n, _ = FaceSighting.objects.filter(received_at__lt=cutoff).delete()
        self.stdout.write(self.style.SUCCESS('Deleted %d face sighting(s).' % n))
