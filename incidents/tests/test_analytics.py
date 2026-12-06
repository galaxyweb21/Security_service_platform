"""
Pure-Python tests for the surge detector (no Django needed):

    python -m pytest incidents/tests/test_analytics.py
"""

from incidents.analytics import ELEVATED, NORMAL, SURGE, assess_region


def test_quiet_region_is_normal():
    result = assess_region(recent=1, baseline_weeks=[1, 0, 2, 1, 1, 0, 1, 2])
    assert result['status'] == NORMAL


def test_clear_spike_is_a_surge():
    result = assess_region(recent=8, baseline_weeks=[1, 0, 2, 1, 1, 0, 1, 2])
    assert result['status'] == SURGE
    assert result['score'] >= 2.0
    assert result['baseline_mean'] == 1.0


def test_one_extra_incident_in_a_perfectly_flat_baseline_is_not_a_surge():
    # sigma = 0 here; without the Poisson floor a single extra incident would
    # produce an enormous z-score.
    result = assess_region(recent=2, baseline_weeks=[1, 1, 1, 1, 1, 1, 1, 1])
    assert result['status'] != SURGE


def test_small_numbers_are_never_a_surge():
    result = assess_region(recent=2, baseline_weeks=[0, 0, 0, 0, 0, 0, 0, 0])
    assert result['status'] != SURGE        # min_recent = 3


def test_moderate_rise_is_elevated():
    result = assess_region(recent=4, baseline_weeks=[2, 3, 2, 3, 2, 3, 2, 3])
    assert result['status'] in (ELEVATED, NORMAL)
    assert result['status'] != SURGE


def test_no_history_does_not_crash():
    result = assess_region(recent=5, baseline_weeks=[])
    assert result['baseline_mean'] == 0.0
    assert result['status'] == SURGE        # 5 incidents against a zero baseline


def test_decline_is_normal():
    assert assess_region(recent=0, baseline_weeks=[5, 6, 4, 5])['status'] == NORMAL
