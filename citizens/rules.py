"""
Citizen registration and reporting rules. Pure Python (no Django), unit-tested
on their own.

Identity
--------
A citizen registers with a Ghana Card (GHA-XXXXXXXXX-X) or, if they are a national
of another ECOWAS state, an ECOWAS card (issuing country + card number).

The card number is NOT verified here: there is no NIA integration. It is
self-declared, stored only as a keyed hash (so the same card cannot open two
accounts) plus the last four characters, and the account is labelled UNVERIFIED
until a real verifier is plugged in (see citizens/identity.py). What IS verified is
control of a phone number, by one-time code.

Reports
-------
A citizen report is an unverified tip. Nothing here decides that an incident is
real; dispatchers do that.
"""

import hashlib
import hmac
import math
import re
import secrets
import unicodedata

from core.places import PLACES
from core.regions import REGION_CENTROIDS
from incidents.dispatch import haversine_km, validate_point

# ---------------------------------------------------------------- identity

GHANA_CARD = 'GHA'
ID_GHANA_CARD = 'GHANA_CARD'
ID_ECOWAS_CARD = 'ECOWAS_CARD'
ID_TYPES = (ID_GHANA_CARD, ID_ECOWAS_CARD)

# Issuing states for ECOWAS cards (ISO 3166 alpha-3). Mali, Burkina Faso and Niger
# announced their withdrawal from ECOWAS in 2025; they are kept because existing cards
# remain in circulation. Edit this tuple to match current policy.
ECOWAS_COUNTRIES = {
    'BEN': 'Benin', 'BFA': 'Burkina Faso', 'CPV': 'Cabo Verde', 'CIV': "Cote d'Ivoire",
    'GMB': 'The Gambia', 'GIN': 'Guinea', 'GNB': 'Guinea-Bissau', 'LBR': 'Liberia',
    'MLI': 'Mali', 'NER': 'Niger', 'NGA': 'Nigeria', 'SEN': 'Senegal',
    'SLE': 'Sierra Leone', 'TGO': 'Togo',
}

_GHANA_CARD_RE = re.compile(r'^GHA-\d{9}-\d$')
_ECOWAS_NUMBER_RE = re.compile(r'^[A-Z0-9]{6,20}$')


def normalise_id(id_type, country, number):
    """
    (id_type, country, number) in canonical form, or raises ValueError with a
    message that is safe to show the user.
    """
    raw = (number or '').strip().upper()
    if id_type == ID_GHANA_CARD:
        compact = re.sub(r'[\s-]', '', raw)
        if re.fullmatch(r'GHA\d{10}', compact):
            raw = f'{compact[:3]}-{compact[3:12]}-{compact[12]}'
        if not _GHANA_CARD_RE.match(raw):
            raise ValueError('Ghana Card number must look like GHA-123456789-0.')
        return ID_GHANA_CARD, GHANA_CARD, raw
    if id_type == ID_ECOWAS_CARD:
        country = (country or '').strip().upper()
        if country == GHANA_CARD:
            raise ValueError('Ghanaian citizens register with their Ghana Card.')
        if country not in ECOWAS_COUNTRIES:
            raise ValueError('Choose the country that issued your ECOWAS card.')
        compact = re.sub(r'[\s-]', '', raw)
        if not _ECOWAS_NUMBER_RE.match(compact):
            raise ValueError('ECOWAS card number must be 6 to 20 letters and digits.')
        return ID_ECOWAS_CARD, country, compact
    raise ValueError('Choose Ghana Card or ECOWAS card.')


def id_hash(key, id_type, country, number):
    """Keyed hash of a canonical ID. Same card => same hash, but not reversible without the key."""
    message = f'{id_type}|{country}|{number}'.encode('utf-8')
    return hmac.new(key.encode('utf-8'), message, hashlib.sha256).hexdigest()


def id_last4(number):
    return number[-4:]


def mask_id_display(id_type, last4):
    return ('GHA-*****' if id_type == ID_GHANA_CARD else '********') + last4


# ---------------------------------------------------------------- phone

