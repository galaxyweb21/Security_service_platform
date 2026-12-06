"""
Pure-Python tests for incident triage (no Django needed):

    python -m pytest incidents/tests/test_triage.py
"""

from incidents.triage import TRIAGE_VERSION, detect_region, find_duplicates, triage


def test_house_fire_in_kumasi():
    r = triage('Fire has caught the house near Kumasi, flames everywhere')
    assert r['incident_type'] == 'FIRE'
    assert r['severity'] == 'HIGH'
    assert r['region'] == 'AS' and r['region_hint'] == 'kumasi'
    assert 'fire' in r['matched_terms']
    assert r['needs_human_review'] is True and r['engine'] == TRIAGE_VERSION


def test_life_threat_cues_escalate_to_critical():
    r = triage('Armed robbers shooting at the bank in Accra')
    assert r['incident_type'] == 'CRIME'
    assert r['severity'] == 'CRITICAL'
    assert any('life-threat' in reason for reason in r['severity_reasons'])


def test_opened_fire_is_a_shooting_not_a_blaze():
    r = triage('Men opened fire at the checkpoint')
    assert r['incident_type'] == 'CRIME'
    assert 'FIRE' not in r['type_scores']


def test_negation_is_respected():
    assert triage('There is no fire, only smoke from the grill')['incident_type'] == 'FIRE'   # smoke still scores
    assert triage('no fire and no accident')['incident_type'] is None


def test_false_alarm_lowers_severity_but_never_below_low():
    base = triage('small fire at the kiosk')
    assert base['severity'] == 'MEDIUM'                       # FIRE baseline HIGH, lowered one level
    assert triage('minor suspicious person')['severity'] == 'LOW'


def test_deescalators_do_not_hide_a_life_threat():
    assert triage('minor accident but someone is not breathing')['severity'] == 'CRITICAL'


def test_pidgin_and_local_terms():
    assert triage('fire dey burn for Makola')['incident_type'] == 'FIRE'
    assert triage('accident dey happen near Tema, person don die')['severity'] == 'CRITICAL'
    assert triage('ogya reko wo market')['incident_type'] == 'FIRE'         # Twi starter term
    assert triage('wuta a kasuwa')['incident_type'] == 'FIRE'               # Hausa starter term


def test_unrecognised_text_gives_no_suggestion_instead_of_a_guess():
    r = triage('Please call me back about the meeting tomorrow')
    assert r['incident_type'] is None and r['severity'] is None
    assert r['confidence'] == 'none' and r['needs_human_review'] is True


def test_mixed_report_picks_dominant_type_with_lower_confidence():
    r = triage('Accident on the road and the car caught fire')
    assert r['incident_type'] == 'FIRE'
    assert set(r['type_scores']) >= {'FIRE', 'ACCIDENT'}


def test_empty_and_none_inputs_do_not_crash():
    assert triage('')['incident_type'] is None
    assert triage(None)['incident_type'] is None


def test_region_detection_ignores_ambiguous_words():
    assert detect_region('Fire in Tamale') == ('NR', 'tamale')
    assert detect_region('Cape Coast castle fire')[0] == 'CR'
    assert detect_region('we should go ho wa')[0] is None


def test_duplicate_reports_are_found_and_unrelated_ones_are_not():
    recent = [
        {'id': 1, 'description': 'Large fire at Makola market near the stalls', 'region': 'GA'},
        {'id': 2, 'description': 'Armed robbery on the Tema motorway', 'region': 'GA'},
    ]
    dupes = find_duplicates('Fire at Makola market stalls, big fire', recent)
    assert [d['id'] for d in dupes] == [1]
    assert dupes[0]['similarity'] >= 0.5
    assert 'description' not in dupes[0]                     # candidate text is not echoed back
    assert find_duplicates('Car crash near Kumasi', recent) == []
