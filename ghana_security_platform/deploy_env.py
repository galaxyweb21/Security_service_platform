"""
Small helpers for hosted deployments (Render and similar). Pure Python, no Django, so settings.py can use them
and they can be tested on their own.
"""

from urllib.parse import unquote, urlparse


def parse_database_url(url):
    """
    'postgres://user:pass@host:5432/dbname' -> a Django DATABASES entry. Returns None when the URL is empty or not PostgreSQL.
    Render gives a database connection string in this shape (DATABASE_URL).
    """
    if not url:
        return None
    parts = urlparse(url.strip())
    if parts.scheme not in ('postgres', 'postgresql') or not parts.hostname or not parts.path.strip('/'):
        return None
    return {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': unquote(parts.path.lstrip('/')),
        'USER': unquote(parts.username or ''),
        'PASSWORD': unquote(parts.password or ''),
        'HOST': parts.hostname,
        'PORT': str(parts.port or 5432),
        'CONN_MAX_AGE': 600,
        'OPTIONS': {'connect_timeout': 10},
    }


def host_settings(hostname):
    """The allowed host and trusted origin for a platform-supplied hostname such as myapp.onrender.com. Empty when none is given."""
    hostname = (hostname or '').strip().lower()
    if not hostname or '/' in hostname or ' ' in hostname:
        return [], []
    return [hostname], ['https://' + hostname]
