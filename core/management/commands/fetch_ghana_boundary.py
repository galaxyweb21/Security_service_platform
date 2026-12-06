"""
Install accurate Ghana map data so the dashboard can show the country outline,
dim neighbouring countries and draw region borders.

    python manage.py fetch_ghana_boundary
    python manage.py fetch_ghana_boundary --file GHA-ADM0.geojson --regions-file GHA-ADM1.geojson

Data: geoBoundaries (CC BY 4.0, www.geoboundaries.org). Two files are saved in
core/static/core/: ghana.geojson (country) and ghana_regions.geojson (16 regions).
Each file is validated first. A country outline with fewer than 150 points is only
a rough sketch; the dashboard then refuses to dim the outside of Ghana, because the
rough edge would cut through real territory.

Without these files the map still works: it is limited to Ghana's extent and the
built-in towns and cities layer still draws.
"""

import shutil
import urllib.request
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core import boundary

BASE = 'releaseData/gbOpen/GHA/{level}/geoBoundaries-GHA-{level}_simplified.geojson'
SOURCES = {
    'country': [
        'https://github.com/wmgeolab/geoBoundaries/raw/main/' + BASE.format(level='ADM0'),
        'https://media.githubusercontent.com/media/wmgeolab/geoBoundaries/main/' + BASE.format(level='ADM0'),
        'https://raw.githubusercontent.com/johan/world.geo.json/master/countries/GHA.geo.json',   # rough, last resort
    ],
    'regions': [
        'https://github.com/wmgeolab/geoBoundaries/raw/main/' + BASE.format(level='ADM1'),
        'https://media.githubusercontent.com/media/wmgeolab/geoBoundaries/main/' + BASE.format(level='ADM1'),
    ],
}
STATIC = Path(__file__).resolve().parents[2] / 'static' / 'core'
TARGETS = {'country': STATIC / 'ghana.geojson', 'regions': STATIC / 'ghana_regions.geojson'}
MAX_BYTES = 12_000_000


def _get(url):
    if not url.startswith('https://'):
        raise ValueError('only https:// sources are allowed')
    request = urllib.request.Request(url, headers={'User-Agent': 'ghana-security-platform/1.0 (map data fetch)'})
    with urllib.request.urlopen(request, timeout=40) as response:   # nosec - https only
        text = response.read(MAX_BYTES).decode('utf-8')
    if boundary.is_lfs_pointer(text):
        raise ValueError('got a Git LFS stub, not the data')
    return text


def _check_country(raw):
    return boundary.count_points(boundary.validate(raw))


def _check_regions(raw):
    return boundary.validate_regions(raw)


class Command(BaseCommand):
    help = 'Download and install the Ghana boundary and region borders for the dashboard map'

    def add_arguments(self, parser):
        parser.add_argument('--file', help='Local GeoJSON for the country outline')
        parser.add_argument('--regions-file', help='Local GeoJSON for the 16 regions')
        parser.add_argument('--skip-regions', action='store_true')

    def _install(self, kind, check, local_file):
        found = []                      # (score, raw, label)
        if local_file:
            try:
                raw = Path(local_file).read_text(encoding='utf-8')
                found.append((check(raw), raw, local_file))
            except (OSError, ValueError) as exc:
                raise CommandError(f'Could not use {local_file}: {exc}')
        else:
            for url in SOURCES[kind]:
                try:
                    raw = _get(url)
                    score = check(raw)
                    found.append((score, raw, url))
                    self.stdout.write(f'  ok    [{kind}] {url} ({score})')
                    if kind == 'country' and score >= boundary.MIN_DETAILED_POINTS:
                        break               # good enough; do not fall back to the rough file
                except Exception as exc:     # network, JSON and validation problems all mean "try the next"
                    self.stdout.write(f'  skip  [{kind}] {url}: {exc}')
        if not found:
            return None
        score, raw, label = max(found, key=lambda item: item[0])
        target = TARGETS[kind]
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix('.tmp')
        tmp.write_text(raw, encoding='utf-8')
        shutil.move(str(tmp), str(target))
        return score, label

    def handle(self, *args, **options):
        country = self._install('country', _check_country, options['file'])
        if not country:
            raise CommandError(
                'No usable country boundary. Download geoBoundaries GHA ADM0 (simplified GeoJSON) and run:\n'
                '  python manage.py fetch_ghana_boundary --file PATH')
        points, label = country
        self.stdout.write(self.style.SUCCESS(f'Country outline: {points} points from {label}'))
        if points < boundary.MIN_DETAILED_POINTS:
            self.stdout.write(self.style.WARNING(
                f'Only {points} points: too rough to dim the outside of Ghana, so the dashboard will not use it '
                'for that. Use --file with a detailed outline (geoBoundaries GHA ADM0 simplified) instead.'))

        if not options['skip_regions']:
            regions = self._install('regions', _check_regions, options['regions_file'])
            if regions:
                self.stdout.write(self.style.SUCCESS(f'Regions: {regions[0]} regions from {regions[1]}'))
            else:
                self.stdout.write(self.style.WARNING(
                    'Region borders not installed (optional). Use --regions-file with geoBoundaries GHA ADM1 simplified.'))
        self.stdout.write('Refresh the dashboard (Ctrl+F5).')
