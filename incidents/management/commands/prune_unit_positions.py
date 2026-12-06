"""Delete shared unit positions older than the retention period (default 12 hours)."""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from incidents import tracking_rules
from incidents.models import UnitLocation


class Command(BaseCommand):
    help = 'Delete unit positions older than --hours (default %d).' % tracking_rules.RETENTION_HOURS

    def add_arguments(self, parser):
        parser.add_argument('--hours', type=int, default=tracking_rules.RETENTION_HOURS)

    def handle(self, *args, **o):
        cutoff = timezone.now() - timedelta(hours=max(1, o['hours']))
        n, _ = UnitLocation.objects.filter(reported_at__lt=cutoff).delete()
        self.stdout.write(self.style.SUCCESS('Deleted %d old unit position(s).' % n))
