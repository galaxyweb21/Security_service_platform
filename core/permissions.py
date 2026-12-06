"""
DRF permission classes, generated from the single access policy in core/policy.py.

Every "who may do X" decision lives in policy.py; this module only adapts those
role sets to DRF. To change who can do something, edit policy.py.

Denials (401/403 on /api/) are written to the audit trail by
core.middleware.AccessDenialAuditMiddleware.

Note on composition: DRF's `A | B` operator works on permission *classes*, not
instances, so `[A() | B()]` raises TypeError. Use a role set instead - these
classes already express "any of these roles".
"""

from rest_framework.permissions import SAFE_METHODS, BasePermission

from . import policy


def roles_permission(name, allowed):
    """Build a permission class that admits users holding any role in `allowed`."""
    allowed = frozenset(allowed)

    class RolePermission(BasePermission):
        required_roles = sorted(allowed)
        message = 'Your role is not authorised for this action.'

        def has_permission(self, request, view):
            return policy.has_any_role(request.user, allowed)

        def has_object_permission(self, request, view, obj):
            return self.has_permission(request, view)

    RolePermission.__name__ = RolePermission.__qualname__ = name
    return RolePermission


# Persons
CanViewPersonRecords = roles_permission('CanViewPersonRecords', policy.PERSON_RECORD_ROLES)
CanLookupPerson = roles_permission('CanLookupPerson', policy.PERSON_LOOKUP_ROLES)
CanViewWanted = roles_permission('CanViewWanted', policy.WANTED_VIEW_ROLES)

# Vehicles
CanViewVehicleRecords = roles_permission('CanViewVehicleRecords', policy.VEHICLE_RECORD_ROLES)
CanViewStolen = roles_permission('CanViewStolen', policy.STOLEN_VIEW_ROLES)

# Incidents
CanReadIncidents = roles_permission('CanReadIncidents', policy.INCIDENT_READ_ROLES)
CanWriteIncidents = roles_permission('CanWriteIncidents', policy.INCIDENT_WRITE_ROLES)

# Street cameras
CanReadCameraAlerts = roles_permission('CanReadCameraAlerts', policy.CAMERA_READ_ROLES)
CanReviewCameraAlerts = roles_permission('CanReviewCameraAlerts', policy.CAMERA_REVIEW_ROLES)

# Biometrics
CanDetectFaces = roles_permission('CanDetectFaces', policy.FACE_DETECT_ROLES)
CanMatchFaces = roles_permission('CanMatchFaces', policy.FACE_MATCH_ROLES)

# Flag approvals
CanRequestFlags = roles_permission('CanRequestFlags', policy.FLAG_REQUEST_ROLES)


class CanDecideFlags(BasePermission):
    """
    Supervisors only, with NO superuser shortcut: approval is a separation-of-duties
    control, so even an administrator or superuser cannot approve flags.
    """
    message = 'Only a Police Supervisor can approve or reject flag requests.'

    def has_permission(self, request, view):
        return policy.can_decide_flags(request.user)


# Oversight of the platform itself
CanReadAuditTrail = roles_permission('CanReadAuditTrail', policy.AUDIT_READ_ROLES)


class ReadOnly(BasePermission):
    """Allow only safe HTTP methods (GET, HEAD, OPTIONS)."""

    def has_permission(self, request, view):
        return request.method in SAFE_METHODS


# Face cases
CanOpenFaceCases = roles_permission('CanOpenFaceCases', policy.FACE_CASE_ROLES)
CanApproveFaceTracking = roles_permission('CanApproveFaceTracking', policy.FACE_TRACK_APPROVE_ROLES)
