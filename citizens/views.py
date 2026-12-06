"""Citizen-facing pages and the JSON endpoint the report form uses."""

import json
from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods, require_POST

from core import policy
from core.map_providers import build_config
from core.net import get_client_ip, sha256_hex
from core.regions import REGION_NAMES

from . import rules, services, translations
from .context import COOKIE as LANG_COOKIE, enabled as enabled_languages
from .models import CitizenProfile, CitizenReport

EMERGENCY_NUMBERS = [
    ('112', 'Any emergency (police, fire, ambulance)'),
    ('191', 'Police'),
    ('192', 'Fire service'),
    ('193', 'Ambulance'),
]

CTX = {'emergency_numbers': EMERGENCY_NUMBERS}


def _profile(request):
    user = request.user
    if user.is_authenticated:
        return getattr(user, 'citizen_profile', None)
    return None


def citizen_required(view):
    """Signed-in, active citizens only. Staff accounts are sent to the dashboard."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            if request.path.startswith('/report/api/'):
                return JsonResponse({'errors': {'detail': 'Please sign in again.'}}, status=401)
            return redirect(f'/report/login/?next={request.path}')
        profile = _profile(request)
        if profile is None:
            if policy.has_any_role(request.user, policy.DASHBOARD_ROLES):
                return redirect('/dashboard/')
            return redirect('/report/login/')
        if profile.status != 'ACTIVE' or not profile.is_verified:
            logout(request)
            messages.error(request, 'This account cannot be used. Call 112 for emergencies.')
            return redirect('/report/login/')
        return view(request, profile, *args, **kwargs)

    return wrapper


def home(request):
    return render(request, 'citizens/home.html', {**CTX, 'profile': _profile(request)})


def privacy(request):
    return render(request, 'citizens/privacy.html', {**CTX, 'consent_version': services.CONSENT_VERSION})


@require_http_methods(['GET', 'POST'])
def register(request):
    if _profile(request):
        return redirect('/report/new/')
    values, errors = {}, {}
    if request.method == 'POST':
        values = {k: request.POST.get(k, '') for k in (
            'full_name', 'phone', 'id_type', 'id_country', 'id_number', 'website')}
        values.update(password=request.POST.get('password', ''), password2=request.POST.get('password2', ''),
                      consent=request.POST.get('consent') == 'on')
        try:
            profile = services.register(values, get_client_ip(request))
        except services.ServiceError as exc:
            errors = exc.errors
        else:
            request.session['pending_citizen'] = profile.pk
            return redirect('/report/verify/')
        values.pop('password'), values.pop('password2')
    return render(request, 'citizens/register.html', {
        **CTX, 'values': values, 'errors': errors,
        'countries': sorted(rules.ECOWAS_COUNTRIES.items(), key=lambda kv: kv[1]),
    })


@require_http_methods(['GET', 'POST'])
def verify(request):
    profile = CitizenProfile.objects.filter(pk=request.session.get('pending_citizen')).first()
    if profile is None or profile.is_verified:
        return redirect('/report/login/')
    errors, info = {}, ''
    if request.method == 'POST':
        try:
            if request.POST.get('resend'):
                services.send_otp(profile)
                info = 'We sent a new code.'
            else:
                services.confirm_otp(profile, request.POST.get('code', ''))
        except services.ServiceError as exc:
            errors = exc.errors
        else:
            if not request.POST.get('resend'):
                request.session.pop('pending_citizen', None)
                login(request, profile.user, backend='core.auth_backends.LockoutModelBackend')
                return redirect('/report/new/')
    masked = profile.phone[:4] + '*' * (len(profile.phone) - 8) + profile.phone[-4:]
    return render(request, 'citizens/verify.html', {**CTX, 'errors': errors, 'info': info, 'phone_masked': masked})


@require_http_methods(['GET', 'POST'])
def sign_in(request):
    if _profile(request):
        return redirect('/report/new/')
    errors, phone_value = {}, ''
    if request.method == 'POST':
        phone_value = request.POST.get('phone', '')
        password = request.POST.get('password', '')
        profile = None
        try:
            phone = rules.normalise_phone(phone_value)
            profile = CitizenProfile.objects.select_related('user').filter(phone=phone).first()
            # Unknown numbers still go through authenticate() so they count towards the lockout,
            # under a name that does not put the phone number in the audit trail.
            username = profile.user.username if profile else 'unknown:' + sha256_hex(phone)[:10]
        except ValueError:
            username = 'unknown:invalid'
        user = authenticate(request, username=username, password=password)
        if (user is None and profile is not None and not profile.is_verified
                and profile.user.check_password(password)):
            request.session['pending_citizen'] = profile.pk
            return redirect('/report/verify/')
        if user is None or profile is None or profile.status != 'ACTIVE':
            errors['detail'] = 'Wrong number or password, or the account is locked for a few minutes.'
        else:
            login(request, user)
            target = request.GET.get('next', '')
            if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}) or not target.startswith('/report/'):
                target = '/report/new/'
            return redirect(target)
    return render(request, 'citizens/login.html', {**CTX, 'errors': errors, 'phone_value': phone_value})


@require_POST
def sign_out(request):
    logout(request)
    return redirect('/report/')


@ensure_csrf_cookie
@citizen_required
def new_report(request, profile):
    config = build_config(default_id='esri-street')
    return render(request, 'citizens/new_report.html', {
        **CTX, 'profile': profile,
        'map_config': config,
        'regions': sorted(REGION_NAMES.items(), key=lambda kv: kv[1]),
        'categories': [('FIRE', 'Fire'), ('MEDICAL', 'Medical emergency'), ('ACCIDENT', 'Road accident'),
                       ('CRIME', 'Crime'), ('SUSPICIOUS', 'Suspicious activity')],
    })


@require_POST
@citizen_required
def submit_report(request, profile):
    """JSON in, JSON out. CSRF-protected (the page sends the X-CSRFToken header)."""
    if len(request.body) > 20_000:
        return JsonResponse({'errors': {'detail': 'Request too large.'}}, status=413)
    try:
        data = json.loads(request.body.decode('utf-8'))
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        return JsonResponse({'errors': {'detail': 'Send the report as JSON.'}}, status=400)
    try:
        report, created = services.create_report(profile, data)
    except services.ServiceError as exc:
        return JsonResponse({'errors': exc.errors}, status=exc.status)
    return JsonResponse({'reference': report.reference, 'status': report.get_status_display(), 'created': created},
                        status=201 if created else 200)


@require_POST
@citizen_required
def upload_photo(request, profile, reference):
    """multipart: field `photo`. Only the citizen who sent the report can add to it; at most 3 photos; each is cleaned first."""
    from .models import ReportPhoto
    from . import photo_rules
    report = CitizenReport.objects.filter(reference=reference, reporter=profile).first()
    if report is None:
        return JsonResponse({'errors': {'detail': 'No such report.'}}, status=404)
    if report.status in ('REJECTED', 'PROMOTED'):
        return JsonResponse({'errors': {'detail': 'This report is closed. Photos can no longer be added.'}}, status=409)
    upload = request.FILES.get('photo')
    if upload is None:
        return JsonResponse({'errors': {'detail': 'No photo was sent.'}}, status=400)
    if not photo_rules.can_add(report.photos.count()):
        return JsonResponse({'errors': {'detail': 'You can attach up to %d photos.' % photo_rules.MAX_PHOTOS}}, status=409)
    if upload.size > photo_rules.MAX_UPLOAD_BYTES:
        return JsonResponse({'errors': {'detail': 'The photo is larger than 6 MB.'}}, status=413)
    try:
        body, w, h, digest = photo_rules.clean_photo(upload.read())
    except photo_rules.PhotoError as exc:
        return JsonResponse({'errors': {'detail': str(exc)}}, status=400)
    photo = ReportPhoto.objects.create(report=report, data=body, sha256=digest, width=w, height=h)
    return JsonResponse({'id': photo.pk, 'count': report.photos.count()}, status=201)


@citizen_required
def my_reports(request, profile):
    reports = CitizenReport.objects.filter(reporter=profile).order_by('-created_at')[:50]
    return render(request, 'citizens/mine.html', {**CTX, 'profile': profile, 'reports': reports})


@require_POST
@citizen_required
def close_account(request, profile):
    services.close_account(profile)
    logout(request)
    messages.success(request, 'Your account has been closed and your personal details erased.')
    return redirect('/report/')


def set_language(request, code):
    """Remember the visitor's language in a cookie, then go back where they were."""
    code = translations.normalise(code, enabled_languages())
    target = request.GET.get('next', '/report/')
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
        target = '/report/'
    response = redirect(target)
    response.set_cookie(LANG_COOKIE, code, max_age=365 * 24 * 3600, samesite='Lax',
                        httponly=True, secure=request.is_secure())
    return response
