"""
Django settings for the Ghana Security Services Platform.

All secrets and deployment switches come from environment variables - nothing
sensitive lives in this file. See .env.example for the full list.

Local development uses PostgreSQL with database name `ghana_security_services`.
Ensure the database exists before running migrations:

    createdb -U postgres ghana_security_services
    # or, in psql:  CREATE DATABASE ghana_security_services;

Then:
    python manage.py migrate && python manage.py runserver

Production refuses to start without DJANGO_SECRET_KEY.
"""

import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

# -----------------------------------------------------------------------------
# Load .env file (if present) into os.environ.
# os.environ does not read .env by itself; python-dotenv is a no-op if the
# file is missing, so this is safe in production where env vars come from
# the real environment.
# -----------------------------------------------------------------------------
try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / '.env')
except ImportError:
    pass


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ('1', 'true', 'yes', 'on')


def env_list(name, default=''):
    return [item.strip() for item in os.environ.get(name, default).split(',') if item.strip()]


# =============================================================================
# CORE / SECURITY
# =============================================================================

# Secure by default: debug is OFF unless explicitly enabled.
DEBUG = env_bool('DJANGO_DEBUG', False)

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY')
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = 'dev-only-insecure-key-do-not-use-outside-local-demo'
    else:
        raise ImproperlyConfigured(
            'DJANGO_SECRET_KEY is not set. Generate one with: '
            'python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"'
        )

ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1')
CSRF_TRUSTED_ORIGINS = env_list('DJANGO_CSRF_TRUSTED_ORIGINS')

# Hosted deployment (Render sets RENDER_EXTERNAL_HOSTNAME to the public name of the service): allow that host
# and its https origin without hand-editing the lists above.
from .deploy_env import host_settings, parse_database_url  # noqa: E402
_hosts, _origins = host_settings(os.environ.get('RENDER_EXTERNAL_HOSTNAME'))
ALLOWED_HOSTS += [h for h in _hosts if h not in ALLOWED_HOSTS]
CSRF_TRUSTED_ORIGINS += [o for o in _origins if o not in CSRF_TRUSTED_ORIGINS]

# Number of reverse proxies in front of the app that append to X-Forwarded-For.
# 0 = trust nothing (the header is client-controlled and can forge audit IPs).
TRUSTED_PROXY_COUNT = int(os.environ.get('TRUSTED_PROXY_COUNT', '0'))

if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool('DJANGO_SSL_REDIRECT', True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get('DJANGO_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    if TRUSTED_PROXY_COUNT:
        SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'   # pages never leak URLs to other sites; map tiles opt in separately (see dashboard)
X_FRAME_OPTIONS = 'DENY'
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
# Officers are signed out after a working shift, and on browser close.
SESSION_COOKIE_AGE = int(os.environ.get('SESSION_COOKIE_AGE', str(8 * 3600)))
SESSION_EXPIRE_AT_BROWSER_CLOSE = True

# Login throttling (see core/auth_backends.py): failures per (username, IP).
LOGIN_FAILURE_LIMIT = int(os.environ.get('LOGIN_FAILURE_LIMIT', '5'))
LOGIN_COOLOFF_SECONDS = int(os.environ.get('LOGIN_COOLOFF_SECONDS', '300'))

AUTHENTICATION_BACKENDS = ['core.auth_backends.LockoutModelBackend']

LOGIN_URL = '/api-auth/login/'
LOGIN_REDIRECT_URL = '/dashboard/'
LOGOUT_REDIRECT_URL = '/api-auth/login/'


# =============================================================================
# APPLICATIONS
# =============================================================================

INSTALLED_APPS = [
    'daphne',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third-party
    'rest_framework',
    'auditlog',
    'channels',

    # Local apps
    'identities',
    'vehicles',
    'incidents',
    'citizens',
    'core',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',

    # Audit logging middleware
    'auditlog.middleware.AuditlogMiddleware',

    'core.twofactor.TwoFactorMiddleware',
    'core.middleware.AccessDenialAuditMiddleware',
]

# With DEBUG off nothing else serves /static/. WhiteNoise does it when it is installed (it is in requirements.txt);
# on a developer machine without it, DEBUG-mode runserver/daphne serves static files as before.
try:
    import whitenoise  # noqa: F401
    MIDDLEWARE.insert(MIDDLEWARE.index('django.middleware.security.SecurityMiddleware') + 1, 'whitenoise.middleware.WhiteNoiseMiddleware')
except ImportError:
    pass

ROOT_URLCONF = 'ghana_security_platform.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'citizens.context.citizen_language',
            ],
        },
    },
]

