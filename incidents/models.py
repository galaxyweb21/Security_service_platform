from django.conf import settings
from django.db import models
from django.contrib.auth.models import User
from auditlog.registry import auditlog
from auditlog.models import AuditlogHistoryField


class Incident(models.Model):
    """
    Tracks security incidents for predictive mapping.
    """
    INCIDENT_TYPES = [
        ('CRIME', 'Crime'),
        ('FIRE', 'Fire'),
        ('ACCIDENT', 'Traffic Accident'),
        ('MEDICAL', 'Medical Emergency'),
        ('SUSPICIOUS', 'Suspicious Activity'),
    ]

    SEVERITY_LEVELS = [
        ('LOW', 'Low'),
        ('MEDIUM', 'Medium'),
        ('HIGH', 'High'),
        ('CRITICAL', 'Critical'),
    ]

    incident_type = models.CharField(max_length=20, choices=INCIDENT_TYPES)
    severity = models.CharField(max_length=10, choices=SEVERITY_LEVELS)
    description = models.TextField()

    # Location (simplified - use GeoDjango in production)
    region = models.CharField(max_length=2)
    location_description = models.CharField(max_length=255)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)

    # Related records
    involved_persons = models.ManyToManyField(
        'identities.Person',
        blank=True,
        related_name='incidents'
    )
    involved_vehicles = models.ManyToManyField(
        'vehicles.Vehicle',
        blank=True,
        related_name='incidents'
    )

    # Status
    is_resolved = models.BooleanField(default=False)

    # Metadata
    reported_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True
    )
    reported_at = models.DateTimeField(auto_now_add=True)

    history = AuditlogHistoryField()

    class Meta:
        ordering = ['-reported_at']

    def __str__(self):
        return f"{self.get_incident_type_display()} - {self.location_description}"


auditlog.register(Incident)


class ResponseUnit(models.Model):
    """
    A station or vehicle that can respond to incidents (police, fire, ambulance).

    This is the registry dispatch recommendations use. Units are created and
    edited in the Django admin; their availability is changed through
    /api/units/{id}/status/ by the agency that owns them.
    """

    AGENCY_CHOICES = [
        ('POLICE', 'Ghana Police Service'),
        ('GNFS', 'Ghana National Fire Service'),
        ('AMBULANCE', 'National Ambulance Service'),
    ]
    STATUS_CHOICES = [
        ('AVAILABLE', 'Available'),
        ('BUSY', 'Busy'),
        ('OFFLINE', 'Offline'),
    ]

    code = models.CharField(max_length=40, unique=True, help_text='Stable identifier, e.g. POL-AS-KUMASI-01.')
    agency = models.CharField(max_length=10, choices=AGENCY_CHOICES, db_index=True)
    name = models.CharField(max_length=120)
    region = models.CharField(max_length=2)
    latitude = models.FloatField()
    longitude = models.FloatField()
    is_active = models.BooleanField(default=True, help_text='Untick to retire a unit without deleting it.')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='AVAILABLE')
    status_updated_at = models.DateTimeField(auto_now_add=True)
    status_updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    is_demo = models.BooleanField(default=False, help_text='Placeholder data, not a real station.')

    class Meta:
        ordering = ['agency', 'region', 'name']

    def __str__(self):
        return f'{self.name} ({self.code})'


auditlog.register(ResponseUnit)


class IncidentResponse(models.Model):
    """One unit's response to one incident: assigned, en route, on scene, cleared."""

    STATUS_CHOICES = [
        ('ASSIGNED', 'Assigned'),
        ('EN_ROUTE', 'En route'),
        ('ON_SCENE', 'On scene'),
        ('CLEARED', 'Cleared'),
        ('CANCELLED', 'Cancelled'),
    ]

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name='responses')
    unit = models.ForeignKey(ResponseUnit, on_delete=models.PROTECT, related_name='responses')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='ASSIGNED', db_index=True)
    note = models.CharField(max_length=200, blank=True)

    assigned_at = models.DateTimeField(auto_now_add=True)
    en_route_at = models.DateTimeField(null=True, blank=True)
    on_scene_at = models.DateTimeField(null=True, blank=True)
    cleared_at = models.DateTimeField(null=True, blank=True)

    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        ordering = ['-assigned_at']
        constraints = [
            models.UniqueConstraint(
                fields=['incident', 'unit'],
                condition=models.Q(status__in=['ASSIGNED', 'EN_ROUTE', 'ON_SCENE']),
                name='one_open_response_per_unit_and_incident'),
        ]

    def __str__(self):
        return f'{self.unit.code} -> incident {self.incident_id} ({self.status})'


auditlog.register(IncidentResponse)


class Camera(models.Model):
    """A street camera (or its edge detector) allowed to send detections."""

    code = models.CharField(max_length=40, unique=True, help_text='Stable identifier, e.g. CAM-ACC-0012.')
    name = models.CharField(max_length=120)
    region = models.CharField(max_length=2)
    latitude = models.FloatField()
    longitude = models.FloatField()
    is_active = models.BooleanField(default=True)
    key_hash = models.CharField(max_length=64, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    is_demo = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    # Where an authorised operator's browser can watch this camera (the platform never relays or stores video).
    view_url = models.CharField(max_length=300, blank=True)
    view_mode = models.CharField(max_length=10, default='mjpeg', choices=[('mjpeg', 'Live MJPEG stream'), ('snapshot', 'Refreshing still image')])

    class Meta:
        ordering = ['code']

    def __str__(self):
        return f'{self.code} - {self.name}'


class CameraEvent(models.Model):
    """
    One detection from a camera, waiting for an operator. Holds no video or
    images, only an optional link to where the footage is kept.
    """

    STATUS_CHOICES = [('PENDING', 'Awaiting review'), ('CONFIRMED', 'Confirmed'),
                      ('DISMISSED', 'Dismissed'), ('LINKED', 'Linked to incident')]

    camera = models.ForeignKey(Camera, on_delete=models.PROTECT, related_name='events')
    kind = models.CharField(max_length=24)
    confidence = models.FloatField()
    detected_at = models.DateTimeField()
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)
    track_id = models.CharField(max_length=40, blank=True, db_index=True)
    snapshot_ref = models.CharField(max_length=300, blank=True)
    sightings = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='PENDING', db_index=True)
    reviewed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=200, blank=True)
    incident = models.ForeignKey(Incident, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='camera_events')

    class Meta:
        ordering = ['-detected_at']
        indexes = [models.Index(fields=['camera', 'kind', 'status'], name='camevt_cam_kind_status_idx')]

    def __str__(self):
        return f'{self.kind} @ {self.camera.code} ({self.status})'


