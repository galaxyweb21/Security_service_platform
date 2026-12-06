"""
Tests for the face engine's input handling (needs OpenCV + NumPy, not Django):

    python -m pytest core/tests/test_face_engine.py
"""

import struct

import cv2
import numpy as np

from core.face_recognition_service import (
    DETECTION_MAX_SIDE, EMBEDDING_LENGTH, MAX_PIXELS, FaceDetectionService, peek_image_size,
)


def encode(image, ext):
    ok, buffer = cv2.imencode(ext, image)
    assert ok
    return buffer.tobytes()


class FixedBox:
    """Stub cascade: returns one fixed box and remembers the image it was shown."""

    def __init__(self, box):
        self.box = box
        self.seen_shape = None

    def detectMultiScale(self, gray, *args, **kwargs):
        self.seen_shape = gray.shape
        return np.array([self.box])


# ---- header inspection ------------------------------------------------------

def test_peek_png_and_jpeg_sizes():
    image = np.zeros((120, 200, 3), dtype=np.uint8)
    assert peek_image_size(encode(image, '.png')) == (200, 120)
    assert peek_image_size(encode(image, '.jpg')) == (200, 120)


def test_peek_rejects_other_formats_and_garbage():
    assert peek_image_size(b'') is None
    assert peek_image_size(b'not an image at all') is None
    assert peek_image_size(b'GIF89a' + b'\x00' * 20) is None
    assert peek_image_size(b'\xff\xd8\xff') is None                      # truncated JPEG
    assert peek_image_size(b'\x89PNG\r\n\x1a\n\x00\x00') is None         # truncated PNG


def test_jpeg_with_exif_thumbnail_reports_the_main_image_size():
    # An APP1 segment holding a tiny embedded JPEG must be skipped, not parsed.
    image = np.zeros((90, 160, 3), dtype=np.uint8)
    main = encode(image, '.jpg')
    thumb = encode(np.zeros((8, 8, 3), dtype=np.uint8), '.jpg')
    app1 = b'\xff\xe1' + struct.pack('>H', len(thumb) + 2) + thumb
    with_exif = main[:2] + app1 + main[2:]
    assert peek_image_size(with_exif) == (160, 90)


# ---- pixel-bomb protection ----------------------------------------------------

def declared_png(width, height):
    """A PNG header that *declares* a size; no pixel data follows."""
    return (
        b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR'
        + struct.pack('>II', width, height) + b'\x08\x02\x00\x00\x00' + b'\x00' * 4
    )


def test_huge_declared_dimensions_are_rejected_without_decoding():
    service = FaceDetectionService(cascade=FixedBox((0, 0, 1, 1)))
    bomb = declared_png(20000, 20000)
    assert 20000 * 20000 > MAX_PIXELS

    result = service.detect_from_bytes(bomb)
    assert result.success is False
    assert result.error == 'IMAGE_TOO_LARGE'
    assert service.embed_image(bomb)['error'] == 'IMAGE_TOO_LARGE'


def test_unsupported_format_is_a_decode_failure():
    result = FaceDetectionService(cascade=FixedBox((0, 0, 1, 1))).detect_from_bytes(b'GIF89a....')
    assert result.success is False
    assert result.error == 'DECODE_FAILED'


# ---- detection geometry --------------------------------------------------------

def test_small_image_is_detected_at_native_size():
    cascade = FixedBox((10, 20, 30, 40))
    service = FaceDetectionService(cascade=cascade)
    image = np.full((200, 300, 3), 120, dtype=np.uint8)

    result = service.detect_from_bytes(encode(image, '.png'))

    assert cascade.seen_shape == (200, 300)
    assert result.faces == [{'index': 0, 'x': 10, 'y': 20, 'width': 30, 'height': 40}]


def test_large_image_is_downscaled_and_boxes_are_scaled_back():
    cascade = FixedBox((100, 200, 64, 64))
    service = FaceDetectionService(cascade=cascade)
    image = np.full((2000, 3000, 3), 90, dtype=np.uint8)

    result = service.detect_from_bytes(encode(image, '.png'))

    assert max(cascade.seen_shape) == DETECTION_MAX_SIDE          # cascade saw the small copy
    scale = DETECTION_MAX_SIDE / 3000
    face = result.faces[0]
    assert abs(face['x'] - 100 / scale) <= 1
    assert abs(face['y'] - 200 / scale) <= 1
    assert abs(face['width'] - 64 / scale) <= 1
    assert result.image_dimensions == {'width': 3000, 'height': 2000}   # true size reported


# ---- embeddings -------------------------------------------------------------------

def test_embedding_has_fixed_length_and_range():
    rng = np.random.default_rng(3)
    image = rng.integers(0, 255, (200, 200, 3), dtype=np.uint8)
    service = FaceDetectionService(cascade=FixedBox((40, 40, 100, 100)))

    embedded = service.embed_image(encode(image, '.png'))

    assert embedded['faces_detected'] == 1
    assert len(embedded['embedding']) == EMBEDDING_LENGTH == 128
    assert 0.0 <= min(embedded['embedding']) and max(embedded['embedding']) <= 1.0
    assert 'error' not in embedded


def test_box_partly_outside_the_image_does_not_crash():
    image = np.full((100, 100, 3), 100, dtype=np.uint8)
    service = FaceDetectionService(cascade=FixedBox((80, 80, 60, 60)))
    embedded = service.embed_image(encode(image, '.png'))
    assert embedded['faces_detected'] == 1
    assert embedded['embedding'] is None or len(embedded['embedding']) == 128


def test_same_face_with_brightness_change_scores_high_and_different_faces_low():
    rng = np.random.default_rng(5)
    base = rng.integers(40, 200, (200, 200, 3), dtype=np.uint8)
    brighter = np.clip(base.astype(np.int32) + 30, 0, 255).astype(np.uint8)
    other = rng.integers(40, 200, (200, 200, 3), dtype=np.uint8)
    service = FaceDetectionService(cascade=FixedBox((20, 20, 160, 160)))

    a = service.embed_image(encode(base, '.png'))['embedding']
    b = service.embed_image(encode(brighter, '.png'))['embedding']
    c = service.embed_image(encode(other, '.png'))['embedding']

    assert service.similarity(a, b) > 0.95
    assert service.similarity(a, c) < 0.5


# ---- similarity properties ----------------------------------------------------------

def test_similarity_is_symmetric_and_bounded():
    rng = np.random.default_rng(9)
    a, b = rng.random(128), rng.random(128)
    sim = FaceDetectionService.similarity
    assert sim(a, b) == sim(b, a)
    assert abs(sim(a, a) - 1.0) < 1e-9
    assert abs(sim(a, -a) + 1.0) < 1e-9          # perfectly anti-correlated
    assert abs(sim(a, a * 3 + 7) - 1.0) < 1e-9   # scale and offset invariant


def test_non_numeric_and_non_finite_inputs_score_zero():
    sim = FaceDetectionService.similarity
    good = list(np.random.default_rng(1).random(8))
    assert sim(good, ['a'] * 8) == 0.0
    assert sim(good, [float('nan')] * 8) == 0.0
    assert sim(good, [float('inf')] + good[1:]) == 0.0
    assert sim(good, None) == 0.0
    assert sim([], []) == 0.0
