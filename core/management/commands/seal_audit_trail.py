"""
Seal new audit entries into the tamper-evident chain.

    python manage.py seal_audit_trail

Run it often (every few minutes from cron / a systemd timer): entries written
after the latest seal are not yet protected. After each run, copy the printed
block hash somewhere the application cannot write to (WORM storage, an e-mail
to the oversight body); it is the only defence against the seal file itself
being truncated. Set AUDIT_SEAL_KEY so the chain cannot be rebuilt from the
file alone. See core/audit_chain.py.
"""

from django.core.management.base import BaseCommand, CommandError

from core.audit_seals import seal_new_entries, seal_path


class Command(BaseCommand):
    help = 'Seal new audit entries into the hash chain'

    def add_arguments(self, parser):
        parser.add_argument('--max', type=int, default=5000,
                            help='Most entries to seal in one block (default 5000)')

    def handle(self, *args, **options):
        try:
            block = seal_new_entries(max_entries=options['max'])
        except RuntimeError as exc:
            raise CommandError(str(exc))

        if block is None:
            self.stdout.write('Nothing new to seal.')
            return
        self.stdout.write(self.style.SUCCESS(
            f'Sealed block {block["block"]}: entries {block["first_id"]}-{block["last_id"]} '
            f'({block["count"]}) into {seal_path()}'))
        self.stdout.write(f'Block hash (record this off-box): {block["hash"]}')
