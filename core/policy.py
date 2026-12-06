"""
Access policy: which role may do what.

This module is deliberately free of Django / DRF imports so the policy can be
unit-tested on its own and imported from anywhere (views, consumers, templates
helpers, management commands) without side effects.

Every rule in the platform that says "who may see X" should read from the sets
below, so the whole policy can be reviewed in one place.
"""

# ----------------------------------------------------------------------
# Role names (must match the groups created in core/migrations/0001)
# ----------------------------------------------------------------------

POLICE = 'Police'
SUPERVISOR = 'Police_Supervisor'     # approves wanted/stolen flags; no face tools
GNFS = 'GNFS'
NADMO = 'NADMO'
NIA = 'NIA_Operator'
DVLA = 'DVLA_Operator'
NSB = 'NSB_Analyst'
OVERSIGHT = 'Oversight'
ADMIN = 'System_Admin'

ALL_ROLES = (POLICE, SUPERVISOR, GNFS, NADMO, NIA, DVLA, NSB, OVERSIGHT, ADMIN)


# ----------------------------------------------------------------------
# Policy sets
# ----------------------------------------------------------------------
# System_Admin is in every set so administrators are never locked out.
# Superusers bypass the sets entirely (see has_any_role).

# Who may open the dashboard at all.
DASHBOARD_ROLES = frozenset({POLICE, SUPERVISOR, GNFS, NADMO, NSB, OVERSIGHT, ADMIN})

# Persons: "Full person records: Police only" (see identities/views.py).
PERSON_RECORD_ROLES = frozenset({POLICE, ADMIN})
PERSON_LOOKUP_ROLES = frozenset({NIA, POLICE, ADMIN})      # Ghana Card PIN check
WANTED_VIEW_ROLES = frozenset({POLICE, SUPERVISOR, NSB, ADMIN})

# Vehicles.
VEHICLE_RECORD_ROLES = frozenset({DVLA, POLICE, ADMIN})
STOLEN_VIEW_ROLES = frozenset({POLICE, SUPERVISOR, DVLA, NSB, ADMIN})

# Incidents.
INCIDENT_READ_ROLES = frozenset({POLICE, SUPERVISOR, GNFS, NADMO, NSB, ADMIN})
INCIDENT_WRITE_ROLES = frozenset({POLICE, GNFS, ADMIN})
# Taking an evidence pack out of the platform is more sensitive than reading an incident: fewer roles, always audited.
EVIDENCE_EXPORT_ROLES = frozenset({POLICE, SUPERVISOR, OVERSIGHT, ADMIN})

# Biometrics. Matching identifies people, so it is the most restricted.
FACE_DETECT_ROLES = frozenset({POLICE, NSB, ADMIN})
FACE_MATCH_ROLES = frozenset({POLICE, NSB, ADMIN})
# Face cases (identify a person captured at a serious crime, then follow them for a short approved time).
# Opening and confirming is limited to those who may match faces. APPROVING tracking is a different person: a supervisor.
FACE_CASE_ROLES = FACE_MATCH_ROLES
FACE_TRACK_APPROVE_ROLES = frozenset({SUPERVISOR, ADMIN})

# Wanted / stolen flags (four-eyes control, see core/flag_rules.py).
# Requesting is open to officers; DECIDING is limited to supervisors and, unlike
# every other set here, superusers do NOT bypass it (see can_decide_flags).
# System_Admin is deliberately absent: whoever administers the platform must not
# also be able to approve who is flagged.
FLAG_REQUEST_ROLES = frozenset({POLICE, SUPERVISOR})
FLAG_DECIDE_ROLES = frozenset({SUPERVISOR})
FLAG_READ_ALL_ROLES = frozenset({SUPERVISOR, NSB, OVERSIGHT, ADMIN})   # officers see their own

# Response-unit registry (stations / units used by dispatch recommendations).
# Everyone who can read incidents can read the registry. Changing a unit's
# availability is limited to the agency that owns the unit (plus System_Admin);
# adding or editing units themselves is done in the Django admin (admins only).
UNIT_READ_ROLES = INCIDENT_READ_ROLES | {OVERSIGHT}

# Street-camera alerts. Operators who may write incidents review (confirm or dismiss)
# them; supervisors and oversight may look but not decide. Cameras themselves
# authenticate with a per-camera key, not a user role.
CAMERA_REVIEW_ROLES = INCIDENT_WRITE_ROLES
CAMERA_READ_ROLES = INCIDENT_WRITE_ROLES | {SUPERVISOR, OVERSIGHT}
UNIT_STATUS_ROLES = {
    'POLICE': frozenset({POLICE, SUPERVISOR, ADMIN}),
    'GNFS': frozenset({GNFS, ADMIN}),
    'AMBULANCE': frozenset({ADMIN}),
}

# Oversight of the platform itself.
AUDIT_READ_ROLES = frozenset({OVERSIGHT, ADMIN})
TIMELINE_ROLES = INCIDENT_READ_ROLES | {OVERSIGHT}    # who may read one incident's step-by-step history
SECURITY_EVENT_ROLES = frozenset({NSB, OVERSIGHT, ADMIN})


# ----------------------------------------------------------------------
# Live alert visibility
# ----------------------------------------------------------------------
# Alert category -> roles that may receive it over WebSocket.

ALERT_CATEGORY_ROLES = {
    'incident':   INCIDENT_READ_ROLES | {OVERSIGHT},
    'vehicle':    STOLEN_VIEW_ROLES,
    'person':     WANTED_VIEW_ROLES,
    'flag_request': FLAG_DECIDE_ROLES | {OVERSIGHT},
    'face_query': frozenset({POLICE, NSB, OVERSIGHT, ADMIN}),
    'face_match': frozenset({POLICE, NSB, OVERSIGHT, ADMIN}),
    'security':   SECURITY_EVENT_ROLES,
    'demo':       DASHBOARD_ROLES,
    'general':    DASHBOARD_ROLES,
}


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------

def user_roles(user):
    """
    Return the user's role names as a frozenset.

    The result is cached on the user object, so a request that checks
    several permissions hits the database once. Call from synchronous code
    only (wrap with database_sync_to_async in consumers).
    """
    if user is None or not getattr(user, 'is_authenticated', False):
        return frozenset()
    cached = getattr(user, '_gsp_roles', None)
    if cached is None:
        cached = frozenset(user.groups.values_list('name', flat=True))
        try:
            user._gsp_roles = cached
        except AttributeError:   # pragma: no cover - exotic user objects
            pass
    return cached


def roles_allow(roles, allowed, is_superuser=False):
    """True if any of `roles` is in `allowed` (superusers always pass)."""
    if is_superuser:
        return True
    return bool(set(roles) & set(allowed))


def has_any_role(user, allowed):
    """True if the (authenticated) user holds one of the `allowed` roles."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    return roles_allow(user_roles(user), allowed, getattr(user, 'is_superuser', False))


def can_decide_flags(user):
    """
    May this user approve or reject flag requests? Superusers get no shortcut:
    approval is a separation-of-duties control.
    """
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    return roles_allow(user_roles(user), FLAG_DECIDE_ROLES, is_superuser=False)


def can_update_unit_status(user, agency):
    """May this user change the availability of a unit belonging to `agency`?"""
    allowed = UNIT_STATUS_ROLES.get(agency)
    return bool(allowed) and has_any_role(user, allowed)


def alert_categories_for(roles, is_superuser=False):
    """The set of alert categories a user with these roles may receive."""
    return {
        category
        for category, allowed in ALERT_CATEGORY_ROLES.items()
        if roles_allow(roles, allowed, is_superuser)
    }