WSGI_APPLICATION = 'ghana_security_platform.wsgi.application'
ASGI_APPLICATION = 'ghana_security_platform.asgi.application'


# =============================================================================
# DATABASE — local PostgreSQL (database: ghana_security_services)
# =============================================================================
# PostgreSQL only. Credentials come from .env / the environment; there is no
# default password in the code. (A DB_ENGINE line in an old .env is ignored.)

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ.get('DB_NAME', 'ghana_security_services'),
        'USER': os.environ.get('DB_USER', 'postgres'),
        'PASSWORD': os.environ.get('DB_PASSWORD', ''),
        'HOST': os.environ.get('DB_HOST', 'localhost'),
        'PORT': os.environ.get('DB_PORT', '5432'),
        'CONN_MAX_AGE': 600,
        'OPTIONS': {
            'connect_timeout': 10,
        },
    }
}
# A hosted platform gives one connection string. When DATABASE_URL is set it replaces the DB_* values above.
_db_from_url = parse_database_url(os.environ.get('DATABASE_URL'))
if _db_from_url:
    DATABASES['default'] = _db_from_url


# =============================================================================
# CACHE + CHANNEL LAYER
# =============================================================================
# In-memory backends are per-process: fine for one demo server, wrong for
# several workers (login lockouts, throttles and live alerts would not be
# shared). Set REDIS_URL for any real deployment.

REDIS_URL = os.environ.get('REDIS_URL')

if REDIS_URL:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': REDIS_URL,
        }
    }
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels_redis.core.RedisChannelLayer',
            'CONFIG': {'hosts': [REDIS_URL]},
        }
    }
else:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'ghana-security-cache',
        }
    }
    CHANNEL_LAYERS = {
        'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'},
    }


# =============================================================================
# PASSWORDS
# =============================================================================

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 12},
    },
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# =============================================================================
# I18N, STATIC, MEDIA
# =============================================================================

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Africa/Accra'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Face and vehicle images are never persisted; MEDIA is only for future use.
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Uploads are read fully into memory by the face endpoints; cap them.
DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024


# =============================================================================
# DJANGO REST FRAMEWORK
# =============================================================================

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 25,
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_RENDERER_CLASSES': (
        ['rest_framework.renderers.JSONRenderer']
        + (['rest_framework.renderers.BrowsableAPIRenderer'] if DEBUG else [])
    ),
    # Per-user limits for sensitive endpoints (see core/throttles.py).
    'DEFAULT_THROTTLE_RATES': {
        'face': os.environ.get('THROTTLE_FACE', '20/min'),
        'lookup': os.environ.get('THROTTLE_LOOKUP', '60/min'),
        'position': os.environ.get('THROTTLE_POSITION', '30/min'),
    },
}


# =============================================================================
# PLATFORM-SPECIFIC
# =============================================================================

AUDITLOG_INCLUDE_ALL_MODELS = False

# Face matching. The floor stops a client lowering the threshold until
# everything "matches"; scores are Pearson correlations (see
# core/face_recognition_service.py).
FACE_MATCH_DEFAULT_THRESHOLD = float(os.environ.get('FACE_MATCH_DEFAULT_THRESHOLD', '0.75'))
FACE_MATCH_MIN_THRESHOLD = float(os.environ.get('FACE_MATCH_MIN_THRESHOLD', '0.60'))

# Demo buttons on the dashboard may push test alerts to every screen. Only
# System_Admin can do this, and only while this is enabled.
ALLOW_DEMO_ALERTS = env_bool('ALLOW_DEMO_ALERTS', DEBUG)


# =============================================================================
# LOGGING
# =============================================================================

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'root': {'handlers': ['console'], 'level': 'INFO'},
    'loggers': {
        'django.db.backends': {
            'handlers': ['console'], 'level': 'WARNING', 'propagate': False,
        },
        'auditlog': {'handlers': ['console'], 'level': 'INFO'},
    },
}

# Tamper-evident audit sealing (core/audit_chain.py). Keep the seal file and a
# copy of its newest hash where the application cannot rewrite them, and set a
# secret key so the chain cannot be rebuilt from the file alone.
AUDIT_SEAL_FILE = os.environ.get('AUDIT_SEAL_FILE', str(BASE_DIR / 'audit_seals.jsonl'))
AUDIT_SEAL_KEY = os.environ.get('AUDIT_SEAL_KEY', '')
AUDIT_SEAL_SETTLE_SECONDS = int(os.environ.get('AUDIT_SEAL_SETTLE_SECONDS', '60'))

