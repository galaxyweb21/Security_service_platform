"""
Time-based one-time passwords (RFC 6238) and backup codes. Pure Python, no
Django, so it is unit-tested without a database.

Compatible with Google Authenticator, Microsoft Authenticator, Authy, 1Password
and any other standard TOTP app (SHA-1, 6 digits, 30 second step).
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

DIGITS = 6
STEP = 30
WINDOW = 1   # accept one step either side to tolerate clock drift
BACKUP_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'   # no 0/O/1/I


def new_secret(nbytes=20):
    """A random base32 secret (160 bits by default), without padding."""
    return base64.b32encode(secrets.token_bytes(nbytes)).decode('ascii').rstrip('=')


def _key(secret):
    s = secret.strip().replace(' ', '').upper()
    return base64.b32decode(s + '=' * (-len(s) % 8))


def hotp(key, counter, digits=DIGITS):
    mac = hmac.new(key, struct.pack('>Q', counter), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    code = (struct.unpack('>I', mac[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


def totp_at(secret, at=None, step=STEP, digits=DIGITS):
    at = time.time() if at is None else at
    return hotp(_key(secret), int(at // step), digits)


def verify(secret, code, at=None, last_used_step=0, window=WINDOW, step=STEP):
    """
    Check a submitted code. Returns the time step it matched, or None.

    Steps at or before `last_used_step` are refused, so a code cannot be
    replayed (for example by someone who watched it being typed).
    """
    code = ''.join(ch for ch in str(code) if ch.isdigit())
    if len(code) != DIGITS:
        return None
    at = time.time() if at is None else at
    now_step = int(at // step)
    key = _key(secret)
    matched = None
    for s in range(now_step - window, now_step + window + 1):   # no early exit: constant work
        if hmac.compare_digest(hotp(key, s), code) and s > last_used_step:
            matched = s
    return matched


def otpauth_uri(secret, account, issuer):
    label = quote('%s:%s' % (issuer, account), safe='')
    return 'otpauth://totp/%s?secret=%s&issuer=%s&algorithm=SHA1&digits=%d&period=%d' % (
        label, secret, quote(issuer, safe=''), DIGITS, STEP)


def group_secret(secret):
    """'ABCD EFGH ...' for easier manual typing."""
    return ' '.join(secret[i:i + 4] for i in range(0, len(secret), 4))


def new_backup_codes(count=8):
    return ['%s-%s' % (''.join(secrets.choice(BACKUP_ALPHABET) for _ in range(5)),
                       ''.join(secrets.choice(BACKUP_ALPHABET) for _ in range(5)))
            for _ in range(count)]


def _norm(code):
    return ''.join(ch for ch in str(code).upper() if ch in BACKUP_ALPHABET)


def hash_backup(code):
    return hashlib.sha256(('gsp-backup:' + _norm(code)).encode()).hexdigest()


def consume_backup(hashes, code):
    """Return the list of hashes left after using `code`, or None if it is not valid."""
    if len(_norm(code)) != 10:
        return None
    h = hash_backup(code)
    found = None
    for x in hashes:
        if hmac.compare_digest(x, h):
            found = x
    if found is None:
        return None
    left = list(hashes)
    left.remove(found)
    return left
