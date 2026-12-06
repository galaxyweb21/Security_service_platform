"""
Rules for wanted / stolen flag requests. Pure Python (no Django).

Why this exists: flagging someone as wanted, or a vehicle as stolen, changes how
every officer treats them. A wrong or malicious flag is a real harm to a real
person, so the platform does not let one officer set a flag alone:

  1. An officer REQUESTS a flag, giving a reason and an authority reference
     (case number / warrant) and a review date.
  2. A DIFFERENT person, holding the supervisor role, APPROVES or REJECTS it.
     (Four eyes: nobody can approve their own request, superusers included.)
  3. An approved flag lapses on its review date unless it is renewed with a fresh
     request, so nobody stays flagged forever by oversight.
  4. Clearing a flag follows the same two-step path.

Everything is written to the audit trail. See core/flag_service.py for the
database side.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import timedelta

PERSON_WANTED = 'PERSON_WANTED'
VEHICLE_STOLEN = 'VEHICLE_STOLEN'
VEHICLE_WANTED = 'VEHICLE_WANTED'
FLAG_TYPES = (PERSON_WANTED, VEHICLE_STOLEN, VEHICLE_WANTED)

SET, CLEAR = 'SET', 'CLEAR'
ACTIONS = (SET, CLEAR)

PENDING, APPROVED, REJECTED, CANCELLED = 'PENDING', 'APPROVED', 'REJECTED', 'CANCELLED'

MIN_REASON_CHARS = 20
MIN_AUTHORITY_CHARS = 4
MIN_REJECTION_NOTE_CHARS = 10

# Longest a flag may stand before it must be renewed, by type.
MAX_REVIEW_DAYS = {PERSON_WANTED: 90, VEHICLE_STOLEN: 180, VEHICLE_WANTED: 90}


# ----------------------------------------------------------------------
# "Applying an approved flag" marker
# ----------------------------------------------------------------------
# Signals use this to tell an approved change from someone editing the flag
# directly (shell, admin, a bug), which must raise an alarm.

_applying = ContextVar('gsp_applying_flag', default=False)


@contextmanager
def applying_flag():
    token = _applying.set(True)
    try:
        yield
    finally:
        _applying.reset(token)


def is_applying():
    return _applying.get()


# ----------------------------------------------------------------------
# Validation
# ----------------------------------------------------------------------

def validate_new_request(flag_type, action, reason, authority_reference,
                         review_by, now, currently_flagged):
    """
    Return a list of error strings for a proposed request (empty = acceptable).

    `currently_flagged` is the live state of the flag on the target.
    """
    errors = []
    if flag_type not in FLAG_TYPES:
        errors.append(f'flag_type must be one of: {", ".join(FLAG_TYPES)}.')
    if action not in ACTIONS:
        errors.append(f'action must be one of: {", ".join(ACTIONS)}.')
    if errors:
        return errors

    if len((reason or '').strip()) < MIN_REASON_CHARS:
        errors.append(f'A reason of at least {MIN_REASON_CHARS} characters is required.')

    if action == SET:
        if currently_flagged:
            errors.append('This flag is already set.')
        if len((authority_reference or '').strip()) < MIN_AUTHORITY_CHARS:
            errors.append('An authority reference (case number or warrant) is required to set a flag.')
        limit = MAX_REVIEW_DAYS[flag_type]
        if review_by is None:
            errors.append(f'A review date is required (at most {limit} days ahead).')
        elif review_by <= now:
            errors.append('The review date must be in the future.')
        elif review_by > now + timedelta(days=limit):
            errors.append(f'The review date may be at most {limit} days ahead for this flag type.')
    else:
        if not currently_flagged:
            errors.append('This flag is not set, so there is nothing to clear.')
    return errors


def check_decision(requester_id, decider_id, status, approve, note):
    """
    Whether a decision may proceed. Returns None if allowed, else an error string.
    """
    if status != PENDING:
        return f'This request is already {status.lower()}.'
    if requester_id == decider_id:
        return 'You cannot decide your own request; a second person must review it.'
    if not approve and len((note or '').strip()) < MIN_REJECTION_NOTE_CHARS:
        return f'Say why you are rejecting it (at least {MIN_REJECTION_NOTE_CHARS} characters).'
    return None


def check_cancel(requester_id, user_id, status):
    if status != PENDING:
        return f'This request is already {status.lower()}.'
    if requester_id != user_id:
        return 'Only the person who made the request can withdraw it.'
    return None


def has_lapsed(review_by, now):
    """An approved SET flag lapses once its review date passes."""
    return review_by is not None and review_by <= now
