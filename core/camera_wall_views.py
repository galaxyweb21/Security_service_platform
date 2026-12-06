"""Camera wall: every camera, its health, and click-to-watch tiles."""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from . import policy


@never_cache
@login_required
def camera_wall(request):
    if not policy.has_any_role(request.user, policy.CAMERA_READ_ROLES):
        raise PermissionDenied('Your role cannot see the cameras.')
    return render(request, 'core/camera_wall.html', {
        'can_review': policy.has_any_role(request.user, policy.CAMERA_REVIEW_ROLES),
        'can_setup': policy.has_any_role(request.user, {policy.ADMIN})})
