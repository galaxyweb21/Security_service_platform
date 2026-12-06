"""
Face detection and (demo-grade) face comparison.

Needs OpenCV + NumPy only; there is deliberately no Django import here so the
engine can be unit-tested on its own.

HONEST LIMITS - read before relying on any score
------------------------------------------------
* Detection uses OpenCV's Haar cascade. It finds frontal faces; it is not
  state of the art and misses profile / occluded / low-light faces.
* The "embedding" is a 16x8 contrast-normalised grayscale thumbnail of the
  face, compared with Pearson correlation. That is enough to exercise the
  matching pipeline end to end on synthetic data. It is NOT biometric
  recognition and must never be used to identify a real person.
* A production system must replace `embed_image` with a trained model
  (ArcFace / FaceNet class, or NIA's IVSP service), add liveness checks, and
  be evaluated for false-match rates across demographic groups before any use
  on real people.

Scoring note: the original code used plain cosine similarity on vectors whose
values are all in [0, 1]. Such vectors are always "similar" (random ones score
about 0.75), so every upload matched everybody. Mean-centring first (Pearson
correlation) makes unrelated faces score near 0 and ignores brightness/contrast.
"""

import hashlib
import math
import struct

import cv2
import numpy as np

EMBEDDING_LENGTH = 128
EMBEDDING_SHAPE = (16, 8)           # (width, height) -> 128 cells

DETECTION_MAX_SIDE = 1280           # larger images are shrunk before detection
MAX_PIXELS = 40_000_000             # refuse anything declaring more (decompression bombs)

DEFAULT_MATCH_THRESHOLD = 0.75      # Pearson correlation, not raw cosine

ERR_DECODE = 'DECODE_FAILED'
ERR_TOO_LARGE = 'IMAGE_TOO_LARGE'


# ----------------------------------------------------------------------
# Cheap header inspection (so a "pixel bomb" is rejected before decoding)
# ----------------------------------------------------------------------

_PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
_JPEG_SOF = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}


def peek_image_size(data):
    """
    Return (width, height) read from a PNG or JPEG header, or None if the
    bytes are not a recognisable, complete PNG/JPEG header.

    JPEG segments are walked by length, so an EXIF thumbnail (a whole JPEG
    inside an APP1 segment) is skipped rather than mistaken for the image.
    """
    if not data:
        return None

    if data.startswith(_PNG_SIGNATURE):
        # signature(8) + length(4) + 'IHDR'(4) + width(4) + height(4)
        if len(data) < 24 or data[12:16] != b'IHDR':
            return None
        width, height = struct.unpack('>II', data[16:24])
        return (width, height) if width and height else None

    if data[:2] == b'\xff\xd8':
        pos = 2
        end = len(data)
        while pos + 4 <= end:
            if data[pos] != 0xFF:
                return None
            marker = data[pos + 1]
            if marker == 0xFF:               # fill byte
                pos += 1
                continue
            if marker in (0x01,) or 0xD0 <= marker <= 0xD9:   # no-length markers
                pos += 2
                continue
            length = struct.unpack('>H', data[pos + 2:pos + 4])[0]
            if marker in _JPEG_SOF:
                if pos + 9 > end:
                    return None
                height, width = struct.unpack('>HH', data[pos + 5:pos + 9])
                return (width, height) if width and height else None
            pos += 2 + length
        return None

    return None


# ----------------------------------------------------------------------
# Results
# ----------------------------------------------------------------------

class FaceDetectionResult:
    """Structured result from a face detection operation."""

    def __init__(self, success, faces=None, message='', image_hash=None,
                 image_dimensions=None, error=None):
        self.success = success
        self.faces = faces or []
        self.message = message
        self.image_hash = image_hash
        self.image_dimensions = image_dimensions
        self.error = error

    def to_dict(self):
        return {
            'success': self.success,
            'faces_detected': len(self.faces),
            'faces': self.faces,
            'message': self.message,
            'image_hash': self.image_hash,
            'image_dimensions': self.image_dimensions,
            'error': self.error,
        }


# ----------------------------------------------------------------------
# Service
# ----------------------------------------------------------------------

