from incidents import camera_setup_rules as r

GOOD = {'code': 'cam-acc-0012', 'name': 'Circle north', 'region': 'GA', 'lat': 5.57, 'lon': -0.21,
        'view_url': 'http://192.168.1.20:8081/stream', 'view_mode': 'mjpeg'}


def test_good_camera_is_cleaned():
    clean, err = r.validate_new(GOOD)
    assert not err and clean['code'] == 'CAM-ACC-0012' and clean['lat'] == 5.57


def test_each_bad_field_is_named():
    for field, bad, key in [('code', 'x', 'code'), ('name', 'ab', 'name'), ('region', 'ZZ', 'region'),
                            ('lat', 60, 'lat'), ('lat', 'abc', 'lat'), ('view_url', 'rtsp://cam/stream', 'view_url'),
                            ('view_url', 'http://user:pw@host/s', 'view_url'), ('view_mode', 'flash', 'view_mode')]:
        data = dict(GOOD, **{field: bad})
        clean, err = r.validate_new(data)
        assert clean is None and key in err, (field, bad)


def test_duplicate_code_and_non_dict():
    assert 'code' in r.validate_new(GOOD, existing_codes={'CAM-ACC-0012'})[1]
    assert r.validate_new('nope')[0] is None


def test_view_url_is_optional():
    clean, err = r.validate_new(dict(GOOD, view_url=''))
    assert not err and clean['view_url'] == ''
