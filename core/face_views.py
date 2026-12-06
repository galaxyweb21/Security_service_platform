"""
Face detection API.

Detection answers "is there a face in this image, and where?". It does NOT say
whose face it is (see face_match_views.py for the restricted matching endpoint).

Access: Police, NSB_Analyst, System_Admin (policy.FACE_DETECT_ROLES), rate
limited per user. Every call is written to the audit trail and the live alert
feed. Raw image bytes are never persisted - only the SHA-256 hash is recorded,
so the log can prove what was processed without retaining biometric material.
"""

import logging

from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes, throttle_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from .alert_service import alert_face_query
from .audit import log_access
from .face_recognition_service import ERR_TOO_LARGE, get_face_service
from .face_upload import read_image_upload
from .permissions import CanDetectFaces
from .throttles import FaceQueryThrottle

logger = logging.getLogger(__name__)


@api_view(['POST'])
@parser_classes([MultiPartParser, FormParser])
@permission_classes([CanDetectFaces])
@throttle_classes([FaceQueryThrottle])
def detect_face(request):
    """
    POST /api/face/detect/   (multipart/form-data, field "image": JPEG or PNG)

    Response:
        {
          "success": true, "faces_detected": 1,
          "faces": [{"index": 0, "x": 10, "y": 20, "width": 80, "height": 80}],
          "message": "1 face(s) detected.", "image_hash": "sha256...",
          "image_dimensions": {"width": 640, "height": 480},
          "audit": {"logged": true, ...}
        }
    """
    image_bytes, error_response = read_image_upload(request)
    if error_response is not None:
        return error_response

    try:
        result = get_face_service().detect_from_bytes(image_bytes)
    except Exception:
        logger.exception('Face detection failed')
        return Response(
            {'success': False, 'error': 'Face detection is temporarily unavailable.'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    log_access(
        request, 'FaceQuery', result.image_hash[:12],
        image_sha256=result.image_hash, success=result.success, faces_detected=len(result.faces),
    )
    if result.success:
        _safe_alert(request.user, result.image_hash, len(result.faces))

    payload = result.to_dict()
    payload['audit'] = {
        'logged': True,
        'note': 'Image SHA-256 hash recorded in audit trail. Raw image discarded.',
        'queried_by': request.user.username,
    }

    if result.success:
        http_status = status.HTTP_200_OK
    elif result.error == ERR_TOO_LARGE:
        http_status = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    else:
        http_status = status.HTTP_400_BAD_REQUEST
    return Response(payload, status=http_status)


def _safe_alert(user, image_hash, face_count):
    try:
        alert_face_query(user, image_hash, face_count)
    except Exception:
        logger.exception('Failed to broadcast face query alert')
