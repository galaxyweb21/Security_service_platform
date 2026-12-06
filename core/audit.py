"""
One place to write audit-trail entries.

Before this module existed, the same LogEntry.objects.create(...) block was
copy-pasted into the middleware, the signal handlers and both face views.

Entries are written as django-auditlog ACCESS records. The `object_repr`
prefix ("FaceMatch[", "PersonLookup[", ...) is what the dashboard and the
/api/audit/ endpoint filter on, so keep prefixes stable.
"""

import logging

from auditlog.models import LogEntry
from django.contrib.contenttypes.models import ContentType

from .auditlog_compat import text_kwargs
from .net import get_client_ip

logger = logging.getLogger(__name__)


def clean(value, limit=300):
    """
    Make operator-supplied text safe to embed in an audit line.

    Audit lines use ' | ' as a field separator; without this an operator could
    type "x | user=someone_else" into a free-text field and forge a field.
    """
    text = ' '.join(str(value if value is not None else '').split())
    return text.replace('|', '/')[:limit]


def log_event(object_repr, changes_text, actor=None):
    """Write one ACCESS entry. Never raises: auditing must not break a request."""
    if actor is not None and not getattr(actor, 'is_authenticated', False):
        actor = None
    try:
        LogEntry.objects.create(
            content_type=ContentType.objects.get_for_model(LogEntry),
            object_pk='0',
            object_repr=object_repr[:200],
            action=LogEntry.Action.ACCESS,
            actor=actor,
            **text_kwargs(changes_text),
        )
        return True
    except Exception:
        logger.exception('Failed to write audit entry: %s', object_repr)
        return False


def log_access(request, kind, subject, detail='', /, **fields):
    """
    Record that the request's user read or looked up something.

        log_access(request, 'PersonLookup', 'GHA-*****6789-0',
                   pin_sha256='...', results=1)

    The audit line always carries the user, the source IP and the HTTP route.
    Each keyword field is cleaned on its own and written as ` | name=value`, so
    free text cannot forge or hide another field. `detail` is free text; it is
    cleaned as a whole (any '|' becomes '/').

    The four leading parameters are positional-only so a keyword field may be
    called `kind`, `subject` or `detail` without colliding with them.
    """
    user = request.user if request.user.is_authenticated else None
    text = (
        '{kind} | user={user} | ip={ip} | route={method} {path}'.format(
            kind=clean(kind, 60),
            user=user.username if user else 'anonymous',
            ip=get_client_ip(request),
            method=request.method,
            path=clean(request.path, 200),
        )
    )
    if detail:
        text += ' | ' + clean(detail, 400)
    for name, value in fields.items():
        text += ' | {}={}'.format(clean(name, 40), clean(value, 400))
    return log_event('{}[{}]'.format(clean(kind, 60), clean(subject, 100)), text, actor=user)
