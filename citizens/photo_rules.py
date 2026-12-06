"""
Photos attached to a citizen report. No Django here (Pillow only), so it can be tested on its own.

What is done to every photo before it is kept
  * Only real JPEG, PNG or WebP files are accepted (the first bytes are checked, not the file name or type the phone claims).
  * It is decoded and **re-encoded as a new JPEG**. That removes everything hidden in the original: GPS position, phone
    model, date, thumbnails, and anything appended to the file. The platform trusts the location the citizen gave, not
    the photo's.
  * It is shrunk to at most 1600 pixels on the long side. Huge images (decompression bombs) are refused before decoding.
  * Phone rotation is applied first so the picture is the right way up.
"""

import hashlib
import io

MAX_PHOTOS = 3
MAX_UPLOAD_BYTES = 6 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_SIDE = 1600
QUALITY = 80


class PhotoError(Exception):
    pass


def sniff(data):
    if data[:3] == b'\xff\xd8\xff':
        return 'jpeg'
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'webp'
    return None


def clean_photo(data):
    """Returns (jpeg_bytes, width, height, sha256_hex) or raises PhotoError with a message fit to show the citizen."""
    if not data:
        raise PhotoError('The file is empty.')
    if len(data) > MAX_UPLOAD_BYTES:
        raise PhotoError('The photo is larger than 6 MB. Take it again at a lower quality or choose another.')
    if sniff(data) is None:
        raise PhotoError('Only JPEG, PNG or WebP photos can be sent.')
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        img = Image.open(io.BytesIO(data))
        if img.width * img.height > MAX_PIXELS:
            raise PhotoError('That photo has too many pixels. Choose a smaller one.')
        img.load()
    except PhotoError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise PhotoError('That file could not be read as a photo.')
    img = ImageOps.exif_transpose(img)
    if img.mode in ('RGBA', 'LA', 'P'):
        rgba = img.convert('RGBA')
        base = Image.new('RGB', rgba.size, (255, 255, 255))
        base.paste(rgba, mask=rgba.split()[-1])
        img = base
    else:
        img = img.convert('RGB')
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=QUALITY, optimize=True)        # no exif= argument, so no metadata is written
    body = out.getvalue()
    return body, img.width, img.height, hashlib.sha256(body).hexdigest()


def can_add(existing_count):
    return existing_count < MAX_PHOTOS


def retention_days(status, base_days, promoted_days):
    """Photos on reports that became incidents are evidence and are kept longer."""
    return promoted_days if status == 'PROMOTED' else base_days
