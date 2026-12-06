"""
Two-factor sign-in (TOTP) for supervisors, oversight and administrators.

Opt-in: set TWOFACTOR_REQUIRED=1. When on, anyone whose role is in
TWOFACTOR_ROLES (and every superuser) must, once per sign-in, enter a code from
their authenticator app before any page or API call other than the 2FA pages
themselves is allowed:

    * browser page  -> redirected to set-up (first time) or code entry
    * API / AJAX    -> 403 {"code": "2fa_required"}
    * WebSocket     -> refused (see consumers.py)

The proof lives in the server-side session, so it covers the REST API too (it
only accepts session authentication) and disappears on sign-out.
"""

import time

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from . import policy

SESSION_KEY = 'gsp_2fa_at'
PREFIX = '/security/2fa/'
EXEMPT_PREFIXES = (PREFIX, '/api-auth/', '/login/', '/static/', '/healthz/', '/report/', '/admin/logout/',
                   '/admin/login/', '/favicon.ico')


def enforced():
    return bool(getattr(settings, 'TWOFACTOR_REQUIRED', False))


def required_roles():
    return frozenset(getattr(settings, 'TWOFACTOR_ROLES', ()) or ())


def session_hours():
    return float(getattr(settings, 'TWOFACTOR_SESSION_HOURS', 12))


def required_for(user):
    """True when this user must use a second factor under the current settings."""
    if not enforced() or user is None or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return bool(policy.user_roles(user) & required_roles())


def verified_in(session, now=None):
    """Is there a fresh proof of a second factor in this session?"""
    at = session.get(SESSION_KEY)
    if not isinstance(at, (int, float)):
        return False
    now = time.time() if now is None else now
    return 0 <= now - at <= session_hours() * 3600


def mark_verified(request):
    request.session.cycle_key()      # new session id once the second factor is proven
    request.session[SESSION_KEY] = time.time()


def safe_next(request, fallback='/dashboard/'):
    target = request.POST.get('next') or request.GET.get('next') or ''
    ok = url_has_allowed_host_and_scheme(target, {request.get_host()},
                                         require_https=request.is_secure())
    return target if ok and target.startswith('/') and not target.startswith('//') else fallback


def has_confirmed_device(user):
    from .models import TotpDevice
    return TotpDevice.objects.filter(user=user, confirmed=True).exists()


class TwoFactorMiddleware:
    """Place after AuthenticationMiddleware."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if enforced() and not request.path.startswith(EXEMPT_PREFIXES):
            user = request.user
            if required_for(user) and not verified_in(request.session):
                return self._challenge(request, user)
        return self.get_response(request)

    def _challenge(self, request, user):
        enrolled = has_confirmed_device(user)
        wants_json = (request.path.startswith('/api/')
                      or 'application/json' in request.headers.get('Accept', '')
                      or request.headers.get('X-Requested-With') == 'XMLHttpRequest')
        if wants_json:
            return JsonResponse({
                'detail': 'Two-factor verification is required for your role.',
                'code': '2fa_required',
                'next': reverse('2fa-verify' if enrolled else '2fa-setup'),
            }, status=403)
        url = reverse('2fa-verify' if enrolled else '2fa-setup')
        return redirect('%s?next=%s' % (url, request.get_full_path()))
