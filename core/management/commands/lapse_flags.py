"""
Clear wanted/stolen flags whose approved review date has passed.

    python manage.py lapse_flags

Run it from cron (hourly is plenty). Each lapse is written to the audit trail
and raised as a live alert. A flag stays only as long as someone keeps
renewing it with a fresh, approved request.
"""

from django.core.management.base import BaseCommand

from core.flag_service import lapse_expired


class Command(BaseCommand):
    help = 'Clear flags whose review date has passed'

    def handle(self, *args, **options):
        lapsed = lapse_expired()
        if not lapsed:
            self.stdout.write('No flags have lapsed.')
            return
        for flag_request in lapsed:
            self.stdout.write(self.style.WARNING(
                f'Lapsed: request #{flag_request.pk} ({flag_request.flag_type}, '
                f'review date {flag_request.review_by:%Y-%m-%d})'))
        self.stdout.write(self.style.SUCCESS(f'{len(lapsed)} flag(s) cleared.'))
