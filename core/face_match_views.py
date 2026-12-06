"""
Face matching API (restricted).

Compares an uploaded face against the SYNTHETIC embedding database and returns
ranked, provisional candidates.

Safeguards built into this endpoint:
  * Police / NSB_Analyst / System_Admin only, rate limited per user.
  * A stated `purpose` (case reference or reason) is mandatory and is written
    to the audit trail with the image hash and the candidate ids surfaced.
  * The similarity threshold cannot be lowered below FACE_MATCH_MIN_THRESHOLD.
  * Candidates carry a MASKED Ghana Card PIN. The full record must be fetched
    through the audited person-lookup endpoint.
  * Results are explicitly provisional: a person must verify before acting.

LEGAL NOTICE: matching against a real biometric database requires NIA
authorisation under L.I. 2523. This build matches synthetic data only.
"""

import logging

from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes, throttle_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from identities.models import FaceEmbedding

from .alert_service import broadcast_alert
from .audit import clean, log_access
from .face_recognition_service import ERR_TOO_LARGE, get_face_service
from .face_upload import read_image_upload
from .net import mask_pin, sha256_hex_bytes
from .permissions import CanMatchFaces
from .throttles import FaceQueryThrottle

logger = logging.getLogger(__name__)

MAX_CANDIDATES = 5
MIN_PURPOSE_LENGTH = 8

NOTICE = (
    'Candidates are provisional and for demonstration only. They must be '
    'verified by a person before any action is taken. Real matching requires '
    'NIA authorisation under L.I. 2523; this build uses synthetic embeddings '
    'and a demo-grade comparison, not a trained recognition model.'
)


def _threshold(request):
    default = settings.FACE_MATCH_DEFAULT_THRESHOLD
    floor = settings.FACE_MATCH_MIN_THRESHOLD
    try:
        value = float(request.data.get('threshold', default))
    except (TypeError, ValueError):
        value = default
    if value != value:                      # NaN
        value = default
    return max(floor, min(1.0, value))


@api_view(['POST'])
@parser_classes([MultiPartParser, FormParser])
@permission_classes([CanMatchFaces])
@throttle_classes([FaceQueryThrottle])
def match_face(request):
    """
    POST /api/face/match/   (multipart/form-data)

        image      required  JPEG or PNG
        purpose    required  case reference / reason (audited), >= 8 characters
        threshold  optional  similarity floor, clamped to the configured minimum
    """
    purpose = clean(request.data.get('purpose', ''), 200)
    if len(purpose) < MIN_PURPOSE_LENGTH:
        return Response(
            {
                'success': False,
                'error': 'A purpose (case reference or reason) of at least '
                         f'{MIN_PURPOSE_LENGTH} characters is required and is recorded in the audit trail.',
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    image_bytes, error_response = read_image_upload(request)
    if error_response is not None:
        return error_response

    threshold = _threshold(request)
    image_hash = sha256_hex_bytes(image_bytes)

    try:
        service = get_face_service()
        embedded = service.embed_image(image_bytes)
    except Exception:
        logger.exception('Face embedding failed')
        return Response(
            {'success': False, 'error': 'Face matching is temporarily unavailable.'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    if embedded.get('embedding') is None:
        error = embedded.get('error')
        if error == ERR_TOO_LARGE:
            message, code = 'Image dimensions are too large to process.', status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
        elif error:
            message, code = 'Could not decode image. Use a valid JPEG or PNG.', status.HTTP_400_BAD_REQUEST
        else:
            message, code = 'No usable face detected in the uploaded image.', status.HTTP_400_BAD_REQUEST
        log_access(
            request, 'FaceMatch', image_hash[:12],
            image_sha256=image_hash, purpose=purpose, outcome='no_embedding',
        )
        return Response({'success': False, 'error': message, 'candidates': []}, status=code)

    database = [
        {
            'id': fe.person_id,
            'embedding': fe.embedding,
            'label': fe.person.full_name,
            'extra': {
                'ghana_card_pin': fe.person.ghana_card_pin,
                'region': fe.person.region,
                'is_wanted': fe.person.is_wanted,
            },
        }
        for fe in FaceEmbedding.objects.select_related('person').filter(is_synthetic=True)
    ]

    matches = service.match_against_database(embedded['embedding'], database, threshold)[:MAX_CANDIDATES]

    log_access(
        request, 'FaceMatch', image_hash[:12],
        image_sha256=image_hash, purpose=purpose, threshold=threshold, candidates=len(matches),
        person_ids=','.join(str(m['id']) for m in matches) or '-',
    )

    try:
        broadcast_alert(
            category='face_match',
            severity='warn' if matches else 'info',
            title=f'Face match query - {len(matches)} candidate(s)',
            detail=f'Operator: {request.user.username} | Threshold: {threshold}',
            metadata={'image_hash': image_hash, 'candidate_count': len(matches)},
        )
    except Exception:
        logger.exception('Failed to broadcast face match alert')

    return Response({
        'success': True,
        'query': {
            'image_hash': image_hash,
            'threshold': threshold,
            'faces_detected': embedded['faces_detected'],
            'face_used': 'largest' if embedded['faces_detected'] > 1 else 'only',
            'database_size': len(database),
        },
        'candidates': [
            {
                'person_id': m['id'],
                'full_name': m['label'],
                'ghana_card_pin_masked': mask_pin(m['extra'].get('ghana_card_pin')),
                'region': m['extra'].get('region'),
                'is_wanted': m['extra'].get('is_wanted', False),
                'similarity': m['similarity'],
                'is_synthetic': True,
            }
            for m in matches
        ],
        'notice': NOTICE,
        'audit': {'logged': True, 'queried_by': request.user.username, 'purpose': purpose},
    })