def normalise_phone(raw):
    """
    E.164 phone number. Ghana numbers may be given as 024..., 24..., 233... or +233...;
    other ECOWAS numbers must start with + and the country code.
    Raises ValueError if it cannot be a real number.
    """
    text = re.sub(r'[\s().-]', '', (raw or '').strip())
    if not text:
        raise ValueError('Enter your mobile number.')
    if text.startswith('+'):
        digits = text[1:]
    elif text.startswith('00'):
        digits = text[2:]
    elif text.startswith('233'):
        digits = text
    elif text.startswith('0') and len(text) == 10:
        digits = '233' + text[1:]
    elif len(text) == 9 and text[0] in '25':
        digits = '233' + text
    else:
        raise ValueError('Enter a mobile number like 024 123 4567, or +country code for a foreign number.')
    if not digits.isdigit():
        raise ValueError('Phone number may contain digits only.')
    if digits.startswith('233'):
        if len(digits) != 12 or digits[3] not in '25':
            raise ValueError('That does not look like a Ghana mobile number.')
    elif not 8 <= len(digits) <= 15 or digits[0] == '0':
        raise ValueError('That does not look like a valid international number.')
    return '+' + digits


# ---------------------------------------------------------------- name and password

_NAME_OK = re.compile(r"^[^\W\d_](?:[^\W\d_]|[ .'-]){1,119}$", re.UNICODE)


def clean_name(raw):
    name = unicodedata.normalize('NFC', re.sub(r'\s+', ' ', (raw or '').strip()))
    if not _NAME_OK.match(name):
        raise ValueError('Enter your full name (letters, spaces, . - and apostrophes only).')
    return name


# ---------------------------------------------------------------- one-time codes

OTP_DIGITS = 6
OTP_TTL_SECONDS = 600
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_SECONDS = 60
OTP_MAX_SENDS_PER_HOUR = 5


def new_otp():
    return f'{secrets.randbelow(10 ** OTP_DIGITS):0{OTP_DIGITS}d}'


def otp_hash(key, profile_id, code):
    return hmac.new(key.encode('utf-8'), f'otp|{profile_id}|{code}'.encode('utf-8'), hashlib.sha256).hexdigest()


def otp_matches(key, profile_id, code, stored_hash):
    code = re.sub(r'\D', '', code or '')
    return hmac.compare_digest(otp_hash(key, profile_id, code), stored_hash)


# ---------------------------------------------------------------- reports

CATEGORIES = ('CRIME', 'FIRE', 'ACCIDENT', 'MEDICAL', 'SUSPICIOUS')
SOURCE_GPS, SOURCE_PIN, SOURCE_ADDRESS = 'GPS', 'PIN', 'ADDRESS'
SOURCES = (SOURCE_GPS, SOURCE_PIN, SOURCE_ADDRESS)

DESCRIPTION_MIN, DESCRIPTION_MAX = 10, 1000
MAX_GPS_ACCURACY_M = 5000

REPORTS_PER_HOUR = 5
REPORTS_PER_DAY = 20

# Same event if same category, this close and this recent.
SAME_EVENT_KM = 0.3
SAME_EVENT_MINUTES = 45

_CONTROL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f]')

ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'      # no 0/O/1/I


def new_reference():
    return 'GSP-' + ''.join(secrets.choice(ALPHABET) for _ in range(8))


def clean_text(raw, limit):
    text = _CONTROL.sub('', unicodedata.normalize('NFC', raw or ''))
    return re.sub(r'[ \t]+', ' ', text).strip()[:limit]


def accuracy_label(accuracy_m):
    """How much to trust a position: precise / approximate / rough / unknown."""
    if accuracy_m is None:
        return 'unknown'
    if accuracy_m <= 50:
        return 'precise'
    if accuracy_m <= 500:
        return 'approximate'
    return 'rough'


