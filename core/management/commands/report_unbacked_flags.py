"""
List flags that are set but have no approved request behind them.

    python manage.py report_unbacked_flags

Expect this to be empty in production. Demo data created by seed_demo_data is
reported here by design: it was never approved through the workflow. Exits
non-zero when anything is found so it can run from monitoring.
"""

from django.core.management.base import BaseCommand, CommandError

from core.flag_service import unbacked_flags


class Command(BaseCommand):
    help = 'Report flags with no approved request behind them'

    def handle(self, *args, **options):
        found = unbacked_flags()
        for item in found:
            self.stdout.write(f'  {item["flag_type"]:15s} id={item["target_id"]:<6} {item["target"]}')
        if found:
            raise CommandError(f'{len(found)} flag(s) have no approved request behind them.')
        self.stdout.write(self.style.SUCCESS('Every set flag is backed by an approved request.'))
