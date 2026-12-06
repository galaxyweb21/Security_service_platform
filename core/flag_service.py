"""
Database side of the wanted/stolen flag approval workflow.
The rules themselves live in core/flag_rules.py (pure, unit-tested).

All state changes happen inside a transaction with the target row locked, so two
supervisors approving at once, or a request racing with a clear, cannot leave the
flag and the request history disagreeing.
"""

import logging

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from identities.models import Person
from vehicles.models import Vehicle

from . import flag_rules as rules
from .audit import clean, log_event
from .models import FlagRequest
from .net import mask_pin

logger = logging.getLogger(__name__)

# flag type -> (model, field on that model)
TARGETS = {
    rules.PERSON_WANTED: (Person, 'is_wanted'),
    rules.VEHICLE_STOLEN: (Vehicle, 'is_stolen'),
    rules.VEHICLE_WANTED: (Vehicle, 'is_wanted'),
}


class FlagError(Exception):
    """A request or decision was refused. `errors` is a list of messages."""

    def __init__(self, errors, status=400):
        super().__init__('; '.join(errors))
        self.errors = errors
        self.status = status


def target_model(flag_type):
    return TARGETS[flag_type][0]


def describe_target(flag_request):
    """Short, PIN-masked label used in audit lines and alerts."""
    if flag_request.person_id:
        person = flag_request.person
        return f'{person.full_name} ({mask_pin(person.ghana_card_pin)})'
    return flag_request.vehicle.registration_number


def _field(flag_type):
    return TARGETS[flag_type][1]


def _lock_target(flag_type, target_id):
    model, _ = TARGETS[flag_type]
    try:
        return model.objects.select_for_update().get(pk=target_id)
    except model.DoesNotExist:
        raise FlagError(['No such person or vehicle.'], status=404)


def _audit(name, flag_request, actor, **fields):
    text = ' | '.join(
        [f'{name} | request={flag_request.pk} | type={flag_request.flag_type} | '
         f'action={flag_request.action} | target={clean(describe_target(flag_request), 120)}']
        + [f'{k}={clean(v, 300)}' for k, v in fields.items()]
    )
    log_event(f'{name}[{flag_request.pk}]', text, actor=actor)


def _notify(flag_request, title, severity='info'):
    from .signals import alerts_suppressed
    if alerts_suppressed():
        return
    from .alert_service import broadcast_alert

    def send():
        try:
            broadcast_alert(
                category='flag_request', severity=severity, title=title,
                detail=f'{describe_target(flag_request)} | request #{flag_request.pk}',
                metadata={'request_id': flag_request.pk, 'flag_type': flag_request.flag_type,
                          'action': flag_request.action, 'status': flag_request.status},
            )
        except Exception:
            logger.exception('Failed to broadcast flag request alert')

    transaction.on_commit(send)


# ----------------------------------------------------------------------
# Submit
# ----------------------------------------------------------------------

@transaction.atomic
def submit(user, flag_type, action, target_id, reason, authority_reference='', review_by=None):
    """Create a PENDING request. Raises FlagError if it should not be accepted."""
    if flag_type not in TARGETS:
        raise FlagError([f'flag_type must be one of: {", ".join(rules.FLAG_TYPES)}.'])

    target = _lock_target(flag_type, target_id)
    now = timezone.now()
    errors = rules.validate_new_request(
        flag_type, action, reason, authority_reference, review_by, now,
        currently_flagged=getattr(target, _field(flag_type)),
    )
    if errors:
        raise FlagError(errors)

    pending = FlagRequest.objects.filter(
        flag_type=flag_type, status=rules.PENDING,
        **({'person': target} if flag_type == rules.PERSON_WANTED else {'vehicle': target}),
    ).exists()
    if pending:
        raise FlagError(['A request for this flag is already awaiting a decision.'], status=409)

    flag_request = FlagRequest.objects.create(
        flag_type=flag_type, action=action,
        person=target if flag_type == rules.PERSON_WANTED else None,
        vehicle=None if flag_type == rules.PERSON_WANTED else target,
        reason=reason.strip(), authority_reference=(authority_reference or '').strip(),
        review_by=review_by if action == rules.SET else None,
        requested_by=user,
    )
    _audit('FlagRequested', flag_request, user,
           authority=flag_request.authority_reference, review_by=review_by or '-')
    _notify(flag_request, f'Flag approval needed — {flag_request.get_action_display().lower()}')
    return flag_request


# ----------------------------------------------------------------------
# Decide / withdraw
# ----------------------------------------------------------------------

