"""
Role-based access control.

Each API view declares which of these it needs (the DRF equivalent of a FastAPI
`Depends(require_role(...))`). Authentication runs first; a failed check returns
403 and is recorded in the activity log by the exception handler.

    Feature                         admin  auditor  technician
    view map / pallets / shuttle      ✓       ✓         ✓
    load / unload                     ✓                 ✓
    dashboard + activity log          ✓       ✓
    user administration               ✓
"""

from rest_framework.permissions import BasePermission


class Role:
    ADMIN = "admin"
    AUDITOR = "auditor"
    TECHNICIAN = "technician"

    CHOICES = [(ADMIN, "Admin"), (AUDITOR, "Auditor"), (TECHNICIAN, "Technician")]
    LABELS = dict(CHOICES)

    #: Roles an admin may grant from the app (brief §2: "assign auditor or
    #: technician roles"). Admin accounts are provisioned by setup (seed_demo),
    #: so a compromised admin session can't mint further admins.
    ASSIGNABLE = (AUDITOR, TECHNICIAN)
    ASSIGNABLE_CHOICES = [(AUDITOR, "Auditor"), (TECHNICIAN, "Technician")]


class _RolePermission(BasePermission):
    allowed_roles: frozenset[str] = frozenset()
    message = "You don't have permission to do that."
    #: Short phrase used in the audit log: "<user> was denied: <action>"
    action_label = "perform this action"

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.role in self.allowed_roles)


class IsAdmin(_RolePermission):
    allowed_roles = frozenset({Role.ADMIN})
    action_label = "manage users"


class IsAuditorOrAdmin(_RolePermission):
    allowed_roles = frozenset({Role.ADMIN, Role.AUDITOR})
    action_label = "view audit data"


class CanOperateStock(_RolePermission):
    allowed_roles = frozenset({Role.ADMIN, Role.TECHNICIAN})
    action_label = "load or unload pallets"