# Dashboard map. Free basemaps are built in (core/map_providers.py) and the map
# falls back to the next one, then to a plain outline, if tiles cannot load.
# MAP_DEFAULT_BASEMAP: esri-dark | esri-street | esri-satellite | opentopo | none
# To use your own (e.g. self-hosted) tile server set MAP_TILE_URL (needs {z}/{x}/{y}).
MAP_DEFAULT_BASEMAP = os.environ.get('MAP_DEFAULT_BASEMAP', 'esri-street')
MAP_TILE_URL = os.environ.get('MAP_TILE_URL', '')
MAP_TILE_SUBDOMAINS = os.environ.get('MAP_TILE_SUBDOMAINS', 'abc')
MAP_TILE_ATTRIBUTION = os.environ.get('MAP_TILE_ATTRIBUTION', '')

# Citizen registration and reporting (citizens app).
# CITIZEN_ID_KEY keys the hash that stops one card opening two accounts. Defaults to
# SECRET_KEY; set it separately and never change it afterwards (existing hashes would stop matching).
CITIZEN_ID_KEY = os.environ.get('CITIZEN_ID_KEY', '')
# How one-time codes are sent: console (dev only) | locmem (tests) | dotted.path.ToYourSmsBackend
SMS_BACKEND = os.environ.get('SMS_BACKEND', 'console' if DEBUG else '')
# A hosted DEMO (synthetic data, DEMO_ENVIRONMENT on) has DEBUG off, so the 'console' backend is refused. Setting this to 1
# lets it log one-time codes in the server log of a demo. Never for real people's phone numbers.
SMS_ALLOW_CONSOLE = env_bool('SMS_ALLOW_CONSOLE', False)
# Optional verifier that checks cards with the issuer (see citizens/identity.py).
CITIZEN_ID_VERIFIER = os.environ.get('CITIZEN_ID_VERIFIER', '')

# Languages offered on the citizen portal (comma separated). tw = Twi, ha = Hausa, ee = Eʋegbe.
# The translations are drafts until a native speaker has reviewed them (see citizens/translations.py).
CITIZEN_LANGUAGES = os.environ.get('CITIZEN_LANGUAGES', 'en,tw,ha')
# Citizen report photos: deleted by `manage.py prune_report_photos` after this many days.
CITIZEN_PHOTO_RETENTION_DAYS = int(os.environ.get('CITIZEN_PHOTO_RETENTION_DAYS', '90'))
CITIZEN_PHOTO_PROMOTED_RETENTION_DAYS = int(os.environ.get('CITIZEN_PHOTO_PROMOTED_RETENTION_DAYS', '365'))

# Directions for responders (OSRM-compatible routing server). The default is the free public demo server,
# which has no uptime promise and is for light use only: run your own OSRM/Valhalla instance for production.
# Only coordinates are sent. Set ROUTING_URL= (empty) to switch road routing off; the straight-line fallback
# and the map-app links still work.
ROUTING_URL = os.environ.get('ROUTING_URL', 'https://router.project-osrm.org')
ROUTING_TIMEOUT = float(os.environ.get('ROUTING_TIMEOUT', '6'))

# Shows the 'demo, synthetic data' banner on printed reports. Set DEMO_ENVIRONMENT=0 for a real deployment.
DEMO_ENVIRONMENT = os.environ.get('DEMO_ENVIRONMENT', '1') not in ('0', 'false', 'False', 'no')


# --- Two-factor sign-in (TOTP authenticator app) ---------------------------
# Opt-in. When on, users with these roles (and all superusers) must enter a code
# once per sign-in. See core/twofactor.py and the README.
TWOFACTOR_REQUIRED = env_bool('TWOFACTOR_REQUIRED', False)
TWOFACTOR_ROLES = tuple(r.strip() for r in os.environ.get(
    'TWOFACTOR_ROLES', 'Police_Supervisor,Oversight,System_Admin').split(',') if r.strip())
TWOFACTOR_SESSION_HOURS = float(os.environ.get('TWOFACTOR_SESSION_HOURS', '12'))

# The automated test suite must not depend on what a developer put in .env.
# (Tests that exercise two-factor switch it on explicitly with override_settings.)
if 'test' in sys.argv[1:2]:
    # Password hashing is deliberately slow; in tests it only wastes minutes.
    PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
    TWOFACTOR_REQUIRED = False


# Face cases and tracking. On by default only in a demo environment. A real deployment must switch it on deliberately,
# after NIA authorisation (L.I. 2523), a data protection impact assessment and an independent accuracy and bias test.
FACE_TRACKING_ENABLED = os.environ.get('FACE_TRACKING_ENABLED', '1' if DEMO_ENVIRONMENT else '0') in ('1', 'true', 'True', 'yes')