@transaction.atomic
def decide(user, request_id, approve, note=''):
    """Approve (and apply) or reject a request. Raises FlagError when not allowed."""
    try:
        flag_request = FlagRequest.objects.select_for_update().get(pk=request_id)
    except FlagRequest.DoesNotExist:
        raise FlagError(['No such request.'], status=404)

    problem = rules.check_decision(
        flag_request.requested_by_id, user.id, flag_request.status, approve, note)
    if problem:
        raise FlagError([problem], status=409 if 'already' in problem else 403)

    now = timezone.now()
    if approve:
        target = _lock_target(flag_request.flag_type, flag_request.person_id or flag_request.vehicle_id)
        field = _field(flag_request.flag_type)
        want = flag_request.action == rules.SET
        if getattr(target, field) == want:
            raise FlagError(['The flag already has the requested value; reject this request instead.'], status=409)
        if flag_request.action == rules.SET and flag_request.review_by and flag_request.review_by <= now:
            raise FlagError(['The review date has already passed; ask for a new request.'], status=409)

        setattr(target, field, want)
        update_fields = [field] + (['updated_at'] if isinstance(target, Person) else [])
        with rules.applying_flag():
            target.save(update_fields=update_fields)
        flag_request.status = rules.APPROVED
    else:
        flag_request.status = rules.REJECTED

    flag_request.decided_by = user
    flag_request.decided_at = now
    flag_request.decision_note = (note or '').strip()
    flag_request.save(update_fields=['status', 'decided_by', 'decided_at', 'decision_note'])

    _audit('FlagDecision', flag_request, user, outcome=flag_request.status, note=flag_request.decision_note or '-')
    _notify(flag_request, f'Flag request {flag_request.status.lower()}')
    return flag_request


@transaction.atomic
def cancel(user, request_id):
    try:
        flag_request = FlagRequest.objects.select_for_update().get(pk=request_id)
    except FlagRequest.DoesNotExist:
        raise FlagError(['No such request.'], status=404)

    problem = rules.check_cancel(flag_request.requested_by_id, user.id, flag_request.status)
    if problem:
        raise FlagError([problem], status=403 if 'Only' in problem else 409)

    flag_request.status = rules.CANCELLED
    flag_request.decided_by = user
    flag_request.decided_at = timezone.now()
    flag_request.save(update_fields=['status', 'decided_by', 'decided_at'])
    _audit('FlagWithdrawn', flag_request, user)
    return flag_request


# ----------------------------------------------------------------------
# Lapse and reconciliation
# ----------------------------------------------------------------------

def _latest_approved(flag_type, target):
    qs = FlagRequest.objects.filter(flag_type=flag_type, status=rules.APPROVED)
    qs = qs.filter(person=target) if flag_type == rules.PERSON_WANTED else qs.filter(vehicle=target)
    return qs.order_by('-decided_at', '-id').first()


def lapse_expired(now=None):
    """
    Clear flags whose approved review date has passed. Returns the list of
    FlagRequests that lapsed. Safe to run repeatedly (cron).

    Only the newest approved request for a target counts: a flag that was cleared
    and re-set since is governed by its latest approval, not an older expiry.
    """
    now = now or timezone.now()
    due = FlagRequest.objects.filter(
        status=rules.APPROVED, action=rules.SET, lapsed_at__isnull=True, review_by__lte=now)

    lapsed = []
    for flag_request in due.select_related('person', 'vehicle'):
        with transaction.atomic():
            flag_request = FlagRequest.objects.select_for_update().get(pk=flag_request.pk)
            if flag_request.lapsed_at is not None:
                continue
            target = _lock_target(flag_request.flag_type, flag_request.person_id or flag_request.vehicle_id)
            latest = _latest_approved(flag_request.flag_type, target)
            if latest is None or latest.pk != flag_request.pk:
                continue                                    # superseded by a later decision
            field = _field(flag_request.flag_type)
            if getattr(target, field):
                setattr(target, field, False)
                update_fields = [field] + (['updated_at'] if isinstance(target, Person) else [])
                with rules.applying_flag():
                    target.save(update_fields=update_fields)
            flag_request.lapsed_at = now
            flag_request.save(update_fields=['lapsed_at'])
            _audit('FlagLapsed', flag_request, None, review_by=flag_request.review_by)
            _notify(flag_request, 'Flag lapsed — review date passed', severity='warn')
            lapsed.append(flag_request)
    return lapsed


def unbacked_flags():
    """
    Flags that are set but have no approved SET request behind them (legacy data,
    seed data, or a change made outside the workflow). Oversight should expect
    this list to be empty in production.
    """
    found = []
    for flag_type, (model, field) in TARGETS.items():
        approved_sets = FlagRequest.objects.filter(
            flag_type=flag_type, status=rules.APPROVED, action=rules.SET)
        if flag_type == rules.PERSON_WANTED:
            backed = approved_sets.values('person_id')
            qs = model.objects.filter(**{field: True}).exclude(pk__in=backed)
        else:
            backed = approved_sets.values('vehicle_id')
            qs = model.objects.filter(**{field: True}).exclude(pk__in=backed)
        for target in qs:
            label = (mask_pin(target.ghana_card_pin) if isinstance(target, Person)
                     else target.registration_number)
            found.append({'flag_type': flag_type, 'target_id': target.pk, 'target': label})
    return found


def pending_count():
    return FlagRequest.objects.filter(status=rules.PENDING).count()


# Query helper for the API: officers see their own requests, privileged roles see all.
def visible_to(user, see_all):
    qs = FlagRequest.objects.select_related('person', 'vehicle', 'requested_by', 'decided_by')
    return qs if see_all else qs.filter(Q(requested_by=user))
