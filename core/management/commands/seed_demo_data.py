"""
Management command to seed the database with synthetic demo data.

Generates fictional persons, vehicles, incidents, and synthetic face
embeddings for the demonstration dashboard. No real citizen data is used.

Usage:
    python manage.py seed_demo_data
    python manage.py seed_demo_data --clear
    python manage.py seed_demo_data --persons 500 --vehicles 300
"""

# IMPORTANT: Set this env var BEFORE importing anything that might
# trigger alert broadcasts. The signal handlers in core/signals.py
# check for this flag and skip WebSocket broadcasts during seeding.
import os
os.environ['GHANA_SECURITY_SUPPRESS_ALERTS'] = '1'

import random
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone
from faker import Faker

from identities.models import Person, FaceEmbedding, generate_synthetic_embedding
from vehicles.models import Vehicle
from incidents.models import Incident
from core.geo_files import load_region_rings, place_in_region


# ----------------------------------------------------------------------
# Ghana-specific reference data
# ----------------------------------------------------------------------

GHANA_FIRST_NAMES = [
    'Kwame', 'Kofi', 'Ama', 'Akosua', 'Yaw', 'Akua', 'Kwabena',
    'Adwoa', 'Kwaku', 'Abena', 'Kojo', 'Efua', 'Fiifi', 'Esi',
    'Nana', 'Afia', 'Kwesi', 'Araba', 'Mensah', 'Osei',
]

GHANA_LAST_NAMES = [
    'Mensah', 'Osei', 'Boateng', 'Asante', 'Owusu', 'Addo',
    'Amoah', 'Appiah', 'Darko', 'Frimpong', 'Gyasi', 'Kyei',
    'Nkrumah', 'Ofori', 'Quaye', 'Sarpong', 'Tetteh', 'Yeboah',
]

REGIONS = ['GA', 'AS', 'WR', 'ER', 'NR', 'VR', 'CR', 'UE', 'UW']

VEHICLE_MAKES = [
    'Toyota', 'Nissan', 'Hyundai', 'Kia', 'Honda', 'Ford', 'Mitsubishi',
]

VEHICLE_MODELS = [
    'Corolla', 'Camry', 'Hilux', 'Elantra', 'Accent', 'Civic', 'Rav4',
]

VEHICLE_COLORS = ['Black', 'White', 'Silver', 'Blue', 'Red', 'Grey']

INCIDENT_LOCATIONS = [
    'Accra Mall Area', 'Kaneshie Market', 'Tema Motorway',
    'Oxford Street, Osu', 'Circle Overhead', 'Makola Market',
    'Kotoka International Airport', 'Independence Avenue',
    'Nkrumah Circle', 'Achimota Retail Centre',
]

INCIDENT_TYPES = ['CRIME', 'FIRE', 'ACCIDENT', 'MEDICAL', 'SUSPICIOUS']
SEVERITY_LEVELS = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL']


