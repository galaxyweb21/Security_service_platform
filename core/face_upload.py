"""
Shared handling of image uploads for the face endpoints.

Raw image bytes are never persisted: they are read into memory, processed and
discarded. Only the SHA-256 hash goes into the audit trail.
"""

import logging

from rest_framework import status
from rest_framework.response import Response

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def read_image_upload(request):
    """
    Read the `image` field of a multipart request.

    Returns (image_bytes, None) on success, or (None, Response) with the error
    response to return to the caller.
    """
    uploaded = request.FILES.get('image')
    if uploaded is None:
        return None, Response(
            {'success': False, 'error': 'No image file provided. Use field name "image".'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if uploaded.size > MAX_UPLOAD_BYTES:
        return None, Response(
            {'success': False, 'error': 'Image exceeds 10 MB limit.'},
            status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )

    try:
        return uploaded.read(), None
    except Exception:
        logger.exception('Failed to read uploaded image')
        return None, Response(
            {'success': False, 'error': 'Could not read the uploaded file.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
