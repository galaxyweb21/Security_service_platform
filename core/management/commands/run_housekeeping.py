"""
Run the routine jobs in a loop (camera-alert escalation, deleting old face sightings and positions, lapsing flags ...).
For a hosted instance with no cron. On a normal server use the system scheduler instead, as the README describes.

    python manage.py run_housekeeping            # forever
    python manage.py run_housekeeping --once     # run everything due once, then stop
"""

import logging
import time

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from core import housekeeping

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Run routine jobs on a timer (for hosting with no cron).'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')
        parser.add_argument('--tick', type=int, default=30, help='seconds between checks (default 30)')

    def handle(self, *args, **opts):
        last = {}
        while True:
            now = timezone.now()
            for name, command, arguments, _ in housekeeping.due(last, now):
                try:
                    call_command(command, *arguments, verbosity=0)
                except Exception:                     # one failing job must not stop the others, or the loop
                    logger.exception('Housekeeping job failed: %s', name)
                last[command] = now
            if opts['once']:
                return
            time.sleep(opts['tick'])
