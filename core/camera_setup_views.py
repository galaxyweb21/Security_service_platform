"""Register, re-key and retire cameras from the browser. System administrators only; every action is audited.

The camera key is shown once, when it is made; only its hash is stored (same as the register_camera command).
"""

import json

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from incidents import camera_rules, camera_setup_rules
from incidents.models import Camera

from . import policy
from .audit import log_access
from .regions import REGION_NAMES


def _admin(request):
    if not policy.has_any_role(request.user, {policy.ADMIN}):
        raise PermissionDenied('Only a system administrator can set up cameras.')


def _body(request):
    try:
        return json.loads(request.body.decode('utf-8') or '{}')
    except ValueError:
        return None


@never_cache
@login_required
def camera_setup(request):
    _admin(request)
    return render(request, 'core/camera_setup.html', {
        'regions': sorted(REGION_NAMES.items(), key=lambda kv: kv[1]),
        'cameras': Camera.objects.order_by('code'),
        'view_modes': camera_rules.VIEW_MODES,
        'site_url': request.build_absolute_uri('/').rstrip('/'),
    })


@require_POST
@login_required
def camera_create(request):
    _admin(request)
    data = _body(request)
    clean, errors = camera_setup_rules.validate_new(
        data, existing_codes=set(Camera.objects.values_list('code', flat=True)))
    if errors:
        return JsonResponse({'errors': errors}, status=400)
    key = camera_rules.new_key()
    cam = Camera.objects.create(
        code=clean['code'], name=clean['name'], region=clean['region'], latitude=clean['lat'], longitude=clean['lon'],
        view_url=clean['view_url'], view_mode=clean['view_mode'], is_demo=clean['is_demo'],
        key_hash=camera_rules.hash_key(key))
    log_access(request, 'CameraSetup', cam.code, 'registered')
    return JsonResponse({'code': cam.code, 'key': key, 'site_url': request.build_absolute_uri('/').rstrip('/')}, status=201)


@require_POST
@login_required
def camera_action(request, code, action):
    _admin(request)
    cam = Camera.objects.filter(code=code).first()
    if cam is None:
        return JsonResponse({'errors': {'detail': 'No such camera.'}}, status=404)
    if action == 'rotate':
        key = camera_rules.new_key()
        cam.key_hash = camera_rules.hash_key(key)
        cam.save(update_fields=['key_hash'])
        log_access(request, 'CameraSetup', cam.code, 'key rotated')
        return JsonResponse({'code': cam.code, 'key': key, 'site_url': request.build_absolute_uri('/').rstrip('/')})
    if action in ('disable', 'enable'):
        cam.is_active = action == 'enable'
        cam.save(update_fields=['is_active'])
        log_access(request, 'CameraSetup', cam.code, action + 'd')
        return JsonResponse({'code': cam.code, 'active': cam.is_active})
    return JsonResponse({'errors': {'detail': 'Unknown action.'}}, status=400)
