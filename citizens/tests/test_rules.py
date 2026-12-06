"""
Pure-Python tests for citizen registration and reporting rules (no Django needed):

    python -m pytest citizens/tests/test_rules.py
"""

import pytest

from citizens import rules as r

REGIONS = {'GA', 'AS', 'NR'}


# ---- identity -------------------------------------------------------------

@pytest.mark.parametrize('raw', ['GHA-123456789-0', 'gha-123456789-0', 'GHA1234567890', ' GHA 123456789 0 '])
def test_ghana_card_formats_are_normalised(raw):
    assert r.normalise_id(r.ID_GHANA_CARD, '', raw) == (r.ID_GHANA_CARD, 'GHA', 'GHA-123456789-0')


@pytest.mark.parametrize('raw', ['', 'GHA-12345678-0', 'GHA-1234567890-0', 'NGA-123456789-0', 'GHA-12345678A-0'])
def test_bad_ghana_cards_are_rejected(raw):
    with pytest.raises(ValueError):
        r.normalise_id(r.ID_GHANA_CARD, '', raw)


def test_ecowas_card_needs_a_foreign_issuing_country():
    assert r.normalise_id(r.ID_ECOWAS_CARD, 'ngA', 'ab-12 34567') == (r.ID_ECOWAS_CARD, 'NGA', 'AB1234567')
    for country in ('GHA', 'USA', ''):
        with pytest.raises(ValueError):
            r.normalise_id(r.ID_ECOWAS_CARD, country, 'AB1234567')
    with pytest.raises(ValueError):
        r.normalise_id(r.ID_ECOWAS_CARD, 'NGA', '123')
    with pytest.raises(ValueError):
        r.normalise_id('PASSPORT', 'NGA', 'AB1234567')


def test_id_hash_is_stable_keyed_and_card_specific():
    a = r.id_hash('k1', 'GHANA_CARD', 'GHA', 'GHA-123456789-0')
    assert a == r.id_hash('k1', 'GHANA_CARD', 'GHA', 'GHA-123456789-0')
    assert a != r.id_hash('k2', 'GHANA_CARD', 'GHA', 'GHA-123456789-0')
    assert a != r.id_hash('k1', 'GHANA_CARD', 'GHA', 'GHA-123456789-1')
    assert 'GHA-123456789' not in a


def test_masked_display_never_shows_the_full_number():
    assert r.mask_id_display('GHANA_CARD', '89-0') == 'GHA-*****89-0'
    assert r.id_last4('GHA-123456789-0') == '89-0'


# ---- phone ----------------------------------------------------------------

@pytest.mark.parametrize('raw,expected', [
    ('024 123 4567', '+233241234567'), ('0241234567', '+233241234567'), ('241234567', '+233241234567'),
    ('+233 24 123 4567', '+233241234567'), ('233241234567', '+233241234567'), ('00233241234567', '+233241234567'),
    ('+234 803 123 4567', '+2348031234567'),
])
def test_phone_numbers_are_normalised(raw, expected):
    assert r.normalise_phone(raw) == expected


@pytest.mark.parametrize('raw', ['', '123', '0141234567', '+233141234567', '+0123456789', 'abc', '024123456'])
def test_bad_phone_numbers_are_rejected(raw):
    with pytest.raises(ValueError):
        r.normalise_phone(raw)


# ---- name -----------------------------------------------------------------

def test_names():
    assert r.clean_name("  Ama   Owusu-O'Neil ") == "Ama Owusu-O'Neil"
    assert r.clean_name('Kwame Nkrumah Jr.') == 'Kwame Nkrumah Jr.'
    for bad in ('', 'A', '12345', 'Bob<script>', '<b>x</b>'):
        with pytest.raises(ValueError):
            r.clean_name(bad)


# ---- one-time codes ---------------------------------------------------------

def test_otp_is_six_digits_and_only_the_right_code_matches():
    code = r.new_otp()
    assert len(code) == 6 and code.isdigit()
    stored = r.otp_hash('k', 7, code)
    assert r.otp_matches('k', 7, code, stored)
    assert r.otp_matches('k', 7, ' ' + code[:3] + '-' + code[3:], stored)       # spaces/hyphens tolerated
    wrong = '000000' if code != '000000' else '000001'
    assert not r.otp_matches('k', 7, wrong, stored)
    assert not r.otp_matches('k', 8, code, stored)                              # bound to the profile
    assert not r.otp_matches('other', 7, code, stored)


# ---- reports --------------------------------------------------------------

def good(**over):
    data = {'category': 'fire', 'description': 'Market stall is on fire near the taxi rank',
            'location_source': 'PIN', 'latitude': 6.69, 'longitude': -1.62}
    data.update(over)
    return data


def test_a_valid_pinned_report():
    clean, errors = r.validate_report(good(), REGIONS)
    assert not errors
    assert clean['category'] == 'FIRE'
    assert clean['region'] == 'AS'                                                       # derived from the pin
    assert clean['latitude'] == 6.69


