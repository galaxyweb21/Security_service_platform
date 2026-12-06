"""
Signal handlers for security events.

Wires up:

1. Failed login attempts  -> audit trail + live alert (throttled)
2. New incident           -> live alert
3. Person flagged wanted  -> live alert (on creation AND when an existing
                             record is later flagged)
4. Vehicle flagged stolen -> live alert (same)
5. Any flag changed outside the approval workflow -> audit + critical alert

Flag transitions: the original handlers only fired for newly *created* rows, so
flagging an existing person or vehicle - the normal workflow - never alerted
anyone. A pre_save hook now remembers the previous value and post_save compares.

Alerts are sent after the transaction commits, so a rolled-back save cannot
announce something that never happened.

Set GHANA_SECURITY_SUPPRESS_ALERTS=1 to silence broadcasts (bulk seeding). The
variable is read when each signal fires, not at import, so a management command
can set it after Django has started.
"""

import logging
import os

from django.contrib.auth.signals import user_login_failed
from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .audit import clean, log_event
from .net import get_client_ip

logger = logging.getLogger(__name__)


def alerts_suppressed():
    return os.environ.get('GHANA_SECURITY_SUPPRESS_ALERTS') == '1'


def _was_flagged(model, instance, field):
    """Was `field` already True in the database before this save?"""
    if instance.pk is None:
        return False
    return model.objects.filter(pk=instance.pk, **{field: True}).exists()


def _after_commit(func, *args):
    """Run a broadcast once the surrounding transaction commits; never raise."""
    def run():
        try:
            func(*args)
        except Exception:
            logger.exception('Failed to broadcast alert (%s)', getattr(func, '__name__', func))
    transaction.on_commit(run)


# ----------------------------------------------------------------------
# 1. Failed login attempts
# ----------------------------------------------------------------------

@receiver(user_login_failed)
def on_user_login_failed(sender, credentials, request=None, **kwargs):
    """
    Record failed logins. The password is never recorded - only the username
    and source IP - and the username is cleaned so it cannot forge audit fields.
    """
    from .auth_backends import is_locked

    username = clean((credentials or {}).get('username') or '(blank)', 150)
    ip = get_client_ip(request)
    locked = is_locked(username, ip)

    log_event(
        object_repr=f'FailedLogin[{username}]',
        changes_text=f'Failed login attempt | username={username} | ip={ip} | locked_out={locked}',
    )

    if alerts_suppressed():
        return
    try:
        from .alert_service import broadcast_alert, should_alert
        if should_alert(f'login-fail:{ip}', seconds=20):
            broadcast_alert(
                category='security',
                severity='warn',
                title='Account locked after repeated failures' if locked else f'Failed login — {username}',
                detail=f'Source IP: {ip}',
                metadata={'username': username, 'ip': ip, 'locked_out': locked},
            )
    except Exception:
        logger.exception('Failed to broadcast login failure alert')


# ----------------------------------------------------------------------
# 2. New incidents
# ----------------------------------------------------------------------

@receiver(post_save, sender='incidents.Incident')
def on_incident_saved(sender, instance, created, **kwargs):
    if not created or alerts_suppressed():
        return
    from .alert_service import alert_new_incident
    _after_commit(alert_new_incident, instance)


# ----------------------------------------------------------------------
# 3 + 4. Wanted / stolen flags
# ----------------------------------------------------------------------
# Flags are meant to change only through an approved FlagRequest
# (core/flag_service.py), which marks its save with flag_rules.applying_flag().
# Any other change is reported as an UnapprovedFlagChange: it is written to the
# audit trail and raised to security staff, because it means someone bypassed
# the four-eyes control (shell, admin, a bug, or a compromised account).

def _report_unapproved(kind, instance, changes):
    from .flag_rules import is_applying
    if not changes or is_applying() or alerts_suppressed():
        return
    summary = ', '.join(changes)
    log_event(
        object_repr=f'UnapprovedFlagChange[{kind}:{instance.pk}]',
        changes_text=f'Flag changed outside the approval workflow | kind={kind} | id={instance.pk} | changes={summary}',
    )
    try:
        from .alert_service import broadcast_alert, should_alert
        if should_alert(f'unapproved-flag:{kind}:{instance.pk}', seconds=60):
            def send():
                broadcast_alert(
                    category='security', severity='critical',
                    title=f'Flag changed WITHOUT approval — {kind} #{instance.pk}',
                    detail=summary,
                    metadata={'kind': kind, 'id': instance.pk, 'changes': changes},
                )
            _after_commit(send)
    except Exception:
        logger.exception('Failed to raise unapproved flag alert')


def _change(name, before, after):
    return f'{name}: {before} -> {after}' if before != after else None


@receiver(pre_save, sender='vehicles.Vehicle')
def remember_vehicle_flag(sender, instance, **kwargs):
    if alerts_suppressed():
        instance._was_stolen = instance._was_vehicle_wanted = False
        return
    instance._was_stolen = _was_flagged(sender, instance, 'is_stolen')
    instance._was_vehicle_wanted = _was_flagged(sender, instance, 'is_wanted')


@receiver(post_save, sender='vehicles.Vehicle')
def on_vehicle_saved(sender, instance, created, **kwargs):
    if alerts_suppressed():
        return
    was_stolen = getattr(instance, '_was_stolen', False)
    was_wanted = getattr(instance, '_was_vehicle_wanted', False)

    _report_unapproved('vehicle', instance, [c for c in (
        _change('is_stolen', was_stolen, instance.is_stolen),
        _change('is_wanted', was_wanted, instance.is_wanted),
    ) if c])

    if instance.is_stolen and not was_stolen:
        from .alert_service import alert_stolen_vehicle
        _after_commit(alert_stolen_vehicle, instance)


@receiver(pre_save, sender='identities.Person')
def remember_person_flag(sender, instance, **kwargs):
    instance._was_wanted = False if alerts_suppressed() else _was_flagged(sender, instance, 'is_wanted')


@receiver(post_save, sender='identities.Person')
def on_person_saved(sender, instance, created, **kwargs):
    if alerts_suppressed():
        return
    was_wanted = getattr(instance, '_was_wanted', False)

    _report_unapproved('person', instance, [c for c in (
        _change('is_wanted', was_wanted, instance.is_wanted),
    ) if c])

    if instance.is_wanted and not was_wanted:
        from .alert_service import alert_wanted_person
        _after_commit(alert_wanted_person, instance)
