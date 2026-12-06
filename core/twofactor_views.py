"""Set-up and code-entry pages for two-factor sign-in."""

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from . import totp, twofactor
from .audit import log_access
from .models import TotpDevice

ISSUER = 'Ghana Security Platform'


def _fail_key(user):
    return 'totp-fail:%s' % user.pk


def _locked(user):
    return cache.get(_fail_key(user), 0) >= getattr(settings, 'LOGIN_FAILURE_LIMIT', 5)


def _fail(user):
    key = _fail_key(user)
    cache.add(key, 0, getattr(settings, 'LOGIN_COOLOFF_SECONDS', 300))
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, getattr(settings, 'LOGIN_COOLOFF_SECONDS', 300))


def _page(request, **ctx):
    ctx.setdefault('next', twofactor.safe_next(request))
    ctx['enforced'] = twofactor.enforced()
    ctx['hours'] = twofactor.session_hours()
    response = render(request, 'core/twofactor.html', ctx)
    response['Cache-Control'] = 'no-store'
    return response


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
def setup(request):
    user = request.user
    device = TotpDevice.objects.filter(user=user).first()

    if device and device.confirmed:
        return _page(request, mode='enabled', verified=twofactor.verified_in(request.session))

    if device is None:
        device = TotpDevice.objects.create(user=user, secret=totp.new_secret())

    error = ''
    if request.method == 'POST':
        if _locked(user):
            error = 'Too many wrong codes. Wait a few minutes and try again.'
        else:
            step = totp.verify(device.secret, request.POST.get('code', ''))
            if step is None:
                _fail(user)
                log_access(request, 'TwoFactorSetupFailed', user.get_username())
                error = 'That code is not right. Check the app and your phone clock, then try again.'
            else:
                codes = totp.new_backup_codes()
                device.confirmed = True
                device.confirmed_at = timezone.now()
                device.last_used_step = step
                device.backup_hashes = [totp.hash_backup(c) for c in codes]
                device.save()
                cache.delete(_fail_key(user))
                twofactor.mark_verified(request)
                log_access(request, 'TwoFactorEnabled', user.get_username())
                return _page(request, mode='done', backup_codes=codes)

    return _page(request, mode='setup', error=error,
                 secret=totp.group_secret(device.secret),
                 uri=totp.otpauth_uri(device.secret, user.get_username(), ISSUER))


@never_cache
@login_required
@require_http_methods(['GET', 'POST'])
def verify(request):
    user = request.user
    device = TotpDevice.objects.filter(user=user, confirmed=True).first()
    if device is None:
        return redirect('2fa-setup')

    error = ''
    if request.method == 'POST':
        code = request.POST.get('code', '')
        if _locked(user):
            error = 'Too many wrong codes. Wait a few minutes and try again.'
            log_access(request, 'TwoFactorLocked', user.get_username())
        else:
            step = totp.verify(device.secret, code, last_used_step=device.last_used_step)
            used_backup = False
            if step is None:
                left = totp.consume_backup(device.backup_hashes, code)
                if left is not None:
                    device.backup_hashes = left
                    device.save(update_fields=['backup_hashes'])
                    used_backup = True
            else:
                # Compare-and-set so two simultaneous requests cannot reuse one code.
                changed = TotpDevice.objects.filter(
                    pk=device.pk, last_used_step__lt=step).update(last_used_step=step)
                if not changed:
                    step = None
            if step is not None or used_backup:
                cache.delete(_fail_key(user))
                twofactor.mark_verified(request)
                log_access(request, 'TwoFactorVerified', user.get_username(),
                           method='backup_code' if used_backup else 'totp',
                           backup_codes_left=len(device.backup_hashes))
                return redirect(twofactor.safe_next(request))
            _fail(user)
            log_access(request, 'TwoFactorFailed', user.get_username())
            error = 'That code is not right or was already used.'

    return _page(request, mode='verify', error=error)
