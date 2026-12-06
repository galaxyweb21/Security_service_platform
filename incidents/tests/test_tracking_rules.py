from incidents import tracking_rules as tr


def test_valid_fix_and_rounding():
    c, err = tr.validate_fix({'lat': 6.688123456, 'lon': -1.623456789, 'accuracy': 12.34, 'speed': 4.2, 'heading': 90})
    assert err is None
    assert (c['lat'], c['lon'], c['accuracy'], c['speed'], c['heading']) == (6.688123, -1.623457, 12.3, 4.2, 90)


def test_optional_fields_may_be_missing_or_null():
    c, err = tr.validate_fix({'lat': 5.6, 'lon': -0.2, 'speed': None, 'heading': None})
    assert err is None and c['speed'] is None and c['heading'] is None and c['accuracy'] is None


def test_rejects_bad_input():
    assert tr.validate_fix('x')[1]
    assert tr.validate_fix({'lat': 'a', 'lon': 1})[1]
    assert tr.validate_fix({'lat': float('nan'), 'lon': 0})[1]
    assert 'outside Ghana' in tr.validate_fix({'lat': 51.5, 'lon': -0.1})[1]
    assert 'outside Ghana' in tr.validate_fix({'lat': 0, 'lon': 0})[1]
    assert 'imprecise' in tr.validate_fix({'lat': 5.6, 'lon': -0.2, 'accuracy': 900})[1]
    assert tr.validate_fix({'lat': 5.6, 'lon': -0.2, 'accuracy': -1})[1]


def test_bad_speed_and_heading_are_dropped_not_fatal():
    c, err = tr.validate_fix({'lat': 5.6, 'lon': -0.2, 'speed': -3, 'heading': 700})
    assert err is None and c['speed'] is None and c['heading'] is None


def test_movement_checks():
    a = (5.6000, -0.2000)
    assert tr.check_movement(None, a, 0) is None
    assert tr.check_movement(a, a, 1) == 'too_soon'
    near = (5.6010, -0.2000)                                    # ~111 m
    assert tr.check_movement(a, near, 10) is None
    far = (6.6000, -0.2000)                                     # ~111 km in 10 s
    assert tr.check_movement(a, far, 10) == 'jump'
    assert tr.check_movement(a, far, 3600) is None              # 111 km in an hour is fine
    assert tr.check_movement(a, (5.6030, -0.2000), 5) is None   # small hop: GPS noise is not a "jump"


def test_freshness_and_effective_position():
    assert tr.freshness(None) == 'none' and tr.freshness(30) == 'live'
    assert tr.freshness(200) == 'recent' and tr.freshness(900) == 'stale'
    station = (6.69, -1.62)
    live = (6.70, -1.63, 1000.0)
    assert tr.effective_position(station, live, 1100.0)[2:] == ('live', 100.0)
    assert tr.effective_position(station, live, 1100.0)[:2] == (6.70, -1.63)
    assert tr.effective_position(station, live, 1400.0)[2] == 'station'      # 400 s old: ignored
    assert tr.effective_position(station, None, 5.0) == (6.69, -1.62, 'station', None)


def test_trail_only_grows_when_moving_and_is_capped():
    t = tr.update_trail([], 5.6, -0.2, 1)
    assert len(t) == 1
    assert tr.update_trail(t, 5.60001, -0.2, 2) == t                  # barely moved
    t = tr.update_trail(t, 5.601, -0.2, 3)
    assert len(t) == 2
    t = []
    for i in range(100):
        t = tr.update_trail(t, 5.6 + i * 0.001, -0.2, i)
    assert len(t) == tr.TRAIL_MAX_POINTS and t[-1][2] == 99
