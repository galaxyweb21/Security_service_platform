"""
Client IP and PII-masking helpers.

pick_client_ip() is pure so it can be unit-tested without Django.
"""

import hashlib


def pick_client_ip(remote_addr, forwarded_for, trusted_proxies=0):
    """
    Choose the client IP address.

    X-Forwarded-For is a client-controlled header: any caller can send
    "X-Forwarded-For: 1.2.3.4" and, if we trusted the first entry, make the
    audit trail record a forged address. We therefore only look at the header
    when the platform is configured to sit behind `trusted_proxies` reverse
    proxies, and then take the entry those proxies appended (counting from the
    right), which the client cannot forge.
    """
    remote_addr = remote_addr or 'unknown'
    if trusted_proxies and forwarded_for:
        parts = [p.strip() for p in forwarded_for.split(',') if p.strip()]
        if len(parts) >= trusted_proxies:
            return parts[-trusted_proxies]
    return remote_addr


def get_client_ip(request):
    """Client IP for a Django request, honouring settings.TRUSTED_PROXY_COUNT."""
    from django.conf import settings   # imported lazily: keeps this module Django-free

    if request is None:
        return 'unknown'
    return pick_client_ip(
        request.META.get('REMOTE_ADDR'),
        request.META.get('HTTP_X_FORWARDED_FOR'),
        getattr(settings, 'TRUSTED_PROXY_COUNT', 0),
    )


def mask_pin(pin):
    """
    Mask a Ghana Card PIN for display and logs: GHA-123456789-0 -> GHA-*****6789-0.

    Anything that does not look like a PIN is masked down to its last 2 chars.
    """
    pin = (pin or '').strip()
    if len(pin) == 15 and pin[3] == '-' and pin[13] == '-':
        return pin[:4] + '*****' + pin[9:]
    return ('*' * max(len(pin) - 2, 0)) + pin[-2:]


def sha256_hex(value):
    """SHA-256 of a string, hex encoded. Lets auditors verify a PIN without it being stored."""
    return hashlib.sha256((value or '').encode('utf-8')).hexdigest()


def sha256_hex_bytes(data):
    """SHA-256 of raw bytes (an uploaded image), hex encoded."""
    return hashlib.sha256(data or b'').hexdigest()
