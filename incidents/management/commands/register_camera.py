"""Register a street camera (or rotate its key). The key is shown once and only a hash is stored."""

from django.core.management.base import BaseCommand, CommandError

from core.geo import GHANA_LAT_RANGE, GHANA_LON_RANGE
from core.regions import REGION_NAMES
from incidents import camera_rules
from incidents.models import Camera


class Command(BaseCommand):
    help = 'Register a camera, or issue a new key for an existing one (--rotate-key).'

    def add_arguments(self, parser):
        parser.add_argument('code')
        parser.add_argument('--name')
        parser.add_argument('--region', help='Two-letter region code, e.g. GA')
        parser.add_argument('--lat', type=float)
        parser.add_argument('--lon', type=float)
        parser.add_argument('--view-url', help='http(s) address a browser can show: an MJPEG stream or a still-image URL.')
        parser.add_argument('--view-mode', choices=camera_rules.VIEW_MODES, default=None)
        parser.add_argument('--rotate-key', action='store_true')
        parser.add_argument('--demo', action='store_true', help='Mark as demo/test equipment.')
        parser.add_argument('--disable', action='store_true', help='Retire the camera: its key stops working.')

    def handle(self, *args, **o):
        cam = Camera.objects.filter(code=o['code']).first()
        if o['disable']:
            if cam is None:
                raise CommandError('No such camera.')
            cam.is_active = False
            cam.save(update_fields=['is_active'])
            self.stdout.write(self.style.SUCCESS('%s disabled.' % cam.code))
            return
        if cam is None:
            missing = [f for f in ('name', 'region', 'lat', 'lon') if o[f] is None]
            if missing:
                raise CommandError('New camera needs: ' + ', '.join('--' + m for m in missing))
            region = o['region'].upper()
            if region not in REGION_NAMES:
                raise CommandError('Unknown region code. Use one of: ' + ', '.join(sorted(REGION_NAMES)))
            if not (GHANA_LAT_RANGE[0] <= o['lat'] <= GHANA_LAT_RANGE[1]
                    and GHANA_LON_RANGE[0] <= o['lon'] <= GHANA_LON_RANGE[1]):
                raise CommandError('Those coordinates are outside Ghana.')
            cam = Camera(code=o['code'], name=o['name'], region=region, latitude=o['lat'],
                         longitude=o['lon'], is_demo=o['demo'])
            rotate = True
        else:
            rotate = o['rotate_key']
            cam.is_active = True
        if o['view_url'] is not None:
            cleaned = camera_rules.clean_view_url(o['view_url'])
            if o['view_url'] and not cleaned:
                raise CommandError('--view-url must be http(s) without a username/password inside it (browsers cannot play RTSP).')
            cam.view_url = cleaned
        if o['view_mode']:
            cam.view_mode = o['view_mode']
        key = None
        if rotate:
            key = camera_rules.new_key()
            cam.key_hash = camera_rules.hash_key(key)
        cam.save()
        self.stdout.write(self.style.SUCCESS('%s ready.' % cam.code))
        if key:
            self.stdout.write('Camera key (shown once, store it on the camera device only):\n  %s' % key)
