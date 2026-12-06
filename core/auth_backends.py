"""
Brute-force protection for logins.

This replaces the commented-out django-defender block in settings.py with a
small cache-based lockout that needs no extra package:

* failures are counted per (username, client IP), so an attacker cannot lock
  a real officer out of their account from another address (the "username-only
  lockout DoS" the old settings comment warned about);
* after LOGIN_FAILURE_LIMIT failures the pair is refused for
  LOGIN_COOLOFF_SECONDS, even with the right password;
* a successful login clears the counter.

Every refused or failed attempt still fires Django's user_login_failed signal,
so core/signals.py records it in the audit trail and the live alert feed.

Counters live in Django's cache. With the default LocMemCache the count is per
server process; set REDIS_URL in production so all workers share it.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.core.cache import cache

from .net import get_client_ip


def _limit():
    return getattr(settings, 'LOGIN_FAILURE_LIMIT', 5)


def _cooloff():
    return getattr(settings, 'LOGIN_COOLOFF_SECONDS', 300)


def lockout_key(username, ip):
    return 'login-fail:{}:{}'.format((username or '').strip().lower()[:150], ip)


def is_locked(username, ip):
    return cache.get(lockout_key(username, ip), 0) >= _limit()


def register_failure(username, ip):
    """Count one failure; the window starts at the first failure."""
    key = lockout_key(username, ip)
    cache.add(key, 0, _cooloff())
    try:
        return cache.incr(key)
    except ValueError:      # key expired between add() and incr()
        cache.set(key, 1, _cooloff())
        return 1


def clear_failures(username, ip):
    cache.delete(lockout_key(username, ip))


class LockoutModelBackend(ModelBackend):
    """ModelBackend plus per-(username, IP) lockout."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(get_user_model().USERNAME_FIELD)
        if username is None or password is None:
            return None

        ip = get_client_ip(request)

        if is_locked(username, ip):
            return None

        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is None:
            register_failure(username, ip)
        else:
            clear_failures(username, ip)
        return user