class FaceDetectionService:
    """
    Detects faces and produces demo-grade embeddings.

    `cascade` can be injected (anything with detectMultiScale) so tests do not
    depend on the Haar files shipped with a particular OpenCV build.
    """

    def __init__(self, cascade=None):
        self._cascade = cascade

    @property
    def face_cascade(self):
        """Loaded on first use, so a missing data file fails loudly where it is needed."""
        if self._cascade is None:
            path = cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
            cascade = cv2.CascadeClassifier(path)
            if cascade.empty():
                raise RuntimeError(
                    f'Failed to load Haar cascade from {path}. '
                    'Reinstall opencv-python(-headless).'
                )
            self._cascade = cascade
        return self._cascade

    # -- decoding ------------------------------------------------------

    @staticmethod
    def _decode(image_bytes):
        """
        Returns (gray_image, error_code). Only PNG/JPEG are accepted and the
        declared size is checked before any pixels are decoded.
        """
        size = peek_image_size(image_bytes)
        if size is None:
            return None, ERR_DECODE
        if size[0] * size[1] > MAX_PIXELS:
            return None, ERR_TOO_LARGE

        img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_GRAYSCALE)
        if img is None:
            return None, ERR_DECODE
        return img, None

    def _find_faces(self, gray):
        """Detect on a bounded-size copy; boxes are returned in original pixels."""
        height, width = gray.shape[:2]
        scale = 1.0
        work = gray
        longest = max(height, width)
        if longest > DETECTION_MAX_SIDE:
            scale = DETECTION_MAX_SIDE / longest
            work = cv2.resize(
                gray,
                (max(1, round(width * scale)), max(1, round(height * scale))),
                interpolation=cv2.INTER_AREA,
            )

        detected = self.face_cascade.detectMultiScale(
            work, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30),
        )

        boxes = []
        for x, y, w, h in detected:
            boxes.append((
                int(round(x / scale)), int(round(y / scale)),
                int(round(w / scale)), int(round(h / scale)),
            ))
        return boxes

    # -- detection -----------------------------------------------------

    def detect_from_bytes(self, image_bytes):
        """Detect faces in uploaded bytes. Never raises for bad input."""
        image_hash = hashlib.sha256(image_bytes or b'').hexdigest()

        gray, error = self._decode(image_bytes)
        if error == ERR_TOO_LARGE:
            return FaceDetectionResult(
                success=False, image_hash=image_hash,
                message='Image dimensions are too large to process.', error=error,
            )
        if error:
            return FaceDetectionResult(
                success=False, image_hash=image_hash, error=error,
                message='Could not decode image. Ensure it is a valid JPEG or PNG.',
            )

        height, width = gray.shape[:2]
        faces = [
            {'index': i, 'x': x, 'y': y, 'width': w, 'height': h}
            for i, (x, y, w, h) in enumerate(self._find_faces(gray))
        ]
        return FaceDetectionResult(
            success=True,
            faces=faces,
            message=f'{len(faces)} face(s) detected.' if faces else 'No face detected in the image.',
            image_hash=image_hash,
            image_dimensions={'width': width, 'height': height},
        )

    # -- embeddings ----------------------------------------------------

    def embed_image(self, image_bytes):
        """
        Embed the largest face in the image.

        Returns {'embedding': [128 floats in 0..1] | None, 'faces_detected': n}
        plus an 'error' code when the image could not be processed.
        """
        gray, error = self._decode(image_bytes)
        if error:
            return {'embedding': None, 'faces_detected': 0, 'error': error}

        boxes = self._find_faces(gray)
        if not boxes:
            return {'embedding': None, 'faces_detected': 0}

        x, y, w, h = max(boxes, key=lambda b: b[2] * b[3])
        height, width = gray.shape[:2]
        x0, y0 = max(x, 0), max(y, 0)
        x1, y1 = min(x + w, width), min(y + h, height)
        if x1 - x0 < 2 or y1 - y0 < 2:
            return {'embedding': None, 'faces_detected': len(boxes)}

        thumb = cv2.resize(gray[y0:y1, x0:x1], EMBEDDING_SHAPE, interpolation=cv2.INTER_AREA)
        vec = thumb.astype(np.float32).ravel()
        low, high = float(vec.min()), float(vec.max())
        if high - low < 1e-6:                         # flat patch: nothing to compare
            return {'embedding': None, 'faces_detected': len(boxes)}
        vec = (vec - low) / (high - low)
        return {'embedding': vec.tolist(), 'faces_detected': len(boxes)}

    # -- comparison ----------------------------------------------------

    @staticmethod
    def similarity(a, b):
        """
        Pearson correlation of two vectors, in [-1, 1]. Invariant to brightness
        (offset) and contrast (scale). Bad input scores 0.0 instead of raising.
        """
        if a is None or b is None:
            return 0.0
        try:
            va = np.asarray(a, dtype=np.float64)
            vb = np.asarray(b, dtype=np.float64)
        except (TypeError, ValueError):
            return 0.0
        if va.ndim != 1 or va.shape != vb.shape or va.size < 2:
            return 0.0
        if not (np.isfinite(va).all() and np.isfinite(vb).all()):
            return 0.0

        va = va - va.mean()
        vb = vb - vb.mean()
        na, nb = np.linalg.norm(va), np.linalg.norm(vb)
        if na < 1e-12 or nb < 1e-12:                  # constant vector
            return 0.0
        value = float(np.dot(va, vb) / (na * nb))
        return max(-1.0, min(1.0, value))

    # kept for callers of the old name
    cosine_similarity = similarity

    def match_against_database(self, query_embedding, database,
                               threshold=DEFAULT_MATCH_THRESHOLD):
        """
        Rank `database` (dicts with id, embedding, label, extra) against the
        query. Only records scoring >= threshold are returned, best first.
        Malformed records are skipped.
        """
        if query_embedding is None:
            return []

        results = []
        for record in database:
            score = self.similarity(query_embedding, record.get('embedding'))
            # A score of exactly 0.0 is what unusable records get (wrong length,
            # NaN, constant); never report those as matches, even at threshold 0.
            if score >= threshold and not math.isclose(score, 0.0):
                results.append({
                    'id': record.get('id'),
                    'label': record.get('label'),
                    'similarity': round(score, 4),
                    'extra': record.get('extra', {}),
                })
        results.sort(key=lambda r: r['similarity'], reverse=True)
        return results


# Module-level singleton - the cascade is loaded once and reused.
_service_instance = None


def get_face_service():
    """Return a shared FaceDetectionService instance."""
    global _service_instance
    if _service_instance is None:
        _service_instance = FaceDetectionService()
    return _service_instance
