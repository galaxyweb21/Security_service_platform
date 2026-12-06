from django.http import JsonResponse
from django.shortcuts import render


def api_index(request):
    """
    Landing page listing the API endpoints and WebSocket channels.

    Public on purpose (it is documentation, not data), but it reveals nothing
    beyond route names. Every endpoint it lists enforces its own role check.
    """
    accept = request.headers.get('Accept', '')
    if 'text/html' in accept and 'application/json' not in accept.split('text/html')[0]:
        # A person in a browser gets the public front door; API clients still get JSON.
        from citizens.views import CTX, _profile
        return render(request, 'portal.html', {**CTX, 'profile': _profile(request)})
    scheme = 'wss' if request.is_secure() else 'ws'
    host = request.get_host()
    return JsonResponse({
        'project': 'Ghana Security Services Platform (Demo)',
        'status': 'operational',
        'notice': 'Prototype using synthetic data only. No real citizen data.',
        'websocket_endpoints': {
            'alerts': f'{scheme}://{host}/ws/alerts/',
            'incidents_only': f'{scheme}://{host}/ws/incidents/',
        },
        'authentication': 'Sign in at /api-auth/login/ (session cookie). All data endpoints require a role.',
        'endpoints': {
            'dashboard': '/dashboard/',
            'persons': '/api/persons/',
            'persons_wanted': '/api/persons/wanted/',
            'persons_search_by_pin': '/api/persons/search_by_pin/?pin=GHA-XXXXXXXXX-X',
            'vehicles': '/api/vehicles/',
            'vehicles_stolen': '/api/vehicles/stolen/',
            'vehicles_wanted': '/api/vehicles/wanted/',
            'vehicles_lookup': '/api/vehicles/lookup/<REGISTRATION>/',
            'incidents': '/api/incidents/',
            'incidents_unresolved': '/api/incidents/unresolved/',
            'incidents_recent': '/api/incidents/recent/',
            'incidents_hotspots': '/api/incidents/hotspots/',
            'incidents_surges': '/api/incidents/surges/?flagged=1',
            'incidents_triage': '/api/incidents/triage/  (POST json: text)',
            'face_detect': '/api/face/detect/  (POST multipart: image)',
            'face_match': '/api/face/match/   (POST multipart: image, purpose)',
            'flag_requests': '/api/flag-requests/  (POST to request; approve/reject/cancel actions)',
            'flag_requests_unbacked': '/api/flag-requests/unbacked/  (flags with no approval behind them)',
            'incidents_dispatch': '/api/incidents/<id>/dispatch/  and  /api/incidents/dispatch_preview/?type=&lat=&lon=',
            'audit_trail': '/api/audit/?kind=FaceMatch&actor=&since=&until=  (Oversight)',
            'audit_verify': '/api/audit/verify/  (Oversight; checks the sealed hash chain)',
            'health': '/healthz/',
            'admin': '/admin/',
        },
    })


def healthz(request):
    """Liveness probe for load balancers. Reveals nothing and touches no data."""
    return JsonResponse({'status': 'ok'})
