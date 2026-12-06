from django.db import models
from auditlog.registry import auditlog
from auditlog.models import AuditlogHistoryField


class Vehicle(models.Model):
    """
    Simulates vehicle records from DVLA/VEDIS.
    """
    VEHICLE_TYPES = [
        ('SALOON', 'Saloon'),
        ('SUV', 'SUV'),
        ('PICKUP', 'Pickup'),
        ('TROTRO', 'Trotro'),
        ('BUS', 'Bus'),
        ('MOTOR', 'Motorcycle'),
        ('TRUCK', 'Truck'),
    ]

    # Registration details
    registration_number = models.CharField(
        max_length=20,
        unique=True,
        help_text="Ghana format: GX-1234-XX"
    )
    vin = models.CharField(max_length=50, blank=True)
    make = models.CharField(max_length=50)
    model = models.CharField(max_length=50)
    year = models.IntegerField()
    vehicle_type = models.CharField(max_length=20, choices=VEHICLE_TYPES)
    color = models.CharField(max_length=30, blank=True)

    # Ownership
    owner = models.ForeignKey(
        'identities.Person',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='vehicles'
    )

    # Security flags
    is_stolen = models.BooleanField(default=False)
    is_wanted = models.BooleanField(default=False)

    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)

    # Audit history
    history = AuditlogHistoryField()

    class Meta:
        ordering = ['registration_number']

    def __str__(self):
        return f"{self.registration_number} - {self.make} {self.model}"


auditlog.register(Vehicle)