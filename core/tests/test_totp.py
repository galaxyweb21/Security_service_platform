import base64

from core import totp

RFC_SECRET = base64.b32encode(b'12345678901234567890').decode().rstrip('=')


def test_rfc6238_vectors_sha1():
    # RFC 6238 appendix B (SHA-1), last 6 digits of the 8-digit values
    for t, expect in [(59, '287082'), (1111111109, '081804'), (1111111111, '050471'),
                      (1234567890, '005924'), (2000000000, '279037')]:
        assert totp.totp_at(RFC_SECRET, at=t) == expect


def test_verify_window_and_drift():
    t = 1111111109
    code = totp.totp_at(RFC_SECRET, at=t)
    assert totp.verify(RFC_SECRET, code, at=t) == t // 30
    assert totp.verify(RFC_SECRET, code, at=t + 30) == t // 30      # one step late
    assert totp.verify(RFC_SECRET, code, at=t - 30) == t // 30      # one step early
    assert totp.verify(RFC_SECRET, code, at=t + 90) is None         # too old


def test_replay_is_refused():
    t = 1111111109
    code = totp.totp_at(RFC_SECRET, at=t)
    step = totp.verify(RFC_SECRET, code, at=t)
    assert totp.verify(RFC_SECRET, code, at=t, last_used_step=step) is None


def test_bad_input():
    assert totp.verify(RFC_SECRET, '', at=59) is None
    assert totp.verify(RFC_SECRET, 'abcdef', at=59) is None
    assert totp.verify(RFC_SECRET, '12345', at=59) is None
    assert totp.verify(RFC_SECRET, '28 70 82', at=59) == 1          # spaces tolerated


def test_secret_and_uri():
    s = totp.new_secret()
    assert len(s) == 32 and s == s.upper() and s != totp.new_secret()
    assert len(totp.totp_at(s)) == 6
    uri = totp.otpauth_uri(s, 'kofi@x', 'Ghana Security')
    assert uri.startswith('otpauth://totp/Ghana%20Security%3Akofi%40x?secret=' + s)
    assert 'issuer=Ghana%20Security' in uri
    assert totp.group_secret('ABCDEFGHIJ') == 'ABCD EFGH IJ'


def test_backup_codes_single_use():
    codes = totp.new_backup_codes(8)
    assert len(set(codes)) == 8
    hashes = [totp.hash_backup(c) for c in codes]
    left = totp.consume_backup(hashes, codes[0].lower())            # case-insensitive
    assert left is not None and len(left) == 7
    assert totp.consume_backup(left, codes[0]) is None              # already used
    assert totp.consume_backup(left, codes[1].replace('-', '')) is not None
    assert totp.consume_backup(hashes, 'AAAAA-AAAAA') is None
    assert totp.consume_backup(hashes, '123') is None