def test_gps_report_needs_accuracy_and_rejects_poor_fixes():
    _, errors = r.validate_report(good(location_source='GPS'), REGIONS)
    assert 'accuracy_m' in errors
    _, errors = r.validate_report(good(location_source='GPS', accuracy_m=12000), REGIONS)
    assert 'location' in errors
    clean, errors = r.validate_report(good(location_source='GPS', accuracy_m=18.46), REGIONS)
    assert not errors and clean['accuracy_m'] == 18.5


@pytest.mark.parametrize('lat,lon', [(51.5, -0.12), (0, 0), ('x', 1), (None, None), (float('nan'), 0)])
def test_locations_outside_ghana_or_garbage_are_rejected(lat, lon):
    _, errors = r.validate_report(good(latitude=lat, longitude=lon), REGIONS)
    assert 'location' in errors


def test_address_only_report_needs_region_and_landmark():
    data = good(location_source='ADDRESS', region='NR', address_hint='Near Tamale Central Mosque')
    data.pop('latitude'), data.pop('longitude')
    clean, errors = r.validate_report(data, REGIONS)
    assert not errors and clean['latitude'] is None and clean['region'] == 'NR'
    _, errors = r.validate_report({**data, 'region': 'ZZ'}, REGIONS)
    assert 'region' in errors
    _, errors = r.validate_report({**data, 'address_hint': 'x'}, REGIONS)
    assert 'address_hint' in errors


def test_missing_category_short_text_and_no_location_are_all_reported():
    _, errors = r.validate_report({'description': 'help'}, REGIONS)
    assert {'category', 'description', 'location'} <= set(errors)


def test_text_is_cleaned_and_capped():
    clean, _ = r.validate_report(good(description='Fire!\x00\x07   at  the   market ' + 'x' * 2000), REGIONS)
    assert '\x00' not in clean['description'] and '  ' not in clean['description'][:30]
    _, errors = r.validate_report(good(description='y' * 1001), REGIONS)
    assert 'description' in errors


def test_reference_codes_are_unambiguous_and_unique_enough():
    refs = {r.new_reference() for _ in range(500)}
    assert len(refs) == 500
    assert all(ref.startswith('GSP-') and len(ref) == 12 for ref in refs)
    assert not any(ch in ref[4:] for ref in refs for ch in '01OI')


def test_accuracy_labels():
    assert [r.accuracy_label(x) for x in (None, 10, 50, 300, 900)] == ['unknown', 'precise', 'precise', 'approximate', 'rough']


def test_rate_limits():
    assert r.over_limit(0, 0) is None
    assert 'last hour' in r.over_limit(5, 5)
    assert '24 hours' in r.over_limit(1, 20)


def test_same_event_needs_same_category_close_and_recent():
    near = {'id': 1, 'category': 'FIRE', 'lat': 6.6890, 'lon': -1.6240, 'age_minutes': 10}
    assert r.find_same_event('FIRE', 6.6885, -1.6244, [near]) == 1
    assert r.find_same_event('CRIME', 6.6885, -1.6244, [near]) is None             # other category
    assert r.find_same_event('FIRE', 6.80, -1.62, [near]) is None                  # too far
    assert r.find_same_event('FIRE', 6.6885, -1.6244, [{**near, 'age_minutes': 90}]) is None   # too old
    assert r.find_same_event('FIRE', None, None, [near]) is None                   # no coordinates
    closer = {'id': 2, 'category': 'FIRE', 'lat': 6.68851, 'lon': -1.62441, 'age_minutes': 5}
    assert r.find_same_event('FIRE', 6.6885, -1.6244, [near, closer]) == 2


def test_nearest_region_and_place():
    assert r.nearest_region(6.6885, -1.6244) == 'AS'
    assert r.nearest_region(5.6037, -0.1870) == 'GA'
    assert r.nearest_place(6.69, -1.62)[0] == 'Kumasi'
    assert r.nearest_place(6.69, -1.62, max_km=0.1) == (None, None)                 # nothing that close


def test_emergency_never_starts_below_high():
    assert r.suggested_severity(True, 'LOW') == 'HIGH'
    assert r.suggested_severity(True, 'CRITICAL') == 'CRITICAL'
    assert r.suggested_severity(False, None) == 'MEDIUM'
    assert r.suggested_severity(False, 'LOW') == 'LOW'


def test_written_at_only_accepted_when_late_recent_and_not_future():
    from datetime import datetime, timedelta, timezone
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    iso = lambda d: (now - d).isoformat()
    assert r.clean_written_at(iso(timedelta(minutes=30)), now) is not None
    assert r.clean_written_at(iso(timedelta(seconds=30)), now) is None           # not really late
    assert r.clean_written_at(iso(timedelta(hours=60)), now) is None            # too old to trust
    assert r.clean_written_at((now + timedelta(hours=1)).isoformat(), now) is None
    assert r.clean_written_at('garbage', now) is None and r.clean_written_at(None, now) is None
    assert r.clean_written_at('2026-12-05T11:00:00Z', now) is not None
