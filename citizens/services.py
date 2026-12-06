"""Citizen registration, phone verification and report creation."""

import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.alert_service import broadcast_alert
from core.regions import REGION_NAMES
from incidents.models import Incident
from incidents.triage import triage

from . import identity, rules, sms
from .models import CitizenProfile, CitizenReport, PhoneOtp

logger = logging.getLogger(__name__)

CONSENT_VERSION = '2026-12'
REGISTER_PER_IP_PER_HOUR = 5


class ServiceError(Exception):
    """A problem with the user's input. `errors` maps field -> message."""

    def __init__(self, errors, status=400):
        super().__init__(str(errors))
        self.errors = errors if isinstance(errors, dict) else {'detail': str(errors)}
        self.status = status


def _key():
    return getattr(settings, 'CITIZEN_ID_KEY', None) or settings.SECRET_KEY


def _bump(cache_key, seconds):
    cache.add(cache_key, 0, seconds)
    try:
        return cache.incr(cache_key)
    except ValueError:
        cache.set(cache_key, 1, seconds)
        return 1


# ---------------------------------------------------------------- registration

def register(data, ip):
    """
    Create an unverified citizen account and text a code to the phone.
    Returns the profile. The user stays inactive until the code is confirmed.
    """
    if data.get('website'):                          # honeypot: real people leave it empty
        raise ServiceError({'detail': 'Could not register.'})
    if not sms.is_configured():
        raise ServiceError({'detail': 'Registration is temporarily unavailable. Call 112 for emergencies.'}, status=503)
    errors = {}
    try:
        name = rules.clean_name(data.get('full_name'))
    except ValueError as exc:
        errors['full_name'] = str(exc)
    try:
        phone = rules.normalise_phone(data.get('phone'))
    except ValueError as exc:
        errors['phone'] = str(exc)
    try:
        id_type, country, number = rules.normalise_id(data.get('id_type'), data.get('id_country'), data.get('id_number'))
    except ValueError as exc:
        errors['id_number'] = str(exc)
    password = data.get('password') or ''
    try:
        validate_password(password)
    except ValidationError as exc:
        errors['password'] = ' '.join(exc.messages)
    if password != data.get('password2', password):
        errors['password2'] = 'The two passwords do not match.'
    if not data.get('consent'):
        errors['consent'] = 'You must agree to the privacy notice to register.'
    if errors:
        raise ServiceError(errors)

    # Counted only for well-formed attempts, so typos do not lock anyone out; this limits
    # how many texts one network can trigger.
    if _bump(f'citizen-register:{ip}', 3600) > REGISTER_PER_IP_PER_HOUR:
        raise ServiceError({'detail': 'Too many registrations from this network. Try again later.'}, status=429)

    try:
        verification = identity.verify(id_type, country, number, name, phone)
    except ValueError as exc:
        raise ServiceError({'id_number': str(exc)})

    hashed = rules.id_hash(_key(), id_type, country, number)
    taken = 'An account already exists for these details. Try signing in.'
    with transaction.atomic():
        # An earlier attempt that never confirmed its phone must not block the real owner.
        stale = CitizenProfile.objects.filter(phone_verified_at__isnull=True)
        for profile in stale.filter(phone=phone) | stale.filter(id_hash=hashed):
            profile.user.delete()
        if CitizenProfile.objects.filter(phone=phone).exists() or CitizenProfile.objects.filter(id_hash=hashed).exists():
            raise ServiceError({'detail': taken}, status=409)

        user = User(username='cit_' + uuid.uuid4().hex[:12], is_active=False)
        user.set_password(password)
        user.save()
        try:
            profile = CitizenProfile.objects.create(
                user=user, full_name=name, phone=phone, id_type=id_type, id_country=country,
                id_hash=hashed, id_last4=rules.id_last4(number), id_verification=verification,
                consent_at=timezone.now(), consent_version=CONSENT_VERSION)
        except IntegrityError:
            raise ServiceError({'detail': taken}, status=409)
    send_otp(profile)
    return profile


# ---------------------------------------------------------------- one-time codes

