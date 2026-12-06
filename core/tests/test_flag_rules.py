"""
Pure-Python tests for flag approval rules (no Django needed):

    python -m pytest core/tests/test_flag_rules.py
"""

from datetime import datetime, timedelta, timezone

from core import flag_rules as r
from core import policy

NOW = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)
REASON = 'Named in warrant for armed robbery at the Makola branch'


def check(**overrides):
    args = dict(flag_type=r.PERSON_WANTED, action=r.SET, reason=REASON,
                authority_reference='CID/2026/1187', review_by=NOW + timedelta(days=30),
                now=NOW, currently_flagged=False)
    args.update(overrides)
    return r.validate_new_request(**args)


def test_a_complete_request_is_accepted():
    assert check() == []


def test_reason_and_authority_are_mandatory_for_setting():
    assert any('reason' in e for e in check(reason='wanted'))
    assert any('authority' in e for e in check(authority_reference=' '))


def test_review_date_is_required_future_and_capped_by_type():
    assert any('review date is required' in e for e in check(review_by=None))
    assert any('future' in e for e in check(review_by=NOW - timedelta(days=1)))
    assert any('at most 90' in e for e in check(review_by=NOW + timedelta(days=91)))
    assert check(flag_type=r.VEHICLE_STOLEN, review_by=NOW + timedelta(days=180)) == []
    assert any('at most 180' in e for e in
               check(flag_type=r.VEHICLE_STOLEN, review_by=NOW + timedelta(days=181)))


def test_cannot_set_an_already_set_flag_or_clear_an_unset_one():
    assert any('already set' in e for e in check(currently_flagged=True))
    assert any('nothing to clear' in e for e in check(action=r.CLEAR))
    assert check(action=r.CLEAR, currently_flagged=True, authority_reference='', review_by=None) == []


def test_clearing_still_needs_a_reason():
    assert any('reason' in e for e in check(action=r.CLEAR, currently_flagged=True, reason='ok'))


def test_unknown_types_and_actions_are_rejected_without_other_noise():
    assert len(check(flag_type='PERSON_DANGEROUS')) == 1
    assert len(check(action='DELETE')) == 1


def test_four_eyes_nobody_approves_their_own_request():
    assert r.check_decision(7, 7, r.PENDING, True, '') is not None
    assert r.check_decision(7, 8, r.PENDING, True, '') is None


def test_rejection_needs_a_stated_reason():
    assert r.check_decision(7, 8, r.PENDING, False, 'no') is not None
    assert r.check_decision(7, 8, r.PENDING, False, 'Warrant reference does not match the case file') is None


def test_decided_requests_cannot_be_decided_again():
    for status in (r.APPROVED, r.REJECTED, r.CANCELLED):
        assert 'already' in r.check_decision(7, 8, status, True, '')


def test_only_the_requester_can_withdraw_and_only_while_pending():
    assert r.check_cancel(7, 7, r.PENDING) is None
    assert r.check_cancel(7, 8, r.PENDING) is not None
    assert r.check_cancel(7, 7, r.APPROVED) is not None


def test_lapse():
    assert r.has_lapsed(NOW - timedelta(seconds=1), NOW)
    assert not r.has_lapsed(NOW + timedelta(days=1), NOW)
    assert not r.has_lapsed(None, NOW)


def test_applying_marker_is_scoped_and_restored_even_after_errors():
    assert not r.is_applying()
    with r.applying_flag():
        assert r.is_applying()
    assert not r.is_applying()
    try:
        with r.applying_flag():
            raise RuntimeError
    except RuntimeError:
        pass
    assert not r.is_applying()


def test_only_supervisors_decide_and_superusers_get_no_shortcut():
    class U:
        def __init__(self, roles, superuser=False):
            self.is_authenticated, self.is_superuser = True, superuser
            self._gsp_roles = frozenset(roles)

    assert policy.can_decide_flags(U({policy.SUPERVISOR}))
    assert not policy.can_decide_flags(U({policy.POLICE}))
    assert not policy.can_decide_flags(U({policy.ADMIN}))
    assert not policy.can_decide_flags(U(set(), superuser=True))
    assert not policy.can_decide_flags(None)
