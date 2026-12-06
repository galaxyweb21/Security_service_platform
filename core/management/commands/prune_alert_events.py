"""
Remove AlertEvent rows older than N days.

Usage:
    python manage.py prune_alert_events
    python manage.py prune_alert_events --days 7
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import AlertEvent


class Command(BaseCommand):
    help = 'Delete AlertEvent rows older than N days (default: 30)'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=30)

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(days=options['days'])
        deleted, _ = AlertEvent.objects.filter(created_at__lt=cutoff).delete()
        self.stdout.write(self.style.SUCCESS(
            f'Deleted {deleted} alert events older than {options["days"]} days.'
        ))