def send_otp(profile):
    """Issue and text a fresh code. Raises ServiceError when asked too often."""
    now = timezone.now()
    latest = profile.otps.first()
    if latest and (now - latest.created_at).total_seconds() < rules.OTP_RESEND_SECONDS:
        wait = rules.OTP_RESEND_SECONDS - int((now - latest.created_at).total_seconds())
        raise ServiceError({'detail': f'Please wait {wait} seconds before asking for another code.'}, status=429)
    if profile.otps.filter(created_at__gte=now - timedelta(hours=1)).count() >= rules.OTP_MAX_SENDS_PER_HOUR:
        raise ServiceError({'detail': 'Too many codes requested. Try again in an hour.'}, status=429)

    code = rules.new_otp()
    profile.otps.filter(consumed_at__isnull=True).update(consumed_at=now)       # older codes stop working
    PhoneOtp.objects.create(
        profile=profile, code_hash=rules.otp_hash(_key(), profile.pk, code),
        expires_at=now + timedelta(seconds=rules.OTP_TTL_SECONDS))
    sms.send_sms(profile.phone, f'Ghana Security Platform: your code is {code}. It expires in 10 minutes. Never share it.')


def confirm_otp(profile, code):
    """Activate the account if the code is right. Raises ServiceError otherwise."""
    now = timezone.now()
    otp = profile.otps.filter(consumed_at__isnull=True, expires_at__gt=now).first()
    if otp is None:
        raise ServiceError({'code': 'That code has expired. Ask for a new one.'})
    if otp.attempts >= rules.OTP_MAX_ATTEMPTS:
        raise ServiceError({'code': 'Too many wrong attempts. Ask for a new code.'}, status=429)
    otp.attempts += 1
    otp.save(update_fields=['attempts'])
    if not rules.otp_matches(_key(), profile.pk, code, otp.code_hash):
        left = rules.OTP_MAX_ATTEMPTS - otp.attempts
        raise ServiceError({'code': f'Wrong code. {left} attempt(s) left.'})
    with transaction.atomic():
        otp.consumed_at = now
        otp.save(update_fields=['consumed_at'])
        profile.phone_verified_at = now
        profile.save(update_fields=['phone_verified_at'])
        profile.user.is_active = True
        profile.user.save(update_fields=['is_active'])


def close_account(profile):
    """Erase personal data and disable sign-in. Reports stay (without a reporter) as security records."""
    with transaction.atomic():
        user = profile.user
        user.is_active = False
        user.set_unusable_password()
        user.save()
        profile.full_name = 'Closed account'
        profile.phone = None
        profile.id_hash = None
        profile.id_last4 = ''
        profile.status = 'CLOSED'
        profile.save()
        profile.otps.all().delete()


# ---------------------------------------------------------------- reports

def _candidates(category):
    since = timezone.now() - timedelta(minutes=rules.SAME_EVENT_MINUTES)
    now = timezone.now()
    rows = CitizenReport.objects.filter(
        created_at__gte=since, category=category, duplicate_of__isnull=True,
        latitude__isnull=False).exclude(status='REJECTED')
    return [{'id': r.pk, 'category': r.category, 'lat': r.latitude, 'lon': r.longitude,
             'age_minutes': (now - r.created_at).total_seconds() / 60} for r in rows]


def create_report(profile, data):
    """
    Validate and store a citizen report. Returns (report, created).

    Safe to retry: a repeated `client_token` returns the report already made.
    """
    if profile.status != 'ACTIVE' or not profile.is_verified:
        raise ServiceError({'detail': 'Your account cannot send reports. Call 112 for emergencies.'}, status=403)

    token = rules.clean_text(data.get('client_token'), 40)
    if token:
        existing = CitizenReport.objects.filter(reporter=profile, client_token=token).first()
        if existing:
            return existing, False

    clean, errors = rules.validate_report(data, set(REGION_NAMES))
    if errors:
        raise ServiceError(errors)

    now = timezone.now()
    mine = CitizenReport.objects.filter(reporter=profile)
    message = rules.over_limit(mine.filter(created_at__gte=now - timedelta(hours=1)).count(),
                               mine.filter(created_at__gte=now - timedelta(days=1)).count())
    if message:
        raise ServiceError({'detail': message}, status=429)

    result = triage(clean['description'])
    if clean['latitude'] is not None:
        from core.geo_files import region_at          # real region shapes beat the nearest-centre guess
        clean['region'] = region_at(clean['latitude'], clean['longitude']) or clean['region']
    written_at = rules.clean_written_at(data.get('written_at'), now)
    same = rules.find_same_event(clean['category'], clean['latitude'], clean['longitude'], _candidates(clean['category']))

    with transaction.atomic():
        try:
            report = CitizenReport.objects.create(
                reference=_unique_reference(), reporter=profile, client_token=token,
                triage=dict({k: result[k] for k in ('incident_type', 'severity', 'confidence', 'matched_terms', 'severity_reasons', 'engine')},
                            **({'written_at': written_at} if written_at else {})),
                suggested_severity=rules.suggested_severity(clean['is_emergency'], result['severity']),
                duplicate_of_id=same, **{k: clean[k] for k in (
                    'category', 'description', 'is_emergency', 'anonymous_to_responders', 'location_source',
                    'latitude', 'longitude', 'accuracy_m', 'region', 'address_hint')})
        except IntegrityError:                      # two quick taps with the same token
            existing = CitizenReport.objects.filter(reporter=profile, client_token=token).first()
            if existing:
                return existing, False
            raise
        count = 0
        if same:
            primary = CitizenReport.objects.select_for_update().get(pk=same)
            primary.corroboration_count += 1
            primary.save(update_fields=['corroboration_count'])
            count = primary.corroboration_count
        transaction.on_commit(lambda: _alert(report, same, count))
    return report, True