def validate_report(data, valid_regions):
    """
    Check a report payload. Returns (clean, errors); `errors` maps field -> message.

    A report needs a category, a description and a location. The location is one of:
      GPS      coordinates from the phone, with an accuracy in metres
      PIN      a spot the citizen placed on the map
      ADDRESS  no coordinates: a region and a written landmark
    """
    errors, clean = {}, {}

    category = (data.get('category') or '').upper()
    if category not in CATEGORIES:
        errors['category'] = 'Choose what kind of incident this is.'
    clean['category'] = category

    description = clean_text(data.get('description'), DESCRIPTION_MAX + 1)
    if len(description) < DESCRIPTION_MIN:
        errors['description'] = f'Describe what is happening (at least {DESCRIPTION_MIN} characters).'
    elif len(description) > DESCRIPTION_MAX:
        errors['description'] = f'Keep the description under {DESCRIPTION_MAX} characters.'
    clean['description'] = description

    clean['is_emergency'] = bool(data.get('is_emergency'))
    clean['anonymous_to_responders'] = bool(data.get('anonymous_to_responders'))
    clean['address_hint'] = clean_text(data.get('address_hint'), 200)

    source = (data.get('location_source') or '').upper()
    if source not in SOURCES:
        errors['location'] = 'Share your location, drop a pin on the map, or describe the place.'
        source = None
    clean['location_source'] = source
    clean['latitude'] = clean['longitude'] = clean['accuracy_m'] = None
    clean['region'] = (data.get('region') or '').upper()

    if source in (SOURCE_GPS, SOURCE_PIN):
        try:
            clean['latitude'], clean['longitude'] = validate_point(data.get('latitude'), data.get('longitude'))
        except ValueError as exc:
            errors['location'] = str(exc)
        else:
            clean['region'] = nearest_region(clean['latitude'], clean['longitude'])
        accuracy = data.get('accuracy_m')
        if accuracy not in (None, ''):
            try:
                accuracy = float(accuracy)
                if not math.isfinite(accuracy) or accuracy < 0:
                    raise ValueError
            except (TypeError, ValueError):
                errors['accuracy_m'] = 'Location accuracy must be a number of metres.'
            else:
                clean['accuracy_m'] = round(accuracy, 1)
                if source == SOURCE_GPS and accuracy > MAX_GPS_ACCURACY_M:
                    errors['location'] = 'Your location is too imprecise. Drop a pin on the map instead.'
        elif source == SOURCE_GPS:
            errors['accuracy_m'] = 'GPS locations must include their accuracy.'
    elif source == SOURCE_ADDRESS:
        if clean['region'] not in valid_regions:
            errors['region'] = 'Choose the region.'
        if len(clean['address_hint']) < 3:
            errors['address_hint'] = 'Name the town, area or a nearby landmark.'
    return clean, errors


# ---------------------------------------------------------------- places and duplicates

def nearest_region(lat, lon):
    """Region whose centre is closest. Approximate near borders; dispatchers can correct it."""
    return min(REGION_CENTROIDS, key=lambda code: haversine_km(lat, lon, *REGION_CENTROIDS[code]))


def nearest_place(lat, lon, max_km=25):
    """(name, km) of the closest known town within max_km, else (None, None)."""
    best = min(PLACES, key=lambda p: haversine_km(lat, lon, p[1], p[2]))
    km = haversine_km(lat, lon, best[1], best[2])
    return (best[0], round(km, 1)) if km <= max_km else (None, None)


def over_limit(last_hour, last_day, per_hour=REPORTS_PER_HOUR, per_day=REPORTS_PER_DAY):
    """Message if a citizen has sent too many reports, else None."""
    if last_hour >= per_hour:
        return f'You have sent {per_hour} reports in the last hour. Call 112 if this is an emergency.'
    if last_day >= per_day:
        return f'You have reached the limit of {per_day} reports in 24 hours. Call 112 if this is an emergency.'
    return None


def find_same_event(category, lat, lon, candidates, max_km=SAME_EVENT_KM, max_minutes=SAME_EVENT_MINUTES):
    """
    The existing report this one most likely repeats, or None.

    `candidates`: dicts with id, category, lat, lon, age_minutes. Needs coordinates on
    both sides; an address-only report is never merged automatically.
    """
    if lat is None or lon is None:
        return None
    best = None
    for c in candidates:
        if c['category'] != category or c.get('lat') is None or c['age_minutes'] > max_minutes:
            continue
        km = haversine_km(lat, lon, c['lat'], c['lon'])
        if km <= max_km and (best is None or km < best[0]):
            best = (km, c['id'])
    return best[1] if best else None


def suggested_severity(is_emergency, triage_severity):
    """Starting severity for dispatchers to confirm: never below HIGH when the citizen says emergency."""
    order = ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')
    base = triage_severity if triage_severity in order else 'MEDIUM'
    if is_emergency and order.index(base) < order.index('HIGH'):
        return 'HIGH'
    return base


def clean_written_at(value, now, max_age_hours=48, late_after_minutes=2):
    """
    A report written on the phone while offline carries the time it was written. Returns that time as ISO text when it is
    believable and the report is really late, otherwise None. Never trusted for anything but showing responders "written
    earlier": a phone clock can be wrong, so only the last 48 hours are accepted and the future is refused.
    """
    from datetime import datetime, timedelta, timezone as tz
    text = str(value or '').strip()[:40]
    if not text:
        return None
    try:
        when = datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=tz.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz.utc)
    age = now - when
    if age < timedelta(0) or age > timedelta(hours=max_age_hours) or age < timedelta(minutes=late_after_minutes):
        return None
    return when.astimezone(tz.utc).isoformat()
