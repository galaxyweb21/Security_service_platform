"""
Load response units into the station registry.

    python manage.py load_units --csv stations.csv     # real data
    python manage.py load_units --synthetic            # demo placeholders only

CSV columns (header required): code,agency,name,region,latitude,longitude
agency is POLICE, GNFS or AMBULANCE; region is the 2-letter code (GA, AS, ...).
Existing units (matched by code) are updated; their availability is not touched.
The whole file is validated first and nothing is written if any row is bad.
"""

import csv

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.regions import REGION_NAMES
from incidents.dispatch import AGENCY_LABELS, SYNTHETIC_UNITS, validate_point
from incidents.models import ResponseUnit

REQUIRED = ['code', 'agency', 'name', 'region', 'latitude', 'longitude']


def parse_rows(rows):
    """Validate CSV dict rows. Returns (units, errors)."""
    units, errors, seen = [], [], set()
    for number, row in enumerate(rows, start=2):
        row = {k: (v or '').strip() for k, v in row.items() if k}
        code = row.get('code', '')
        problems = []
        if not code or len(code) > 40:
            problems.append('code is required (max 40 characters)')
        elif code in seen:
            problems.append(f'duplicate code {code}')
        seen.add(code)
        if row.get('agency', '').upper() not in AGENCY_LABELS:
            problems.append('agency must be POLICE, GNFS or AMBULANCE')
        if not row.get('name'):
            problems.append('name is required')
        if row.get('region', '').upper() not in REGION_NAMES:
            problems.append('unknown region code')
        try:
            lat, lon = validate_point(row.get('latitude'), row.get('longitude'))
        except ValueError as exc:
            problems.append(str(exc))
            lat = lon = None
        if problems:
            errors.append(f'line {number}: ' + '; '.join(problems))
        else:
            units.append({'code': code, 'agency': row['agency'].upper(), 'name': row['name'][:120],
                          'region': row['region'].upper(), 'latitude': lat, 'longitude': lon})
    return units, errors


class Command(BaseCommand):
    help = 'Load response units into the station registry'

    def add_arguments(self, parser):
        parser.add_argument('--csv', help='Path to a CSV file of real stations')
        parser.add_argument('--synthetic', action='store_true', help='Load the demo placeholder units')

    def handle(self, *args, **options):
        if bool(options['csv']) == bool(options['synthetic']):
            raise CommandError('Give exactly one of --csv PATH or --synthetic.')

        if options['synthetic']:
            units = [{'code': u['id'], 'agency': u['agency'], 'name': u['name'], 'region': u['region'],
                      'latitude': u['lat'], 'longitude': u['lon']} for u in SYNTHETIC_UNITS]
            demo = True
        else:
            try:
                with open(options['csv'], newline='', encoding='utf-8-sig') as handle:
                    reader = csv.DictReader(handle)
                    missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
                    if missing:
                        raise CommandError('CSV is missing column(s): ' + ', '.join(missing))
                    units, errors = parse_rows(reader)
            except OSError as exc:
                raise CommandError(f'Cannot read {options["csv"]}: {exc}')
            if errors:
                raise CommandError('Nothing loaded.\n' + '\n'.join(errors[:20]))
            demo = False

        created = updated = 0
        with transaction.atomic():
            for unit in units:
                _, was_created = ResponseUnit.objects.update_or_create(
                    code=unit['code'], defaults={**{k: v for k, v in unit.items() if k != 'code'}, 'is_demo': demo})
                created += was_created
                updated += not was_created
        self.stdout.write(self.style.SUCCESS(f'{created} unit(s) created, {updated} updated.'))
