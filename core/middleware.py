"""
Middleware that records permission denials in the audit trail.
"""

import logging

from .audit import clean, log_event
from .net import get_client_ip

logger = logging.getLogger(__name__)

WATCHED_PREFIXES = ('/api/', '/dashboard/')


class AccessDenialAuditMiddleware:
    """
    Log any 401 (unauthenticated) or 403 (forbidden) response on the API or
    dashboard. Runs after the response is generated so it sees the final status.

    Every denial is written to the audit trail; the live alert is throttled per
    (IP, path) so a scanner cannot flood operators' screens.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        if response.status_code in (401, 403) and request.path.startswith(WATCHED_PREFIXES):
            self._log_denial(request, response)

        return response

    def _log_denial(self, request, response):
        try:
            user = request.user if request.user.is_authenticated else None
            ip = get_client_ip(request)
            path = clean(request.path, 200)

            log_event(
                object_repr=f'AccessDenied[{request.method} {path}]',
                changes_text=(
                    f'Access denied | method={request.method} | path={path} | '
                    f'status={response.status_code} | '
                    f'user={user.username if user else "anonymous"} | ip={ip}'
                ),
                actor=user,
            )

            from .alert_service import alert_access_denied, should_alert
            if should_alert(f'denied:{ip}:{request.method}:{path}', seconds=30):
                alert_access_denied(
                    user=user, method=request.method, path=path,
                    status_code=response.status_code,
                )
        except Exception:
            logger.exception('Failed to log access denial')
