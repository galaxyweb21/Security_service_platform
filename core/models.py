"""
Persistent storage for alert events.

Every call to broadcast_alert() writes one AlertEvent row. The
WebSocket consumer queries this table on connect to replay the most
recent alerts, so a browser refresh does not clear the Live Alert Feed.

Retention: a management command (prune_alert_events) removes rows
older than N days. Not registered with auditlog because alert
history is already a log of its own.
"""

from auditlog.registry import auditlog
from django.conf import settings
from django.db import models


class AlertEvent(models.Model):
    """
    One broadcast alert.

    This table is separate from the audit trail (auditlog.LogEntry):
    the audit trail records who changed what data, while AlertEvent
    records what was pushed to operators' screens.
    """

    CATEGORY_CHOICES = [
        ('incident',    'Incident'),
        ('vehicle',     'Vehicle'),
        ('person',      'Person'),
        ('face_query',  'Face Query'),
        ('face_match',  'Face Match'),
        ('security',    'Security'),
        ('flag_request', 'Flag Request'),
        ('demo',        'Demo'),
        ('general',     'General'),
    ]

    SEVERITY_CHOICES = [
        ('info',     'Info'),
        ('warn',     'Warning'),
        ('critical', 'Critical'),
    ]

    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    severity = models.CharField(max_length=10, choices=SEVERITY_CHOICES)
    title = models.CharField(max_length=255)
    detail = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['-created_at']),
        ]

    def __str__(self):
        return f'[{self.category}/{self.severity}] {self.title}'

    def to_payload(self):
        """Convert to the JSON payload the WebSocket consumer sends."""
        return {
            'type': 'alert',
            'category': self.category,
            'severity': self.severity,
            'title': self.title,
            'detail': self.detail,
            'timestamp': self.created_at.isoformat(),
            'metadata': {**(self.metadata or {}), 'replayed': True},
        }


class FlagRequest(models.Model):
    """
    A request to set or clear a wanted/stolen flag, and what was decided.

    Flags on Person and Vehicle are only changed by approving one of these
    (core/flag_service.py), never edited directly. Rows are never deleted, so
    the history of who asked, who decided and why stays complete.
    """

    FLAG_TYPE_CHOICES = [
        ('PERSON_WANTED', 'Person wanted'),
        ('VEHICLE_STOLEN', 'Vehicle stolen'),
        ('VEHICLE_WANTED', 'Vehicle wanted'),
    ]
    ACTION_CHOICES = [('SET', 'Set flag'), ('CLEAR', 'Clear flag')]
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
        ('CANCELLED', 'Withdrawn'),
    ]

    flag_type = models.CharField(max_length=20, choices=FLAG_TYPE_CHOICES)
    action = models.CharField(max_length=5, choices=ACTION_CHOICES)

    person = models.ForeignKey(
        'identities.Person', null=True, blank=True,
        on_delete=models.PROTECT, related_name='flag_requests')
    vehicle = models.ForeignKey(
        'vehicles.Vehicle', null=True, blank=True,
        on_delete=models.PROTECT, related_name='flag_requests')

    reason = models.TextField()
    authority_reference = models.CharField(
        max_length=100, blank=True,
        help_text='Case number or warrant reference. Required to set a flag.')
    review_by = models.DateTimeField(
        null=True, blank=True,
        help_text='An approved flag lapses on this date unless renewed.')

    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='PENDING', db_index=True)

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.PROTECT, related_name='+')
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    lapsed_at = models.DateTimeField(
        null=True, blank=True,
        help_text='Set when the flag was cleared automatically after its review date.')

    class Meta:
        ordering = ['-requested_at']
        constraints = [
            models.CheckConstraint(
                check=(
                    (models.Q(person__isnull=False) & models.Q(vehicle__isnull=True))
                    | (models.Q(person__isnull=True) & models.Q(vehicle__isnull=False))
                ),
                name='flagrequest_exactly_one_target',
            ),
        ]

    def __str__(self):
        return f'{self.get_action_display()} {self.get_flag_type_display()} #{self.pk} [{self.status}]'

    @property
    def target(self):
        return self.person if self.person_id else self.vehicle


auditlog.register(FlagRequest)


class TotpDevice(models.Model):
    """
    A user's authenticator-app enrolment for two-factor sign-in.

    `confirmed` stays False until the user proves the app works by entering a
    first code. `last_used_step` blocks code replay. Backup codes are stored
    only as salted-prefix SHA-256 hashes and are removed when used.
    Not registered with auditlog: it holds secrets. Setup, verification and
    failures are written to the audit trail by the views instead.
    """

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name='totp_device')
    secret = models.CharField(max_length=64)
    confirmed = models.BooleanField(default=False)
    last_used_step = models.BigIntegerField(default=0)
    backup_hashes = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return 'TOTP for %s (%s)' % (self.user, 'active' if self.confirmed else 'pending')
