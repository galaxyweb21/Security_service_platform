from django.core.management.base import BaseCommand, CommandError

from core import evidence_pack


class Command(BaseCommand):
    help = 'Check that an evidence pack ZIP is exactly as the platform exported it.'

    def add_arguments(self, parser):
        parser.add_argument('path')
        parser.add_argument('--expect-seal', help='the seal recorded in the audit trail for this export')

    def handle(self, *args, **opts):
        try:
            with open(opts['path'], 'rb') as fh:
                data = fh.read()
        except OSError as exc:
            raise CommandError('Cannot read %s: %s' % (opts['path'], exc))
        r = evidence_pack.verify_pack(data, expect_seal=opts.get('expect_seal'))
        if r['intact']:
            self.stdout.write(self.style.SUCCESS('INTACT: %d files match. Seal %s' % (r['checked'], r['seal'])))
            return
        for p in r['problems']:
            self.stderr.write(self.style.ERROR('PROBLEM: ' + p))
        raise CommandError('The pack is NOT intact.')
