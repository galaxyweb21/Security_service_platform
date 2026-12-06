"""The page a responder opens on a phone to share their unit's position."""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from incidents.models import ResponseUnit

from . import policy


@never_cache
@login_required
def unit_tracker(request):
    units = [u for u in ResponseUnit.objects.filter(is_active=True).order_by('agency', 'name')
             if policy.can_update_unit_status(request.user, u.agency)]
    if not units:
        raise PermissionDenied('Your role cannot share a unit position.')
    return render(request, 'core/unit_tracker.html', {'units': units})
