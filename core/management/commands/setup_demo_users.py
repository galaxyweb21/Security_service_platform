"""
Create one demo user per role for testing the access policy.

Usage:
    python manage.py setup_demo_users             # random passwords, printed once
    python manage.py setup_demo_users --reset     # delete and recreate
    DEMO_USER_PASSWORD=... python manage.py setup_demo_users   # one shared password

Safety:
  * Refuses to run unless DEBUG is on (or --force is given). Demo accounts,
    especially the System_Admin superuser, must never exist in production.
  * No password is hard-coded in the repository. Each user gets a fresh random
    password that is shown once in this command's output.
"""

import os
import secrets

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand, CommandError

DEMO_USERS = [
    ('police_demo',    'Police'),
    ('supervisor_demo', 'Police_Supervisor'),
    ('gnfs_demo',      'GNFS'),
    ('nadmo_demo',     'NADMO'),
    ('nia_demo',       'NIA_Operator'),
    ('dvla_demo',      'DVLA_Operator'),
    ('nsb_demo',       'NSB_Analyst'),
    ('oversight_demo', 'Oversight'),
    ('admin_demo',     'System_Admin'),
]


class Command(BaseCommand):
    help = 'Create demo users with each role (development only)'

    def add_arguments(self, parser):
        parser.add_argument('--reset', action='store_true', help='Delete and recreate')
        parser.add_argument('--force', action='store_true',
                            help='Allow running with DEBUG off (not for production)')

    def handle(self, *args, **options):
        if not settings.DEBUG and not options['force']:
            raise CommandError(
                'Refusing to create demo users while DEBUG is off. '
                'Use --force only on a throwaway environment.'
            )

        shared = os.environ.get('DEMO_USER_PASSWORD')

        if options['reset']:
            User.objects.filter(username__in=[u for u, _ in DEMO_USERS]).delete()
            self.stdout.write('Deleted existing demo users.')

        issued = []
        for username, role in DEMO_USERS:
            try:
                group = Group.objects.get(name=role)
            except Group.DoesNotExist:
                self.stdout.write(self.style.WARNING(
                    f'Role "{role}" does not exist. Run migrations first.'))
                continue

            user, created = User.objects.get_or_create(username=username)
            password = shared or secrets.token_urlsafe(12)
            user.set_password(password)
            user.is_staff = role == 'System_Admin'
            user.is_superuser = role == 'System_Admin'
            user.save()
            user.groups.set([group])
            issued.append((username, role, password, 'created' if created else 'updated'))

        self.stdout.write('')
        for username, role, password, state in issued:
            self.stdout.write(self.style.SUCCESS(
                f'  {username:16s} {role:14s} {state:8s} password: {password}'))
        self.stdout.write(self.style.WARNING(
            '\nPasswords are shown once. Sign in at /login/ or /admin/.'))
