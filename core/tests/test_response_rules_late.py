from datetime import datetime, timedelta, timezone

from incidents import response_rules as r

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
FLOOR = NOW - timedelta(hours=1)


def test_honest_late_tap_is_believed_and_measured():
    when, late = r.resolve_happened_at(NOW - timedelta(minutes=20), NOW, FLOOR)
    assert when == NOW - timedelta(minutes=20) and late == 1200


def test_no_claim_or_unbelievable_claim_uses_server_time():
    for claim in (None, NOW + timedelta(minutes=5), NOW - timedelta(hours=7), FLOOR - timedelta(minutes=1)):
        assert r.resolve_happened_at(claim, NOW, FLOOR) == (NOW, 0)


def test_tiny_clock_drift_into_the_future_is_clamped_not_rejected():
    when, late = r.resolve_happened_at(NOW + timedelta(seconds=30), NOW, FLOOR)
    assert when == NOW and late == 0
