from django.db import models
from auditlog.registry import auditlog
from auditlog.models import AuditlogHistoryField


class Person(models.Model):
    """
    Simulates a person record from NIA database.
    In production, this would query NIA's IVSP.
    """
    GENDER_CHOICES = [
        ('M', 'Male'),
        ('F', 'Female'),
    ]

    REGION_CHOICES = [
        ('GA', 'Greater Accra'),
        ('AS', 'Ashanti'),
        ('WR', 'Western'),
        ('ER', 'Eastern'),
        ('NR', 'Northern'),
        ('VR', 'Volta'),
        ('CR', 'Central'),
        ('UE', 'Upper East'),
        ('UW', 'Upper West'),
        ('BA', 'Bono'),
        ('AH', 'Ahafo'),
        ('BO', 'Bono East'),
        ('OT', 'Oti'),
        ('NE', 'North East'),
        ('SA', 'Savannah'),
        ('WE', 'Western North'),
    ]

    # Core identity fields (simulating Ghana Card)
    ghana_card_pin = models.CharField(
        max_length=15,
        unique=True,
        help_text="Format: GHA-XXXXXXXXX-X"
    )
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    date_of_birth = models.DateField()
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES)
    region = models.CharField(max_length=2, choices=REGION_CHOICES)
    hometown = models.CharField(max_length=100, blank=True)

    # Status fields
    is_wanted = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)

    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Audit history
    history = AuditlogHistoryField()

    class Meta:
        ordering = ['last_name', 'first_name']

    def __str__(self):
        return f"{self.first_name} {self.last_name} ({self.ghana_card_pin})"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"


# Register with auditlog for tamper-evident logging
auditlog.register(Person)

# ----------------------------------------------------------------------
# Synthetic face embeddings
# ----------------------------------------------------------------------

import random as _random


class FaceEmbedding(models.Model):
    """
    Synthetic face embedding associated with a Person.

    IMPORTANT: Embeddings in this table are NOT derived from any real
    person's face. They are procedurally generated from random seeds
    for the demo. Production deployment would replace this with an
    integration to NIA's Identity Verification System Platform (IVSP)
    under L.I. 2523.
    """

    person = models.OneToOneField(
        'identities.Person',
        on_delete=models.CASCADE,
        related_name='face_embedding',
    )
    embedding = models.JSONField(
        help_text='128-float synthetic embedding vector.',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    is_synthetic = models.BooleanField(
        default=True,
        help_text='True for demo data; must be False only after NIA authorization.',
    )

    history = AuditlogHistoryField()

    class Meta:
        verbose_name = 'Face Embedding (Synthetic)'
        verbose_name_plural = 'Face Embeddings (Synthetic)'

    def __str__(self):
        return f'Embedding for {self.person.full_name}'


auditlog.register(FaceEmbedding)


def generate_synthetic_embedding(seed=None):
    """
    Generate a deterministic 128-float embedding from a seed.

    Used to populate the demo database with fake face representations
    that are internally consistent but not derived from any real image.
    """
    rng = _random.Random(seed)
    return [rng.uniform(0.0, 1.0) for _ in range(128)]


class RegistryDetail(models.Model):
    """
    Everything a national ID registry holds about a person beyond the core card fields, SYNTHETIC in this build.
    Stands in for what NIA captured at enrolment: home address, digital address, contact, fingerprint enrolment and photo.
    No real fingerprint or photo is stored: only a made-up reference. Production would call NIA's IVSP instead of this table.
    """
    person = models.OneToOneField('identities.Person', on_delete=models.CASCADE, related_name='registry_detail')
    house_address = models.CharField(max_length=200)
    digital_address = models.CharField(max_length=20, help_text='GhanaPostGPS style, e.g. GA-123-4567 (synthetic).')
    district = models.CharField(max_length=100, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    occupation = models.CharField(max_length=100, blank=True)
    next_of_kin = models.CharField(max_length=120, blank=True)
    fingerprint_ref = models.CharField(max_length=40, blank=True, help_text='Synthetic reference. No fingerprint data is held.')
    photo_ref = models.CharField(max_length=40, blank=True, help_text='Synthetic reference. No photo is held.')
    is_synthetic = models.BooleanField(default=True)
    history = AuditlogHistoryField()

    def __str__(self):
        return 'Registry detail for %s' % self.person.full_name


auditlog.register(RegistryDetail)
