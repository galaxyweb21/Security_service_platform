"""Give every demo person a synthetic registry record (address, contact, enrolment references). Safe to run again."""

from django.core.management.base import BaseCommand

from core.regions import REGION_CENTROIDS
from identities.management_seed import synthetic_detail
from identities.models import Person, RegistryDetail


class Command(BaseCommand):
    help = 'Create or refresh SYNTHETIC registry details for every person. No real data is used.'

    def handle(self, *args, **o):
        n = 0
        for p in Person.objects.all():
            RegistryDetail.objects.update_or_create(
                person=p, defaults=synthetic_detail(p.id, p.region, REGION_CENTROIDS.get(p.region, (5.6, -0.2))))
            n += 1
        self.stdout.write(self.style.SUCCESS('Synthetic registry details ready for %d person(s).' % n))
