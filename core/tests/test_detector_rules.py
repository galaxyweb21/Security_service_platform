import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'tools'))
import detector_rules as dr  # noqa: E402

SQUARE = [[0.5, 0.5], [1.0, 0.5], [1.0, 1.0], [0.5, 1.0]]


def test_point_in_polygon():
    assert dr.point_in_polygon(0.75, 0.75, SQUARE)
    assert not dr.point_in_polygon(0.25, 0.25, SQUARE)
    assert not dr.point_in_polygon(0.75, 0.25, SQUARE)
    tri = [[0, 0], [1, 0], [0, 1]]
    assert dr.point_in_polygon(0.2, 0.2, tri) and not dr.point_in_polygon(0.8, 0.8, tri)


def test_config_validation():
    assert dr.clean_config({})['crowd_min'] == 6
    for bad in ({'crowd_min': 1}, {'loiter_seconds': 0}, {'restricted_zones': [[[0, 0], [1, 1]]]},
                {'restricted_zones': [[[0, 0], [2, 0], [0, 1]]]}):
        with pytest.raises(ValueError):
            dr.clean_config(bad)


def test_tracker_follows_and_forgets():
    t = dr.CentroidTracker(max_dist=0.1, max_missing_s=3)
    a = t.update([(0.5, 0.5)], 0)
    (tid,) = a
    b = t.update([(0.52, 0.5)], 1)
    assert list(b) == [tid]                              # same person, same id
    c = t.update([(0.52, 0.5), (0.9, 0.9)], 2)
    assert len(c) == 2 and tid in c                      # a newcomer gets a new id
    assert tid not in t.update([(0.9, 0.9)], 10)         # gone for >3 s: forgotten
    new = t.update([(0.52, 0.5)], 11)
    assert tid not in new                                # and a returning person is a NEW track (ids are not permanent)


def test_tracker_does_not_swap_far_apart_people():
    t = dr.CentroidTracker(max_dist=0.1)
    t.update([(0.1, 0.1), (0.9, 0.9)], 0)
    v = t.update([(0.88, 0.9), (0.12, 0.1)], 1)
    assert len(v) == 2
    assert {round(x['x'], 2) for x in v.values()} == {0.12, 0.88}


def run(engine, tracker, frames):
    out = []
    for now, pts in frames:
        out += [(now,) + d for d in engine.evaluate(tracker.update(pts, now), now)]
    return out


def test_crowd_needs_enough_people_for_long_enough():
    e, t = dr.RuleEngine({'crowd_min': 3, 'crowd_seconds': 4}), dr.CentroidTracker()
    pts = [(0.1, 0.1), (0.4, 0.4), (0.8, 0.8)]
    got = run(e, t, [(i, pts) for i in range(8)])
    kinds = [(g[0], g[1]) for g in got]
    assert kinds and kinds[0][0] == 4 and all(k == 'CROWD' for _, k in kinds)
    # two people only: never a crowd
    e2, t2 = dr.RuleEngine({'crowd_min': 3, 'crowd_seconds': 4}), dr.CentroidTracker()
    assert run(e2, t2, [(i, pts[:2]) for i in range(10)]) == []


def test_crowd_timer_resets_when_people_leave():
    e, t = dr.RuleEngine({'crowd_min': 2, 'crowd_seconds': 3}), dr.CentroidTracker()
    pts = [(0.1, 0.1), (0.8, 0.8)]
    frames = [(0, pts), (1, pts), (2, pts[:1]), (3, pts), (4, pts)]
    assert run(e, t, frames) == []                      # never 3 s in a row


def test_intrusion_only_inside_zone_and_after_delay():
    e, t = dr.RuleEngine({'restricted_zones': [SQUARE], 'intrusion_seconds': 2}), dr.CentroidTracker()
    outside = run(e, t, [(i, [(0.2, 0.2)]) for i in range(6)])
    assert outside == []
    got = run(e, t, [(10 + i, [(0.8, 0.8)]) for i in range(5)])
    assert got and got[0][0] == 12 and got[0][1] == 'INTRUSION' and got[0][3].startswith('trk-')


def test_loitering_anywhere_or_in_zone():
    e, t = dr.RuleEngine({'loiter_seconds': 10}), dr.CentroidTracker()
    got = run(e, t, [(i * 2, [(0.5, 0.5)]) for i in range(8)])
    assert got and got[0][0] == 10 and got[0][1] == 'LOITERING'
    e2, t2 = dr.RuleEngine({'loiter_seconds': 10, 'loiter_zone': SQUARE}), dr.CentroidTracker()
    assert run(e2, t2, [(i * 2, [(0.2, 0.2)]) for i in range(8)]) == []     # waiting outside the zone: fine


def test_cooldown():
    c = dr.Cooldown(30)
    assert c.allow('INTRUSION', 'trk-1', 0)
    assert not c.allow('INTRUSION', 'trk-1', 10)
    assert c.allow('INTRUSION', 'trk-2', 10)                 # a different person
    assert c.allow('INTRUSION', 'trk-1', 31)
    assert c.allow('CROWD', 'x', 0) and not c.allow('CROWD', 'y', 5)     # crowd is one alert regardless of ids


def test_nms_and_finder_run_on_blank_frame():
    import camera_detector as cd
    assert cd.nms([(0, 0, 10, 10), (1, 1, 10, 10), (50, 50, 10, 10)], [0.9, 0.8, 0.7]) == [(0, 0, 10, 10), (50, 50, 10, 10)]
    cv2 = pytest.importorskip('cv2')
    np = pytest.importorskip('numpy')
    assert cd.PeopleFinder().find(np.zeros((240, 320, 3), np.uint8)) == []
    assert cv2 is not None
