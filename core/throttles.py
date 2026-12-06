"""
Rate limits for sensitive endpoints.

Rates live in settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'].

Why: a 9-digit Ghana Card PIN space can be walked by a script, and face
queries are the most sensitive action on the platform. A per-user limit makes
bulk enumeration slow and noisy (and every throttled call is a 429 that shows
up in monitoring).

Throttle counters live in Django's cache. With the default per-process
LocMemCache each worker has its own counter; set REDIS_URL in production so the
limit is shared.
"""

from rest_framework.throttling import UserRateThrottle


class FaceQueryThrottle(UserRateThrottle):
    scope = 'face'


class LookupThrottle(UserRateThrottle):
    scope = 'lookup'
