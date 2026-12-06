import random

from django.core.management.base import BaseCommand

from core import geo
from core.geo_files import load_region_rings, place_in_region, region_at
from core.regions import REGION_NAMES
from incidents.models import Incident


class Command(BaseCommand):
    help = ('Find incidents whose coordinates are outside Ghana or outside their own region. '
            'Reports by default. --mode relocate moves them to a random point inside their region '
            '(DEMO DATA ONLY: never use on real incidents). --mode realign does that for EVERY incident and also rewrites '
            'the place description to match (demo only). --mode clear removes the bad coordinates.')

    def add_arguments(self, parser):
        parser.add_argument('--mode', choices=['report', 'relocate', 'realign', 'clear'], default='report')
        parser.add_argument('--map-code', action='append', default=[], metavar='OLD=NEW',
                            help='Re-code incidents with an unknown region code, e.g. --map-code GR=GA (repeatable).')

    def handle(self, *args, **opts):
        for pair in opts['map_code']:
            old, _, new = pair.partition('=')
            old, new = old.strip().upper(), new.strip().upper()
            if old in REGION_NAMES or new not in REGION_NAMES:
                self.stderr.write(f'Ignored {pair!r}: OLD must be an unknown code and NEW one of {", ".join(sorted(REGION_NAMES))}.')
                continue
            changed = Incident.objects.filter(region=old).update(region=new)
            self.stdout.write(f'Re-coded {changed} incident(s) from {old} to {new} (check they really belong there).')
        rings = load_region_rings()
        if not rings:
            self.stderr.write('Region shapes are not installed. Run: python manage.py fetch_ghana_boundary')
            return
        everything = [r for rs in rings.values() for r in rs]
        rng = random.Random(7)
        outside_ghana = wrong_region = fixed = unknown_code = 0
        unknown_seen = set()
        for inc in Incident.objects.exclude(latitude__isnull=True).exclude(longitude__isnull=True):
            if inc.region not in REGION_NAMES:
                # e.g. an old or mistyped code. If the position is inside Ghana, the position tells us the region.
                unknown_code += 1
                unknown_seen.add(inc.region)
                found = region_at(inc.latitude, inc.longitude, rings)
                if opts['mode'] in ('relocate', 'realign') and found:
                    inc.region = found
                    inc.save(update_fields=['region'])
                    fixed += 1
                    continue
            if not geo.in_any(inc.latitude, inc.longitude, everything):
                outside_ghana += 1
            elif inc.region in rings and not geo.in_any(inc.latitude, inc.longitude, rings[inc.region]):
                wrong_region += 1
            elif opts['mode'] != 'realign':
                continue
            if opts['mode'] in ('relocate', 'realign') and inc.region in rings:
                inc.latitude, inc.longitude, where = place_in_region(inc.region, rings, rng)
                fields = ['latitude', 'longitude']
                if opts['mode'] == 'realign':
                    inc.location_description = where
                    fields.append('location_description')
                inc.save(update_fields=fields)
                fixed += 1
            elif opts['mode'] == 'clear':
                inc.latitude = inc.longitude = None
                inc.save(update_fields=['latitude', 'longitude'])
                fixed += 1
        self.stdout.write(f'Outside Ghana: {outside_ghana}. Inside Ghana but outside their own region: {wrong_region}. '
                          f'Unknown region codes: {unknown_code}' + (f' ({", ".join(sorted(unknown_seen))})' if unknown_seen else '') +
                          f'. Changed: {fixed}.')
        if unknown_seen and opts['mode'] != 'clear':
            self.stdout.write('Incidents with an unknown region code and a position outside Ghana cannot be placed; '
                              'run with --mode clear to drop their coordinates, or fix them in the admin.')
