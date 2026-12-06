from incidents import camera_rules as r

NOW = 1_800_000_000.0


def ok(**over):
    d = {'kind': 'FIRE_SMOKE', 'confidence': 0.8}
    d.update(over)
    return r.validate_detection(d, NOW, NOW - 5)


def test_valid_detection():
    c, err = ok(track_id='veh-77', snapshot_ref='https://cams.example/clip/1')
    assert err is None and c['kind'] == 'FIRE_SMOKE' and c['track_id'] == 'veh-77'
    assert c['snapshot_ref'].startswith('https://') and c['below_threshold'] is False


def test_low_confidence_flagged_not_rejected():
    c, err = ok(confidence=0.3)
    assert err is None and c['below_threshold'] is True


def test_rejects_bad_input():
    assert r.validate_detection('x', NOW, NOW)[1]
    assert 'Unknown kind' in r.validate_detection({'kind': 'ROBBERY', 'confidence': .9}, NOW, NOW)[1]
    assert r.validate_detection({'kind': 'CROWD', 'confidence': 'high'}, NOW, NOW)[1]
    assert r.validate_detection({'kind': 'CROWD', 'confidence': 1.5}, NOW, NOW)[1]
    assert r.validate_detection({'kind': 'CROWD', 'confidence': .9}, NOW, None)[1]


def test_clock_limits():
    d = {'kind': 'CROWD', 'confidence': .9}
    assert 'future' in r.validate_detection(d, NOW, NOW + 600)[1]
    assert 'old' in r.validate_detection(d, NOW, NOW - 3600)[1]
    assert r.validate_detection(d, NOW, NOW + 30)[1] is None


def test_track_and_snapshot_sanitised():
    assert r.clean_track_id('abc<script>') == ''
    assert r.clean_track_id('cam3:trk_9') == 'cam3:trk_9'
    assert r.clean_snapshot_ref('javascript:alert(1)') == ''
    assert r.clean_snapshot_ref('ftp://x/y') == ''
    assert r.clean_snapshot_ref('http://10.0.0.5/clip') == 'http://10.0.0.5/clip'


def test_keys():
    k = r.new_key()
    h = r.hash_key(k)
    assert k.startswith('gsp_cam_') and k not in h
    assert r.key_matches(k, h)
    assert not r.key_matches(k + 'x', h) and not r.key_matches('', h) and not r.key_matches(k, '')
    assert not r.key_matches('wrong', h)
    assert r.new_key() != k


def test_every_kind_maps_to_a_real_incident_type():
    types = {'CRIME', 'FIRE', 'ACCIDENT', 'MEDICAL', 'SUSPICIOUS'}
    for kind, (_, itype, sev) in r.KINDS.items():
        assert itype in types and sev in {'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'}
    assert r.caution('WEAPON_SUSPECTED') and not r.caution('FIRE_SMOKE')


def test_description_names_the_human_reviewer():
    d = r.description('COLLISION', 'Circle Camera 2', 0.876, 'officer1')
    assert 'officer1' in d and '88%' in d and 'confirmed' in d


def test_view_url_rules():
    assert r.clean_view_url('http://192.168.1.20:8081/stream') == 'http://192.168.1.20:8081/stream'
    assert r.clean_view_url('https://cams.example/live.mjpg?c=1') .startswith('https://')
    assert r.clean_view_url('rtsp://cam/stream') == ''                  # browsers cannot play RTSP
    assert r.clean_view_url('http://admin:secret@192.168.1.20/s') == ''   # no credentials inside the address
    assert r.clean_view_url('javascript:alert(1)') == '' and r.clean_view_url('') == ''
