from django.conf import settings
from django.db import models
from django.contrib.auth.models import User
from auditlog.models import AuditlogHistoryField
from auditlog.registry import auditlog


class CitizenProfile(models.Model):
    """
    A member of the public who registered to report incidents.

    Personal data is kept to the minimum needed: name, phone, and a keyed hash plus
    last four characters of the card number (never the number itself).
    """

    ID_TYPE_CHOICES = [('GHANA_CARD', 'Ghana Card'), ('ECOWAS_CARD', 'ECOWAS card')]
    STATUS_CHOICES = [('ACTIVE', 'Active'), ('SUSPENDED', 'Suspended'), ('CLOSED', 'Closed')]
    VERIFICATION_CHOICES = [('UNVERIFIED', 'Self-declared, not verified'), ('VERIFIED', 'Verified with issuer')]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='citizen_profile')
    full_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=16, unique=True, null=True)
    phone_verified_at = models.DateTimeField(null=True, blank=True)

    id_type = models.CharField(max_length=12, choices=ID_TYPE_CHOICES)
    id_country = models.CharField(max_length=3)
    id_hash = models.CharField(max_length=64, unique=True, null=True)
    id_last4 = models.CharField(max_length=4, blank=True)
    id_verification = models.CharField(max_length=10, choices=VERIFICATION_CHOICES, default='UNVERIFIED')

    consent_at = models.DateTimeField()
    consent_version = models.CharField(max_length=20)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='ACTIVE')
    status_note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Citizen #{self.pk}'

    @property
    def is_verified(self):
        return self.phone_verified_at is not None


class PhoneOtp(models.Model):
    """A one-time code sent by SMS. Only a keyed hash of the code is stored."""

    profile = models.ForeignKey(CitizenProfile, on_delete=models.CASCADE, related_name='otps')
    code_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']


class CitizenReport(models.Model):
    """
    An unverified tip from a citizen. Dispatchers acknowledge, reject, or promote it
    to a real Incident.
    """

    STATUS_CHOICES = [
        ('NEW', 'Received'),
        ('ACKNOWLEDGED', 'Acknowledged by responders'),
        ('PROMOTED', 'Opened as an incident'),
        ('REJECTED', 'Not actioned'),
    ]
    SOURCE_CHOICES = [('GPS', 'Phone location'), ('PIN', 'Pin on map'), ('ADDRESS', 'Written place')]

    reference = models.CharField(max_length=12, unique=True)
    reporter = models.ForeignKey(CitizenProfile, on_delete=models.SET_NULL, null=True, related_name='reports')
    client_token = models.CharField(max_length=40, blank=True, help_text='Stops a retried submission creating a duplicate.')

    category = models.CharField(max_length=20)
    description = models.TextField()
    is_emergency = models.BooleanField(default=False)
    anonymous_to_responders = models.BooleanField(default=False)

    location_source = models.CharField(max_length=7, choices=SOURCE_CHOICES)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    accuracy_m = models.FloatField(null=True, blank=True)
    region = models.CharField(max_length=2)
    address_hint = models.CharField(max_length=200, blank=True)

    triage = models.JSONField(default=dict, blank=True)
    suggested_severity = models.CharField(max_length=10, blank=True)

    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='NEW', db_index=True)
    duplicate_of = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='corroborations')
    corroboration_count = models.PositiveIntegerField(default=0)
    incident = models.ForeignKey('incidents.Incident', null=True, blank=True, on_delete=models.SET_NULL, related_name='citizen_reports')

    public_note = models.CharField(max_length=300, blank=True, help_text='Shown to the citizen.')
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    handled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    history = AuditlogHistoryField()

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['reporter', 'client_token'], condition=~models.Q(client_token=''),
                                    name='uniq_report_client_token'),
        ]

    def __str__(self):
        return self.reference


class ReportPhoto(models.Model):
    """One cleaned photo (re-encoded JPEG, no metadata) attached to a citizen report. Kept in the database, never on a public path."""

    report = models.ForeignKey(CitizenReport, on_delete=models.CASCADE, related_name='photos')
    data = models.BinaryField()
    sha256 = models.CharField(max_length=64)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'photo {self.pk} of {self.report_id}'


auditlog.register(CitizenReport)
