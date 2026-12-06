"""
Prepare a HOSTED DEMO in one step (used by the Render build). Safe to run on every deploy: it does nothing when the demo already exists.

    python manage.py bootstrap_demo

It creates the demo users (one shared password from DEMO_USER_PASSWORD), synthetic people/vehicles/incidents, the synthetic registry
details, stand-in response units and two demo cameras. It refuses to run unless DEMO_ENVIRONMENT is on, so it can never touch a
real deployment. No real data is created or needed.
"""

import os

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from core.demo_bootstrap import plan

DEMO_CAMERAS = (
    ('CAM-DEMO-1', 'Demo camera: Circle junction', 5.5700, -0.2180),
    ('CAM-DEMO-2', 'Demo camera: Kwame Nkrumah interchange', 5.5600, -0.2060),
)
MARKER_USER = 'police_demo'


class Command(BaseCommand):
    help = 'Create demo users, synthetic data, units and demo cameras for a hosted demo (does nothing if already done).'

    def handle(self, *args, **opts):
        done = User.objects.filter(username=MARKER_USER).exists()
        try:
            steps = plan(getattr(settings, 'DEMO_ENVIRONMENT', False), os.environ.get('DEMO_USER_PASSWORD', ''), done)
        except ValueError as exc:
            raise CommandError(str(exc))
        if not steps:
            self.stdout.write('Demo already prepared. Nothing to do.')
            return
        call_command('setup_demo_users', force=True)
        call_command('seed_demo_data')
        call_command('seed_registry_details')
        call_command('load_units', synthetic=True)
        from incidents.models import Camera
        for code, name, lat, lon in DEMO_CAMERAS:
            if not Camera.objects.filter(code=code).exists():
                call_command('register_camera', code, name=name, region='GA', lat=lat, lon=lon, demo=True)
        self.stdout.write(self.style.SUCCESS('Demo prepared: users, synthetic data, units and two demo cameras.'))
