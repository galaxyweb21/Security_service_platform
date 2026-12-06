"""
Verify the sealed audit trail. Exits non-zero if anything was tampered with, so
it can run from monitoring.

    python manage.py verify_audit_trail
    python manage.py verify_audit_trail --expected-last-hash <hash recorded off-box>
"""

from django.core.management.base import BaseCommand, CommandError

from core.audit_seals import verify_trail


class Command(BaseCommand):
    help = 'Verify the hash-chained audit trail'

    def add_arguments(self, parser):
        parser.add_argument('--expected-last-hash',
                            help='Newest block hash recorded outside the application')

    def handle(self, *args, **options):
        result = verify_trail(expected_last_hash=options['expected_last_hash'])
        self.stdout.write(
            f'{result["blocks"]} block(s), {result["sealed_entries"]} sealed entries, '
            f'{result["unsealed_entries"]} not yet sealed. Keyed: {result["keyed"]}.')

        if not result['intact']:
            for problem in result['problems']:
                self.stderr.write(self.style.ERROR('  ' + problem))
            raise CommandError('AUDIT TRAIL VERIFICATION FAILED.')
        self.stdout.write(self.style.SUCCESS('Audit trail intact.'))
