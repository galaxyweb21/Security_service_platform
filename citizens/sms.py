"""
Sending text messages (one-time codes).

settings.SMS_BACKEND chooses how:

    'console'   log the message on the server. Development only: the code appears in
                the runserver window. Refused when DEBUG is off, unless SMS_ALLOW_CONSOLE=1 on a DEMO_ENVIRONMENT.
    'locmem'    keep messages in `outbox` (used by the tests).
    'a.b.Class' any class with a `send(phone, text)` method, e.g. a wrapper around your
                SMS provider's API. Add it there; nothing else in the project changes.

No provider is built in: choosing one (and its terms, sender ID and cost) is a
decision for the operator. If no backend is configured in production, registration
is switched off rather than sending codes nowhere.
"""

import logging

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)

outbox = []          # filled by the 'locmem' backend


class SmsNotConfigured(Exception):
    """Raised when no usable SMS backend is set up."""


def _backend_name():
    return getattr(settings, 'SMS_BACKEND', '') or ''


def is_configured():
    name = _backend_name()
    if name == 'console':
        # Development, or a hosted demo that opted in AND is marked as a demo (synthetic data only).
        return bool(settings.DEBUG) or bool(getattr(settings, 'SMS_ALLOW_CONSOLE', False) and getattr(settings, 'DEMO_ENVIRONMENT', False))
    return bool(name)


def send_sms(phone, text):
    name = _backend_name()
    if not is_configured():
        raise SmsNotConfigured('No SMS backend is configured.')
    if name == 'console':
        logger.warning('SMS to %s: %s', phone, text)        # nosec - development only
        print(f'\n[SMS to {phone}] {text}\n')
        return
    if name == 'locmem':
        outbox.append((phone, text))
        return
    try:
        backend = import_string(name)()
    except ImportError as exc:
        raise ImproperlyConfigured(f'SMS_BACKEND {name!r} could not be imported: {exc}')
    backend.send(phone, text)
