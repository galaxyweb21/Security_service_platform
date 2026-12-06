"""
Compatibility layer for django-auditlog's LogEntry schema.

The free-text column of LogEntry is not the same in every django-auditlog
release:

    * some 3.x releases:  a `changes_text` TextField (plus `changes` JSON)
    * 2.x:                `changes` is a TextField holding a JSON string
    * 3.0 betas / 3.x:    `changes` is a JSONField, no `changes_text`

Hard-coding `changes_text` broke on installs without that column (every audit
write failed with "unexpected keyword arguments: 'changes_text'"). This module
looks at the real model once and does the right thing for whichever it finds.

Everything else in the project goes through these helpers; nothing outside
this file should name the column.
"""

import json

from auditlog.models import LogEntry
from django.db import models

DETAIL_KEY = 'detail'


def _field(name):
    try:
        return LogEntry._meta.get_field(name)
    except Exception:
        return None


def _detect():
    if _field('changes_text') is not None:
        return 'changes_text', 'text'
    changes = _field('changes')
    if changes is None:
        raise RuntimeError('Unsupported django-auditlog: LogEntry has neither changes_text nor changes')
    if isinstance(changes, models.JSONField):
        return 'changes', 'json'
    return 'changes', 'jsontext'      # TextField holding a JSON document


FIELD, MODE = _detect()


def text_kwargs(text):
    """Keyword arguments that store `text` in a new LogEntry."""
    text = text or ''
    if MODE == 'text':
        return {FIELD: text}
    if MODE == 'json':
        return {FIELD: {DETAIL_KEY: text}}
    return {FIELD: json.dumps({DETAIL_KEY: text})}


def _parse(raw):
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except ValueError:
            return raw
    return raw


def read_text(entry):
    """The human-readable detail line of an entry, whatever the schema."""
    value = getattr(entry, FIELD, None)
    if MODE == 'text':
        return value or ''
    parsed = _parse(value)
    if isinstance(parsed, dict):
        detail = parsed.get(DETAIL_KEY)
        if isinstance(detail, str):
            return detail
        return json.dumps(parsed, sort_keys=True, default=str)
    return '' if parsed in (None, '', {}) else str(parsed)


def raw_text(entry):
    """The stored value as a stable string (this is what gets sealed)."""
    value = getattr(entry, FIELD, None)
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True, default=str)


def searchable_field():
    """Name of a column that supports case-insensitive text search, or None."""
    return FIELD if MODE in ('text', 'jsontext') else None