class UnitLocation(models.Model):
    """
    The latest position a responder chose to share for a unit, plus a short
    breadcrumb trail. Only the latest fix is kept (no long history); rows older
    than the retention period are deleted by `prune_unit_positions`.
    """

    unit = models.OneToOneField(ResponseUnit, on_delete=models.CASCADE, related_name='live_location')
    latitude = models.FloatField()
    longitude = models.FloatField()
    accuracy_m = models.FloatField(null=True, blank=True)
    speed_mps = models.FloatField(null=True, blank=True)
    heading = models.FloatField(null=True, blank=True)
    reported_at = models.DateTimeField()
    reported_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    trail = models.JSONField(default=list, blank=True)

    def __str__(self):
        return f'{self.unit.code} @ {self.latitude:.5f},{self.longitude:.5f}'



class FaceCase(models.Model):
    """
    A serious-crime search for one face. A person opens it, the platform lists POSSIBLE registry matches, a person confirms (or not),
    and tracking needs a second person's approval and stops by itself. See core/face_tracking.py for the limits.
    """
    STATUS_CHOICES = [('OPEN', 'Candidates listed'), ('CONFIRMED', 'Person confirmed by an officer'),
                      ('TRACK_REQUESTED', 'Waiting for approval to track'), ('TRACKING', 'Tracking approved'),
                      ('CLOSED', 'Closed')]
    case_ref = models.CharField(max_length=60)
    reason = models.CharField(max_length=300)
    incident = models.ForeignKey(Incident, on_delete=models.SET_NULL, null=True, blank=True, related_name='face_cases')
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    probe_hash = models.CharField(max_length=64)
    probe_embedding = models.JSONField()
    candidates = models.JSONField(default=list)           # [{id, score, band}] person ids; names are never stored here
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='OPEN', db_index=True)
    confirmed_person = models.ForeignKey('identities.Person', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    confirmed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirm_note = models.CharField(max_length=300, blank=True)
    track_requested_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    track_reason = models.CharField(max_length=300, blank=True)
    track_approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    track_approved_at = models.DateTimeField(null=True, blank=True)
    track_until = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return '%s (%s)' % (self.case_ref, self.status)


class FaceSighting(models.Model):
    """A face seen by a camera: the camera, the time and a 128-number embedding. No image, no name. Deleted after 24 hours."""
    camera = models.ForeignKey(Camera, on_delete=models.CASCADE, related_name='face_sightings')
    detected_at = models.DateTimeField(db_index=True)
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)
    embedding = models.JSONField()

    class Meta:
        ordering = ['-detected_at']


class CheckRequest(models.Model):
    """
    A unit sent to look at an unconfirmed camera alert or citizen report. It never creates an incident: the unit reports what it found
    and a dispatcher decides. The source is held by kind and id, with the place copied, so the check stays readable if the source is pruned.
    """
    STATUS_CHOICES = [('SENT', 'Sent'), ('EN_ROUTE', 'On the way'), ('AT_PLACE', 'At the place'), ('REPORTED', 'Reported back'), ('CANCELLED', 'Cancelled')]
    OUTCOME_CHOICES = [('REAL', 'Real'), ('FALSE_ALARM', 'False alarm'), ('UNCLEAR', 'Could not tell')]

    source_kind = models.CharField(max_length=6, db_index=True)           # CAMERA or REPORT
    source_id = models.PositiveIntegerField(db_index=True)
    place_label = models.CharField(max_length=200)
    latitude = models.FloatField()
    longitude = models.FloatField()
    unit = models.ForeignKey(ResponseUnit, on_delete=models.PROTECT, related_name='checks')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='SENT', db_index=True)
    outcome = models.CharField(max_length=12, choices=OUTCOME_CHOICES, blank=True)
    note = models.CharField(max_length=200, blank=True)                   # the dispatcher's instruction
    report_note = models.CharField(max_length=300, blank=True)            # what the unit saw
    sent_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')
    sent_at = models.DateTimeField(auto_now_add=True)
    en_route_at = models.DateTimeField(null=True, blank=True)
    at_place_at = models.DateTimeField(null=True, blank=True)
    reported_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    decision = models.CharField(max_length=7, blank=True)               # CONFIRM or DISMISS, once a dispatcher has acted on the report
    decided_at = models.DateTimeField(null=True, blank=True)
    incident = models.ForeignKey(Incident, null=True, blank=True, on_delete=models.SET_NULL, related_name='checks')

    class Meta:
        ordering = ['-sent_at']
        indexes = [models.Index(fields=['source_kind', 'source_id'], name='check_source_idx')]

    def __str__(self):
        return '%s -> %s (%s)' % (self.unit.code, self.place_label, self.status)
