"""
DEMO ONLY. Simulate a suspect running away: the same synthetic face turning up on several cameras minutes apart, plus a few other faces.

    python manage.py face_demo_sighting --card GHA-123456789-0
    python manage.py face_demo_sighting --person-id 12 --minutes-ago 40 --print-probe

Prints the first sighting's id, so you can open a case from it: POST /api/face-cases/ {"sighting_id": <id>, ...}.
Needs registered cameras (python manage.py register_camera ... --demo, or the demo setup). Refuses outside a demo environment.
"""

import random
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core import face_tracking as ft
from identities.models import FaceEmbedding, Person
from incidents.models import Camera, FaceSighting


class Command(BaseCommand):
    help = 'Create simulated face sightings of one demo person along a route of cameras (demo environments only).'

    def add_arguments(self, parser):
        parser.add_argument('--card', help='Ghana Card PIN of the demo person')
        parser.add_argument('--person-id', type=int)
        parser.add_argument('--minutes-ago', type=int, default=45, help='when the escape began')
        parser.add_argument('--step-minutes', type=int, default=6)
        parser.add_argument('--others', type=int, default=4, help='unrelated faces to mix in')

    def handle(self, *args, **o):
        if not getattr(settings, 'DEMO_ENVIRONMENT', True):
            raise CommandError('DEMO_ENVIRONMENT is off. This command only creates simulated sightings.')
        person = None
        if o['card']:
            person = Person.objects.filter(ghana_card_pin=o['card']).first()
        elif o['person_id']:
            person = Person.objects.filter(pk=o['person_id']).first()
        else:
            person = Person.objects.filter(is_wanted=True, face_embedding__isnull=False).first() or \
                Person.objects.filter(face_embedding__isnull=False).first()
        emb = FaceEmbedding.objects.filter(person=person).first() if person else None
        if emb is None:
            raise CommandError('No such demo person with a face embedding. Run seed_demo_data first.')
        cams = list(Camera.objects.filter(is_active=True).order_by('code'))
        if len(cams) < 2:
            raise CommandError('Register at least two cameras first (register_camera ... --demo).')
        rng = random.Random('escape-%s' % person.id)
        route = cams[:6]
        start = timezone.now() - timedelta(minutes=o['minutes_ago'])
        first = None
        for i, cam in enumerate(route):
            s = FaceSighting.objects.create(camera=cam, detected_at=start + timedelta(minutes=i * o['step_minutes']),
                                            embedding=ft.demo_noisy(emb.embedding, 'seen-%s-%d' % (person.id, i)))
            first = first or s
        others = list(FaceEmbedding.objects.exclude(person=person)[:o['others']])
        for j, other in enumerate(others):
            FaceSighting.objects.create(camera=rng.choice(route), detected_at=start + timedelta(minutes=j * 3 + 1),
                                        embedding=ft.demo_noisy(other.embedding, 'other-%d' % j))
        self.stdout.write(self.style.SUCCESS('%d sightings of the suspect and %d of other people created (demo).' % (len(route), len(others))))
        self.stdout.write('First sighting id: %d  (suspect is demo person id %d, %s)' % (first.id, person.id, person.ghana_card_pin))
