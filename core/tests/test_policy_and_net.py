"""
Pure-Python tests (no Django needed):

    python -m pytest core/tests/test_policy_and_net.py
"""

from types import SimpleNamespace

from core import policy
from core.net import mask_pin, pick_client_ip, sha256_hex


class FakeGroups:
    def __init__(self, names):
        self.names = names

    def values_list(self, field, flat=False):
        return list(self.names)


def fake_user(*roles, superuser=False, authenticated=True):
    return SimpleNamespace(
        is_authenticated=authenticated,
        is_superuser=superuser,
        groups=FakeGroups(roles),
    )


# ---- policy ---------------------------------------------------------------

def test_anonymous_has_no_role():
    assert not policy.has_any_role(fake_user(authenticated=False), policy.DASHBOARD_ROLES)
    assert not policy.has_any_role(None, policy.DASHBOARD_ROLES)


def test_superuser_always_allowed():
    assert policy.has_any_role(fake_user(superuser=True), policy.FACE_MATCH_ROLES)


def test_person_records_are_police_only():
    assert policy.has_any_role(fake_user(policy.POLICE), policy.PERSON_RECORD_ROLES)
    for role in (policy.GNFS, policy.NADMO, policy.NIA, policy.DVLA, policy.NSB, policy.OVERSIGHT):
        assert not policy.has_any_role(fake_user(role), policy.PERSON_RECORD_ROLES), role


def test_face_matching_is_restricted():
    allowed = {policy.POLICE, policy.NSB, policy.ADMIN}
    for role in policy.ALL_ROLES:
        assert policy.has_any_role(fake_user(role), policy.FACE_MATCH_ROLES) == (role in allowed), role


def test_oversight_can_read_audit_and_police_cannot():
    assert policy.has_any_role(fake_user(policy.OVERSIGHT), policy.AUDIT_READ_ROLES)
    assert not policy.has_any_role(fake_user(policy.POLICE), policy.AUDIT_READ_ROLES)


def test_every_alert_category_is_known_to_the_alert_service():
    # Keep policy and alert_service in sync without importing Django here.
    expected = {'incident', 'vehicle', 'person', 'flag_request', 'face_query', 'face_match',
                'security', 'demo', 'general'}
    assert set(policy.ALERT_CATEGORY_ROLES) == expected


def test_alert_visibility_by_role():
    gnfs = policy.alert_categories_for({policy.GNFS})
    assert 'incident' in gnfs
    assert not gnfs & {'security', 'face_match', 'face_query', 'person', 'vehicle'}

    assert policy.alert_categories_for({policy.NIA}) == set()          # nothing to receive
    assert 'security' in policy.alert_categories_for({policy.OVERSIGHT})
    assert 'face_match' in policy.alert_categories_for({policy.POLICE})
    assert policy.alert_categories_for(set(), is_superuser=True) == set(policy.ALERT_CATEGORY_ROLES)


def test_user_roles_are_cached_on_the_user():
    user = fake_user(policy.POLICE)
    assert policy.user_roles(user) == frozenset({policy.POLICE})
    user.groups = FakeGroups(['changed'])          # would be visible if not cached
    assert policy.user_roles(user) == frozenset({policy.POLICE})


# ---- client IP ------------------------------------------------------------

def test_forged_forwarded_for_is_ignored_without_trusted_proxy():
    assert pick_client_ip('10.0.0.5', '1.2.3.4', trusted_proxies=0) == '10.0.0.5'


def test_forwarded_for_uses_entry_added_by_our_proxy():
    # client forged "6.6.6.6"; our single proxy appended the real peer address
    assert pick_client_ip('10.0.0.1', '6.6.6.6, 203.0.113.9', trusted_proxies=1) == '203.0.113.9'
    assert pick_client_ip('10.0.0.1', '6.6.6.6, 203.0.113.9, 10.0.0.2', trusted_proxies=2) == '203.0.113.9'


def test_forwarded_for_falls_back_when_chain_too_short():
    assert pick_client_ip('10.0.0.1', '203.0.113.9', trusted_proxies=2) == '10.0.0.1'
    assert pick_client_ip(None, None, 0) == 'unknown'


# ---- PIN masking ----------------------------------------------------------

def test_mask_pin():
    assert mask_pin('GHA-123456789-0') == 'GHA-*****6789-0'
    assert mask_pin('') == ''
    assert mask_pin('AB') == 'AB'
    assert '123' not in mask_pin('GHA-123456789-0')


def test_sha256_is_stable():
    assert sha256_hex('GHA-123456789-0') == sha256_hex('GHA-123456789-0')
    assert len(sha256_hex('x')) == 64


def test_unit_status_is_limited_to_the_owning_agency():
    assert policy.can_update_unit_status(fake_user(policy.POLICE), 'POLICE')
    assert policy.can_update_unit_status(fake_user(policy.GNFS), 'GNFS')
    assert not policy.can_update_unit_status(fake_user(policy.GNFS), 'POLICE')
    assert not policy.can_update_unit_status(fake_user(policy.POLICE), 'GNFS')
    assert not policy.can_update_unit_status(fake_user(policy.NSB), 'POLICE')
    assert policy.can_update_unit_status(fake_user(policy.ADMIN), 'AMBULANCE')
    assert not policy.can_update_unit_status(fake_user(policy.POLICE), 'UNKNOWN')
    assert not policy.can_update_unit_status(None, 'POLICE')
