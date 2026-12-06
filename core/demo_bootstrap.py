"""Decides what `manage.py bootstrap_demo` does. Pure Python, so it can be tested without Django."""


def plan(demo_environment, password, already_done):
    """What to do, as a list of step names. Pure, so it can be tested. Raises ValueError for an unsafe or incomplete setup."""
    if not demo_environment:
        raise ValueError('DEMO_ENVIRONMENT is off, so this looks like a real deployment. Nothing was changed.')
    if already_done:
        return []
    if not password or len(password) < 12:
        raise ValueError('Set DEMO_USER_PASSWORD to a long password (12 characters or more) first.')
    return ['users', 'data', 'registry', 'units', 'cameras']
