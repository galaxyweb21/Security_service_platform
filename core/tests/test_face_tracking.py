import random
from datetime import datetime, timedelta, timezone

from core import face_tracking as ft

T0 = datetime(2026, 12, 6, 14, 0, tzinfo=timezone.utc)


def face(seed):
    rng = random.Random(seed)
    return [rng.uniform(0, 1) for _ in range(128)]


def test_same_face_with_noise_scores_high_and_other_faces_low():
    a = face(1)
    assert ft.similarity(a, ft.demo_noisy(a, 7)) > 0.97
    assert abs(ft.similarity(a, face(2))) < 0.4
    assert ft.similarity(a, [1.0]) == 0.0 and ft.similarity(None, a) == 0.0 and ft.similarity([1, 1, 1], [2, 2, 2]) == 0.0


def test_candidates_are_ranked_limited_and_wording_bands_are_set():
    probe = face(10)
    registry = [{'id': i, 'embedding': face(i + 100)} for i in range(50)] + [{'id': 999, 'embedding': ft.demo_noisy(probe, 3)}]
    out = ft.rank_candidates(probe, registry)
    assert out[0]['id'] == 999 and out[0]['band'] == 'strong' and len(out) <= ft.MAX_CANDIDATES
    assert all(c['score'] >= ft.MIN_SCORE for c in out)
    assert ft.rank_candidates(probe, [{'id': 1, 'embedding': face(5)}]) == []


def test_embedding_validation():
    assert ft.valid_embedding(face(1))
    for bad in (None, [], face(1)[:127], face(1) + [0.5], ['x'] * 128, [float('nan')] * 128, [True] * 128, [1e9] * 128, 'abc'):
        assert not ft.valid_embedding(bad)


def sight(i, cam, minutes, lat, lon, emb):
    return {'id': i, 'camera': cam, 'name': cam, 'lat': lat, 'lon': lon, 'at': T0 + timedelta(minutes=minutes), 'embedding': emb}


def test_track_follows_only_the_confirmed_face_in_time_order_inside_the_window():
    me, other = face(1), face(2)
    rows = [sight(1, 'B', 10, 5.60, -0.19, ft.demo_noisy(me, 1)), sight(2, 'A', 2, 5.61, -0.20, ft.demo_noisy(me, 2)),
            sight(3, 'C', 5, 5.60, -0.20, other), sight(4, 'D', 200, 5.60, -0.19, ft.demo_noisy(me, 4))]
    pts, s = ft.build_track(me, rows, T0, T0 + timedelta(hours=1))
    assert [p['camera'] for p in pts] == ['A', 'B'] and s['points'] == 2 and s['cameras'] == 2 and s['implausible'] == 0
    assert pts[0]['km_from_previous'] is None and pts[1]['km_from_previous'] > 0


def test_impossible_jump_between_cameras_is_marked():
    me = face(1)
    far = sight(2, 'FAR', 1, 6.69, -1.62, ft.demo_noisy(me, 2))              # Kumasi, about 200 km from Accra, one minute later
    near = sight(1, 'NEAR', 0, 5.60, -0.19, ft.demo_noisy(me, 1))
    pts, s = ft.build_track(me, [near, far], T0 - timedelta(minutes=1), T0 + timedelta(hours=1))
    assert pts[1]['implausible'] is True and s['implausible'] == 1


def test_a_case_needs_a_reference_a_reason_and_a_real_comparison_by_a_person():
    assert ft.check_case_text('CR-1', 'x' * 30)
    assert ft.check_case_text('CR-2026-17', 'short')
    assert ft.check_case_text('CR-2026-17', 'armed robbery at the Makola market, 5 Dec') == ''
    assert ft.check_confirmation('x' * 30, True, False) and ft.check_confirmation('short', True, True)
    assert ft.check_confirmation('Same scar and ear shape in both images.', True, True) == ''
