"""Remove a user's two-factor enrolment (lost phone / new phone)."""

from auditlog.models import LogEntry  # noqa: F401  (ensures auditlog is installed)
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from core.audit import log_event
from core.models import TotpDevice


class Command(BaseCommand):
    help = 'Delete the authenticator enrolment for USERNAME so they can enrol again at /security/2fa/.'

    def add_arguments(self, parser):
        parser.add_argument('username')

    def handle(self, *args, **opts):
        User = get_user_model()
        try:
            user = User.objects.get(**{User.USERNAME_FIELD: opts['username']})
        except User.DoesNotExist:
            raise CommandError('No such user: %s' % opts['username'])
        deleted, _ = TotpDevice.objects.filter(user=user).delete()
        log_event('TwoFactorReset', 'user=%s | by=management_command | removed=%d' % (user.get_username(), deleted))
        self.stdout.write(self.style.SUCCESS(
            'Two-factor enrolment removed for %s.' % user.get_username() if deleted
            else '%s had no two-factor enrolment.' % user.get_username()))