def _unique_reference():
    for _ in range(10):
        ref = rules.new_reference()
        if not CitizenReport.objects.filter(reference=ref).exists():
            return ref
    raise ServiceError({'detail': 'Could not create a reference. Please try again.'}, status=503)


def _alert(report, primary_id, corroborations):
    """Live alert for responders. Carries no personal data about the reporter."""
    try:
        place = f'{REGION_NAMES.get(report.region, report.region)}'
        meta = {'reference': report.reference, 'category': report.category, 'region': report.region}
        if primary_id:
            if corroborations in (2, 4, 8):
                broadcast_alert('incident', 'warn', f'{corroborations + 1} citizens reporting the same {report.category.lower()}',
                                f'{place}. First report: see the citizen reports panel.', meta)
        elif report.is_emergency or report.suggested_severity in ('HIGH', 'CRITICAL'):
            broadcast_alert('incident', 'critical' if report.is_emergency else 'warn',
                            f'Citizen report: {report.category.lower()}' + (' (EMERGENCY)' if report.is_emergency else ''),
                            f'{place}. Reference {report.reference}.', meta)
    except Exception:
        logger.exception('Could not send citizen report alert')


# ---------------------------------------------------------------- staff actions

OPEN_STATES = ('NEW', 'ACKNOWLEDGED')


def _require_open(report):
    if report.status not in OPEN_STATES:
        raise ServiceError({'detail': f'This report is already {report.get_status_display().lower()}.'}, status=409)


def acknowledge(report, staff):
    _require_open(report)
    report.status = 'ACKNOWLEDGED'
    report.handled_by, report.handled_at = staff, timezone.now()
    report.public_note = 'Responders have seen your report.'
    report.save(update_fields=['status', 'handled_by', 'handled_at', 'public_note'])
    return report


def reject(report, staff, note):
    _require_open(report)
    note = rules.clean_text(note, 300)
    if len(note) < 5:
        raise ServiceError({'note': 'Give a short reason (shown to the citizen).'})
    report.status = 'REJECTED'
    report.public_note = note
    report.handled_by, report.handled_at = staff, timezone.now()
    report.save(update_fields=['status', 'public_note', 'handled_by', 'handled_at'])
    return report


def promote(report, staff, incident_type=None, severity=None):
    """Open a real Incident from a report."""
    _require_open(report)
    incident_type = (incident_type or report.category).upper()
    severity = (severity or report.suggested_severity or 'MEDIUM').upper()
    if incident_type not in rules.CATEGORIES:
        raise ServiceError({'incident_type': 'Unknown incident type.'})
    if severity not in ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL'):
        raise ServiceError({'severity': 'Unknown severity.'})

    where = report.address_hint or (f'{report.latitude:.5f}, {report.longitude:.5f}' if report.latitude is not None else '')
    with transaction.atomic():
        incident = Incident.objects.create(
            incident_type=incident_type, severity=severity,
            description=f'[Citizen report {report.reference}] {report.description}',
            region=report.region, location_description=(where or 'Location given by citizen')[:255],
            latitude=report.latitude, longitude=report.longitude, reported_by=staff)
        report.status = 'PROMOTED'
        report.incident = incident
        report.public_note = 'Responders have opened an incident. Thank you.'
        report.handled_by, report.handled_at = staff, timezone.now()
        report.save(update_fields=['status', 'incident', 'public_note', 'handled_by', 'handled_at'])
        report.corroborations.filter(status='NEW').update(
            status='PROMOTED', incident=incident, public_note='Responders have opened an incident. Thank you.')
    return report