class Command(BaseCommand):
    help = 'Generate demo seed data for the security platform'

    def add_arguments(self, parser):
        parser.add_argument(
            '--clear',
            action='store_true',
            help='Clear existing data before seeding',
        )
        parser.add_argument(
            '--persons',
            type=int,
            default=200,
            help='Number of persons to create (default: 200)',
        )
        parser.add_argument(
            '--vehicles',
            type=int,
            default=150,
            help='Number of vehicles to create (default: 150)',
        )
        parser.add_argument(
            '--incidents',
            type=int,
            default=100,
            help='Number of incidents to create (default: 100)',
        )

    def handle(self, *args, **options):
        fake = Faker()
        Faker.seed(42)
        random.seed(42)

        if options['clear']:
            self.stdout.write('Clearing existing data...')
            Incident.objects.all().delete()
            Vehicle.objects.all().delete()
            FaceEmbedding.objects.all().delete()
            Person.objects.all().delete()

        persons = self._create_persons(options['persons'], fake)
        embeddings_count = self._create_face_embeddings(persons)
        vehicles = self._create_vehicles(options['vehicles'], persons)
        incidents_count = self._create_incidents(
            options['incidents'], persons, vehicles, fake
        )

        self.stdout.write(self.style.SUCCESS(
            f'\nSuccessfully created:\n'
            f'  - {len(persons)} persons\n'
            f'  - {embeddings_count} synthetic face embeddings\n'
            f'  - {len(vehicles)} vehicles\n'
            f'  - {incidents_count} incidents\n'
        ))

    # ------------------------------------------------------------------
    # Persons
    # ------------------------------------------------------------------

    def _create_persons(self, count, fake):
        self.stdout.write(f'Creating {count} persons...')
        persons = []
        for _ in range(count):
            first = random.choice(GHANA_FIRST_NAMES)
            last = random.choice(GHANA_LAST_NAMES)
            pin = f"GHA-{random.randint(100000000, 999999999)}-{random.randint(0, 9)}"

            if Person.objects.filter(ghana_card_pin=pin).exists():
                continue          # random PIN collided with an existing one
            person = Person.objects.create(
                ghana_card_pin=pin,
                first_name=first,
                last_name=last,
                date_of_birth=fake.date_of_birth(minimum_age=18, maximum_age=80),
                gender=random.choice(['M', 'F']),
                region=random.choice(REGIONS),
                hometown=fake.city(),
                is_wanted=random.random() < 0.05,
                is_verified=random.random() < 0.80,
            )
            persons.append(person)
        return persons

    # ------------------------------------------------------------------
    # Face embeddings (synthetic)
    # ------------------------------------------------------------------

    def _create_face_embeddings(self, persons):
        self.stdout.write(f'Creating {len(persons)} synthetic face embeddings...')
        created = 0
        for person in persons:
            seed = f'person-{person.id}-embedding'
            embedding = generate_synthetic_embedding(seed)
            FaceEmbedding.objects.update_or_create(
                person=person,
                defaults={
                    'embedding': embedding,
                    'is_synthetic': True,
                },
            )
            created += 1
        return created

    # ------------------------------------------------------------------
    # Vehicles
    # ------------------------------------------------------------------

    def _create_vehicles(self, count, persons):
        self.stdout.write(f'Creating {count} vehicles...')
        vehicles = []
        for _ in range(count):
            reg = (
                f"G{random.choice('ABCDEFGH')}-"
                f"{random.randint(1000, 9999)}-"
                f"{random.choice('ABCDEFGHJKLMNPQRSTUVWXYZ')}"
            )
            owner = random.choice(persons) if (persons and random.random() < 0.8) else None

            if Vehicle.objects.filter(registration_number=reg).exists():
                continue          # random plate collided with an existing one
            vehicle = Vehicle.objects.create(
                registration_number=reg,
                vin=f"VIN{random.randint(10**16, 10**17 - 1)}",
                make=random.choice(VEHICLE_MAKES),
                model=random.choice(VEHICLE_MODELS),
                year=random.randint(2005, 2024),
                vehicle_type=random.choice(['SALOON', 'SUV', 'PICKUP', 'TROTRO', 'BUS']),
                color=random.choice(VEHICLE_COLORS),
                owner=owner,
                is_stolen=random.random() < 0.08,
                is_wanted=random.random() < 0.05,
            )
            vehicles.append(vehicle)
        return vehicles

    # ------------------------------------------------------------------
    # Incidents
    # ------------------------------------------------------------------

    def _create_incidents(self, count, persons, vehicles, fake):
        self.stdout.write(f'Creating {count} incidents...')
        created = 0
        rings = load_region_rings()
        for _ in range(count):
            region = random.choice(REGIONS)
            lat, lon, where = place_in_region(region, rings)
            incident = Incident.objects.create(
                incident_type=random.choice(INCIDENT_TYPES),
                severity=random.choice(SEVERITY_LEVELS),
                description=fake.text(max_nb_chars=300),
                region=region,
                location_description=where,
                latitude=lat,
                longitude=lon,
                is_resolved=random.random() < 0.6,
            )
            # reported_at is auto_now_add, so passing it to create() is silently
            # ignored (every incident would be "now"). Backdate with update().
            Incident.objects.filter(pk=incident.pk).update(
                reported_at=timezone.now() - timedelta(
                    days=random.randint(0, 90), hours=random.randint(0, 23)),
            )

            if persons and random.random() < 0.4:
                incident.involved_persons.add(
                    *random.sample(persons, k=min(2, len(persons)))
                )
            if vehicles and random.random() < 0.3:
                incident.involved_vehicles.add(
                    *random.sample(vehicles, k=min(2, len(vehicles)))
                )

            created += 1
        return created