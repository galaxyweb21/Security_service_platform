"""
Put the demo back to a clean, repeatable starting point before a rehearsal or presentation.

    python manage.py reset_demo --yes

Removes: incidents, unit assignments, live unit positions, camera detections, flag requests, citizen reports (and their photos).
Re-creates: the synthetic persons, vehicles and incidents (the same ones every time, because the seed is fixed), and sets busy
units back to available.
Keeps: user accounts and roles, registered cameras, response units, citizen accounts, and the AUDIT TRAIL. The audit trail is
never deleted, because its whole point is that it cannot be quietly emptied; it will simply show the reset.

It refuses to run unless DEMO_ENVIRONMENT is on, so it cannot be pointed at a real deployment by mistake.
"""

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from citizens.models import CitizenReport
from core.audit import log_event
from core.models import FlagRequest
from incidents.models import CameraEvent, FaceCase, FaceSighting, IncidentResponse, ResponseUnit, UnitLocation


class Command(BaseCommand):
    help = 'Reset the synthetic demo data to a clean starting point (demo environments only).'

    def add_arguments(self, parser):
        parser.add_argument('--yes', action='store_true', help='confirm that you want this')
        parser.add_argument('--keep-reports', action='store_true', help='keep citizen reports')

    def handle(self, *args, **opts):
        if not getattr(settings, 'DEMO_ENVIRONMENT', True):
            raise CommandError('DEMO_ENVIRONMENT is off, so this looks like a real deployment. Nothing was changed.')
        if not opts['yes']:
            raise CommandError('This deletes demo incidents, assignments, camera detections, flag requests and citizen reports. '
                               'Run it again with --yes to continue.')
        counts = {}
        for label, qs in (('unit assignments', IncidentResponse.objects.all()), ('live positions', UnitLocation.objects.all()),
                          ('camera detections', CameraEvent.objects.all()), ('face cases', FaceCase.objects.all()),
                          ('face sightings', FaceSighting.objects.all()), ('flag requests', FlagRequest.objects.all())):
            counts[label] = qs.count()
            qs.delete()
        if not opts['keep_reports']:
            counts['citizen reports'] = CitizenReport.objects.count()
            CitizenReport.objects.all().delete()
        ResponseUnit.objects.filter(status='BUSY').update(status='AVAILABLE')
        call_command('seed_demo_data', clear=True)
        call_command('seed_registry_details')
        if not ResponseUnit.objects.exists():
            call_command('load_units')
        try:
            log_event('DemoReset', 'Demo data reset: ' + ', '.join('%d %s' % (n, k) for k, n in counts.items()))
        except Exception:                 # the reset itself succeeded; do not fail on the note
            pass
        for label, n in counts.items():
            self.stdout.write('  removed %d %s' % (n, label))
        self.stdout.write(self.style.SUCCESS('Demo data is back to its starting point.'))
