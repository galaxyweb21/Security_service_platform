"""
Tests for the face service maths (needs OpenCV + NumPy, not Django):

    python -m pytest core/tests/test_face_scoring.py

Detection tests inject a stub cascade, so they do not depend on the Haar data
files shipped with a particular OpenCV build.

The headline test reproduces the bug in the original scoring: with plain
cosine similarity every unrelated image matched every synthetic person.
"""

import random

import cv2
import numpy as np

from core.face_recognition_service import FaceDetectionService, get_face_service


def synthetic_embedding(seed):
    """Same recipe as identities.models.generate_synthetic_embedding."""
    rng = random.Random(seed)
    return [rng.uniform(0.0, 1.0) for _ in range(128)]


def png_bytes(image):
    ok, buffer = cv2.imencode('.png', image)
    assert ok
    return buffer.tobytes()


def raw_cosine(a, b):
    a, b = np.asarray(a), np.asarray(b)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))


class NoFaces:
    """Stub cascade that never finds a face."""

    def detectMultiScale(self, gray, *args, **kwargs):
        return ()


SERVICE = get_face_service()
BLANK_SERVICE = FaceDetectionService(cascade=NoFaces())
DATABASE = [
    {'id': i, 'embedding': synthetic_embedding(f'person-{i}-embedding'), 'label': f'P{i}', 'extra': {}}
    for i in range(200)
]


def unrelated_queries():
    rng = np.random.default_rng(0)
    for mean in (0.25, 0.4, 0.55, 0.7):
        for spread in (0.1, 0.2):
            for _ in range(10):
                yield np.clip(rng.normal(mean, spread, 128), 0, 1).tolist()


def test_original_scoring_matched_everyone():
    """Documents the bug: raw cosine on non-negative vectors is always high."""
    queries = list(unrelated_queries())
    hits = [sum(raw_cosine(q, rec['embedding']) >= 0.60 for rec in DATABASE) for q in queries]
    # Every unrelated query matched (nearly) the whole database: at least 95% of it.
    assert min(hits) >= 0.95 * len(DATABASE)


def test_new_scoring_matches_nobody_unrelated():
    for query in unrelated_queries():
        assert SERVICE.match_against_database(query, DATABASE, threshold=0.60) == []


def test_new_scoring_still_finds_the_same_face_under_lighting_change():
    rng = np.random.default_rng(1)
    original = np.asarray(DATABASE[7]['embedding'])
    probe = np.clip(original * 0.8 + 0.1 + rng.normal(0, 0.05, 128), 0, 1).tolist()

    results = SERVICE.match_against_database(probe, DATABASE, threshold=0.60)

    assert results, 'the true match was lost'
    assert results[0]['id'] == 7
    assert results[0]['similarity'] > 0.9
    assert len(results) == 1


def test_results_are_sorted_best_first():
    base = np.asarray(DATABASE[3]['embedding'])
    near = (base + np.random.default_rng(2).normal(0, 0.15, 128)).tolist()
    db = [
        {'id': 'exact', 'embedding': base.tolist(), 'label': '', 'extra': {}},
        {'id': 'near', 'embedding': near, 'label': '', 'extra': {}},
    ]
    results = SERVICE.match_against_database(base.tolist(), db, threshold=0.0)
    assert [r['id'] for r in results] == ['exact', 'near']


def test_degenerate_inputs_score_zero_not_crash():
    assert SERVICE.similarity(None, [1, 2, 3]) == 0.0
    assert SERVICE.similarity([1, 1, 1, 1], [1, 1, 1, 1]) == 0.0      # constant vector
    assert SERVICE.similarity([1, 2, 3], [1, 2]) == 0.0               # length mismatch
    assert SERVICE.match_against_database(None, DATABASE) == []
    assert SERVICE.match_against_database([1.0, 2.0, 3.0], DATABASE) == []   # wrong length records skipped


def test_malformed_database_records_are_skipped():
    query = DATABASE[0]['embedding']
    db = [
        {'id': 'none', 'embedding': None},
        {'id': 'short', 'embedding': [0.1, 0.2]},
        {'id': 'good', 'embedding': query, 'label': 'x', 'extra': {}},
    ]
    assert [r['id'] for r in SERVICE.match_against_database(query, db, 0.9)] == ['good']


# ---- detection -----------------------------------------------------------

def test_undecodable_upload_is_reported_not_raised():
    result = SERVICE.detect_from_bytes(b'this is not an image')
    assert result.success is False
    assert result.error == 'DECODE_FAILED'
    assert len(result.image_hash) == 64


def test_blank_image_has_no_face():
    blank = np.full((240, 320, 3), 128, dtype=np.uint8)
    result = BLANK_SERVICE.detect_from_bytes(png_bytes(blank))
    assert result.success is True
    assert result.faces == []
    assert result.image_dimensions == {'width': 320, 'height': 240}
    assert BLANK_SERVICE.embed_image(png_bytes(blank)) == {'embedding': None, 'faces_detected': 0}


def test_large_image_is_downscaled_for_detection_but_reports_true_size():
    big = np.full((2200, 3000, 3), 90, dtype=np.uint8)
    result = BLANK_SERVICE.detect_from_bytes(png_bytes(big))
    assert result.success is True
    assert result.image_dimensions == {'width': 3000, 'height': 2200}


def test_service_is_a_singleton():
    assert get_face_service() is get_face_service()
    assert isinstance(get_face_service(), FaceDetectionService)
