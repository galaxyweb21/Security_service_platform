from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from citizens import photo_rules
from citizens.models import ReportPhoto


class Command(BaseCommand):
    help = 'Delete citizen report photos past their retention period (default 90 days; 365 for reports that became incidents).'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **opts):
        base = int(getattr(settings, 'CITIZEN_PHOTO_RETENTION_DAYS', 90))
        kept = int(getattr(settings, 'CITIZEN_PHOTO_PROMOTED_RETENTION_DAYS', 365))
        now = timezone.now()
        doomed = [p.pk for p in ReportPhoto.objects.select_related('report').only('id', 'created_at', 'report__status')
                  if p.created_at < now - timedelta(days=photo_rules.retention_days(p.report.status, base, kept))]
        if not opts['dry_run'] and doomed:
            ReportPhoto.objects.filter(pk__in=doomed).delete()
        self.stdout.write('%s %d photo(s).' % ('Would delete' if opts['dry_run'] else 'Deleted', len(doomed)))
