"""Tells a page whether its sign-in is still alive. No data, no audit entry; it is polled only after a refused call."""

from django.http import JsonResponse
from django.views.decorators.cache import never_cache


@never_cache
def session_alive(request):
    return JsonResponse({'signed_in': bool(request.user.is_authenticated)})
