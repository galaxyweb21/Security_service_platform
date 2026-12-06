import io

import pytest
from PIL import Image

from citizens import photo_rules as pr


def img_bytes(fmt='JPEG', size=(300, 200), exif=None, mode='RGB'):
    out = io.BytesIO()
    im = Image.new(mode, size, (200, 30, 30) if mode == 'RGB' else (200, 30, 30, 128))
    kw = {}
    if exif is not None:
        kw['exif'] = exif
    im.save(out, fmt, **kw)
    return out.getvalue()


def test_valid_jpeg_is_reencoded_and_hashed():
    body, w, h, digest = pr.clean_photo(img_bytes())
    assert (w, h) == (300, 200) and len(digest) == 64 and pr.sniff(body) == 'jpeg'


def test_exif_gps_is_removed():
    ex = Image.Exif()
    ex[0x010F] = 'SomePhoneMaker'
    ex[0x8825] = {1: 'N', 2: (5.0, 33.0, 0.0), 3: 'W', 4: (0.0, 11.0, 0.0)}      # GPS block
    original = img_bytes(exif=ex.tobytes())
    assert b'SomePhoneMaker' in original
    body, *_ = pr.clean_photo(original)
    assert b'SomePhoneMaker' not in body
    assert not Image.open(io.BytesIO(body)).getexif()


def test_appended_data_is_dropped():
    body, *_ = pr.clean_photo(img_bytes() + b'SECRET-TRAILER-DATA')
    assert b'SECRET-TRAILER-DATA' not in body


def test_png_with_alpha_and_large_photo_resized():
    body, w, h, _ = pr.clean_photo(img_bytes('PNG', (3200, 1600), mode='RGBA'))
    assert max(w, h) == pr.MAX_SIDE and pr.sniff(body) == 'jpeg'


@pytest.mark.parametrize('data', [b'', b'hello', b'<html></html>', b'GIF89a....', b'\xff\xd8\xff garbage that is not an image'])
def test_rejects_non_photos(data):
    with pytest.raises(pr.PhotoError):
        pr.clean_photo(data)


def test_rejects_too_big_and_too_many_pixels(monkeypatch):
    with pytest.raises(pr.PhotoError):
        pr.clean_photo(b'\xff\xd8\xff' + b'0' * (pr.MAX_UPLOAD_BYTES + 1))
    monkeypatch.setattr(pr, 'MAX_PIXELS', 1000)
    with pytest.raises(pr.PhotoError):
        pr.clean_photo(img_bytes(size=(100, 100)))


def test_limits_and_retention():
    assert pr.can_add(2) and not pr.can_add(3)
    assert pr.retention_days('NEW', 90, 365) == 90 and pr.retention_days('PROMOTED', 90, 365) == 365
