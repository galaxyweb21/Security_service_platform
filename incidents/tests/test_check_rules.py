import incidents.check_rules as r


def unit(code, lat, lon, agency='POLICE', status='AVAILABLE', source='live'):
    return {'id': code, 'agency': agency, 'name': code, 'lat': lat, 'lon': lon, 'position_source': source, 'status': status}


def test_nearest_first_available_only_and_counts_skipped():
    units = [unit('FAR', 5.70, -0.10), unit('NEAR', 5.605, -0.187), unit('BUSY', 5.6037, -0.187, status='BUSY'),
             unit('OFF', 5.6037, -0.187, status='OFFLINE'), unit('FIRE', 5.605, -0.187, agency='GNFS')]
    out, skipped = r.nearest_units(5.6037, -0.1870, units, agency='POLICE')
    assert [c['code'] for c in out] == ['NEAR', 'FAR'] and skipped == 2
    assert out[0]['eta_minutes'] >= 1 and out[0]['km'] < out[1]['km']


def test_far_units_and_limit():
    units = [unit('KUM', 6.6885, -1.6244)] + [unit('U%d' % i, 5.60 + i * 0.001, -0.187) for i in range(8)]
    out, _ = r.nearest_units(5.6037, -0.1870, units)
    assert len(out) == r.NEAREST_LIMIT and all(c['code'] != 'KUM' for c in out)


def test_transitions_are_one_way_and_final_states_are_final():
    assert r.check_transition('SENT', 'EN_ROUTE') == ''
    assert r.check_transition('SENT', 'REPORTED')           # cannot skip the visit
    assert r.check_transition('REPORTED', 'CANCELLED')
    assert r.check_transition('CANCELLED', 'EN_ROUTE')
    assert r.check_transition('AT_PLACE', 'AT_PLACE')
    assert r.check_transition('AT_PLACE', 'CANCELLED') == '' and r.check_transition('X', 'Y')
    assert r.next_statuses('EN_ROUTE') == ('AT_PLACE', 'CANCELLED') and r.next_statuses('REPORTED') == ()


def test_report_needs_an_outcome_and_words():
    assert r.check_report('', 'long enough note here')
    assert r.check_report('REAL', 'short')
    assert r.check_report('REAL', '   ' * 10)
    assert r.check_report('FALSE_ALARM', 'Only a cooking fire, put out.') == ''


def test_primary_agency_follows_dispatch_rules():
    assert r.primary_agency('FIRE') == 'GNFS' and r.primary_agency('MEDICAL') == 'AMBULANCE'
    assert r.primary_agency('CRIME') == 'POLICE' and r.primary_agency('NOPE') == 'POLICE'
