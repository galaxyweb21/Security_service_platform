"""
Django glue for core/audit_chain.py: read the audit table, keep the seal file.

The seal file (settings.AUDIT_SEAL_FILE) is append-only JSON lines, one block
per line. Keep it - and a copy of the newest block hash - somewhere the
application and its database administrators cannot quietly rewrite.
"""

import os
from datetime import timedelta, timezone as dt_timezone

from auditlog.models import LogEntry

from .auditlog_compat import raw_text
from django.conf import settings
from django.utils import timezone

from .audit_chain import GENESIS, dumps_block, loads_blocks, make_block, verify_chain

try:                                    # POSIX only; harmless to skip elsewhere
    import fcntl
except ImportError:                     # pragma: no cover
    fcntl = None


def seal_path():
    return str(getattr(settings, 'AUDIT_SEAL_FILE', settings.BASE_DIR / 'audit_seals.jsonl'))


def seal_key():
    return getattr(settings, 'AUDIT_SEAL_KEY', '') or None


def entry_to_dict(entry):
    """The fields that are sealed. Timestamps are normalised to UTC."""
    return {
        'id': entry.id,
        'timestamp': entry.timestamp.astimezone(dt_timezone.utc).isoformat(),
        'actor_id': entry.actor_id,
        'action': entry.action,
        'content_type_id': entry.content_type_id,
        'object_pk': entry.object_pk,
        'object_repr': entry.object_repr,
        'changes_text': raw_text(entry),
    }


def read_blocks(path=None):
    """Return (blocks, errors) from the seal file; a missing file is an empty chain."""
    try:
        with open(path or seal_path(), encoding='utf-8') as handle:
            return loads_blocks(handle.readlines())
    except FileNotFoundError:
        return [], []


def fetch_entries(first_id, last_id):
    qs = LogEntry.objects.filter(id__gte=first_id, id__lte=last_id).order_by('id')
    return [entry_to_dict(e) for e in qs]


def seal_new_entries(max_entries=5000, path=None):
    """
    Seal audit entries added since the last block. Returns the new block, or None
    if there was nothing to seal.

    Only entries older than AUDIT_SEAL_SETTLE_SECONDS are sealed. Database ids are
    handed out before a transaction commits, so a row with a LOWER id can become
    visible AFTER a higher one has already been sealed; waiting a short while
    keeps every sealed id range complete and avoids false tamper alarms.
    """
    path = path or seal_path()
    settle = int(getattr(settings, 'AUDIT_SEAL_SETTLE_SECONDS', 60))
    cutoff = timezone.now() - timedelta(seconds=settle)

    with open(path, 'a+', encoding='utf-8') as handle:
        if fcntl:
            fcntl.flock(handle, fcntl.LOCK_EX)         # one sealer at a time
        handle.seek(0)
        blocks, errors = loads_blocks(handle.readlines())
        if errors:
            raise RuntimeError('Seal file is damaged; refusing to extend it: ' + '; '.join(errors))

        last = blocks[-1] if blocks else None
        qs = LogEntry.objects.order_by('id')
        if last:
            qs = qs.filter(id__gt=last['last_id'])

        entries = []
        for entry in qs[:max_entries]:
            if entry.timestamp > cutoff:
                break                                  # still settling; seal it next time
            entries.append(entry_to_dict(entry))
        if not entries:
            return None

        block = make_block(
            index=len(blocks),
            prev_hash=last['hash'] if last else GENESIS,
            entries=entries,
            sealed_at=timezone.now().astimezone(dt_timezone.utc).isoformat(),
            key=seal_key(),
        )
        handle.write(dumps_block(block) + '\n')
        handle.flush()
        os.fsync(handle.fileno())
        return block


def verify_trail(expected_last_hash=None, path=None):
    """
    Verify the whole sealed history. Returns a dict suitable for an API response
    or command output.
    """
    blocks, errors = read_blocks(path)
    problems = list(errors)
    problems += verify_chain(blocks, fetch_entries, key=seal_key(),
                             expected_last_hash=expected_last_hash)

    last_sealed_id = blocks[-1]['last_id'] if blocks else 0
    return {
        'intact': not problems,
        'blocks': len(blocks),
        'sealed_entries': sum(b.get('count', 0) for b in blocks),
        'unsealed_entries': LogEntry.objects.filter(id__gt=last_sealed_id).count(),
        'latest_hash': blocks[-1]['hash'] if blocks else None,
        'keyed': bool(seal_key()),
        'problems': problems,
    }
