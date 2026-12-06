"""
Tamper-evident sealing of the audit trail. Pure Python (no Django).

Problem: audit rows live in the same database the application (and its
administrators) can write to, so on their own they prove little.

Approach: periodically "seal" new audit entries into a block. Each block records
the id range, the entry count and a hash covering every entry's content AND the
previous block's hash, so blocks form a chain:

    block N hash = H(key, prev_hash || canonical(entry) for each entry in order)

The seal records are written to a separate append-only file. Verification
recomputes every block from the database and compares. It detects:

    * an edited entry              (block hash no longer matches)
    * a deleted entry              (count / hash mismatch)
    * an inserted or re-ordered entry inside a sealed range
    * a removed, altered or re-ordered seal record  (chain link breaks)

Limits - be honest about these:
    * Entries written after the latest seal are not yet protected. Seal often.
    * Whoever can edit BOTH the database and the seal file can rebuild a
      consistent chain. Two defences: set AUDIT_SEAL_KEY (the chain becomes an
      HMAC, so the file alone is not enough), and copy the newest block hash
      somewhere the application cannot write (WORM storage, e-mail to the
      oversight body, a printed log). Truncating the end of the seal file is only
      detectable against such an external copy: pass it as `expected_last_hash`.
"""

import hashlib
import hmac
import json

GENESIS = '0' * 64


def canonical(entry):
    """Stable text form of one audit entry (a dict of plain values)."""
    return json.dumps(entry, sort_keys=True, separators=(',', ':'), default=str)


def block_hash(prev_hash, entries, key=None):
    """Hash of `prev_hash` plus every entry, in order. HMAC-SHA256 when a key is given."""
    payload = prev_hash.encode() + b'\n' + b'\n'.join(canonical(e).encode() for e in entries)
    if key:
        return hmac.new(key if isinstance(key, bytes) else key.encode(), payload, hashlib.sha256).hexdigest()
    return hashlib.sha256(payload).hexdigest()


def make_block(index, prev_hash, entries, sealed_at, key=None):
    """Seal `entries` (non-empty, ordered by id) into a block dict."""
    if not entries:
        raise ValueError('Cannot seal an empty block.')
    return {
        'block': index,
        'first_id': entries[0]['id'],
        'last_id': entries[-1]['id'],
        'count': len(entries),
        'prev': prev_hash,
        'hash': block_hash(prev_hash, entries, key),
        'sealed_at': sealed_at,
        'keyed': bool(key),
    }


def verify_chain(blocks, fetch_entries, key=None, expected_last_hash=None):
    """
    Check a list of blocks against the live audit data.

    `fetch_entries(first_id, last_id)` returns the current entries in that id
    range, ordered by id. Returns a list of problem strings; empty means the
    sealed history is intact.
    """
    problems = []
    prev = GENESIS
    previous_last_id = 0

    for position, block in enumerate(blocks):
        label = f'block {block.get("block", position)}'

        if block.get('block') != position:
            problems.append(f'{label}: out of sequence (expected block {position}).')
        if block.get('prev') != prev:
            problems.append(f'{label}: chain broken - a seal record was removed, reordered or altered.')
        if block.get('first_id', 0) <= previous_last_id:
            problems.append(f'{label}: id range overlaps the previous block.')
        if block.get('keyed') and not key:
            problems.append(f'{label}: sealed with a key but no key was supplied to verify it.')
            prev = block.get('hash', prev)
            previous_last_id = block.get('last_id', previous_last_id)
            continue

        entries = fetch_entries(block['first_id'], block['last_id'])
        if len(entries) != block['count']:
            problems.append(
                f'{label}: expected {block["count"]} entries in ids '
                f'{block["first_id"]}-{block["last_id"]} but found {len(entries)} '
                '(entries deleted or inserted).')
        if block_hash(block.get('prev', ''), entries, key if block.get('keyed') else None) != block.get('hash'):
            problems.append(f'{label}: content does not match its seal (entries edited, deleted, inserted or reordered).')

        prev = block.get('hash', prev)
        previous_last_id = block.get('last_id', previous_last_id)

    if expected_last_hash is not None and (not blocks or blocks[-1].get('hash') != expected_last_hash):
        problems.append('Latest seal does not match the externally recorded hash (seal file truncated or replaced).')
    return problems


def dumps_block(block):
    """One line of the append-only seal file."""
    return json.dumps(block, sort_keys=True, separators=(',', ':'))


def loads_blocks(lines):
    """Parse seal-file lines; a malformed line is reported rather than skipped."""
    blocks, errors = [], []
    for number, line in enumerate(lines, start=1):
        line = line.strip()
        if not line:
            continue
        try:
            blocks.append(json.loads(line))
        except ValueError:
            errors.append(f'Seal file line {number} is not valid JSON.')
    return blocks, errors
