import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'tools'))
import camera_laptop_demo as demo  # noqa: E402


def test_no_motion_means_no_detection():
    a = np.zeros((50, 50), np.uint8)
    assert demo.motion_fraction(a, a.copy()) == 0.0
    assert demo.motion_confidence(0.0) == 0.0 and demo.motion_confidence(0.01) == 0.0


def test_more_movement_means_higher_confidence_capped():
    a = np.zeros((10, 10), np.uint8)
    b = a.copy()
    b[:5, :] = 255
    f = demo.motion_fraction(a, b)
    assert f == 0.5
    assert 0.5 < demo.motion_confidence(0.05) < demo.motion_confidence(0.2) <= 0.95
    assert demo.motion_confidence(1.0) == 0.95


def test_every_demo_key_is_a_real_kind():
    from incidents.camera_rules import KINDS
    assert set(demo.KEYS.values()) <= set(KINDS)


def test_unit_simulator_path():
    import unit_simulator as sim
    pts = sim.steps((6.0, -1.0), (6.1, -1.0), 60, 6)
    assert pts[0] == (6.0, -1.0) and pts[-1] == (6.1, -1.0)
    assert len(pts) > 10
    gaps = [abs(b[0] - a[0]) for a, b in zip(pts, pts[1:])]
    assert max(gaps) - min(gaps) < 1e-9                     # even spacing
    assert sim.steps((6.0, -1.0), (6.0, -1.0), 60, 6) == [(6.0, -1.0), (6.0, -1.0)]
