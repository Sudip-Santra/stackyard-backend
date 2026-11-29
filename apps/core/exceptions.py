"""
Uniform error responses:

    {"detail": "Human readable message", "fieldErrors": {"field": "message"}}

`fieldErrors` keys match the request body's field names, so the frontend can
show each message under its input.
"""

from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


class DomainError(Exception):
    """A business-rule violation raised by a service (not an HTTP concern)."""

    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, detail: str, *, field_errors: dict[str, str] | None = None, status_code: int | None = None):
        super().__init__(detail)
        self.detail = detail
        self.field_errors = field_errors or {}
        if status_code is not None:
            self.status_code = status_code


class NotFound(DomainError):
    status_code = status.HTTP_404_NOT_FOUND


class Conflict(DomainError):
    status_code = status.HTTP_409_CONFLICT


def _first_message(value) -> str:
    if isinstance(value, (list, tuple)) and value:
        return _first_message(value[0])
    if isinstance(value, dict) and value:
        return _first_message(next(iter(value.values())))
    return str(value)


def api_exception_handler(exc, context):
    if isinstance(exc, DomainError):
        return Response(
            {"detail": exc.detail, "fieldErrors": exc.field_errors},
            status=exc.status_code,
        )

    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # unhandled -> Django 500

    if isinstance(exc, exceptions.ValidationError) and isinstance(response.data, dict):
        field_errors = {
            key: _first_message(val)
            for key, val in response.data.items()
            if key != "non_field_errors"
        }
        non_field = response.data.get("non_field_errors")
        response.data = {
            "detail": _first_message(non_field) if non_field else "Please fix the highlighted fields.",
            "fieldErrors": field_errors,
        }
    else:
        detail = response.data.get("detail") if isinstance(response.data, dict) else response.data
        response.data = {"detail": _first_message(detail), "fieldErrors": {}}

    if isinstance(exc, exceptions.PermissionDenied):
        _record_permission_denied(context)

    return response


def _record_permission_denied(context) -> None:
    request = context.get("request")
    view = context.get("view")
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated):
        return
    # Imported lazily: the activity app depends on core, not the other way round.
    from apps.activity.services import record_activity

    labels = [
        getattr(p, "action_label", None)
        for p in (view.get_permissions() if view else [])
        if not p.has_permission(request, view)
    ]
    action = next((label for label in labels if label), "perform this action")
    record_activity(
        module="auth",
        action="permission_denied",
        outcome="failure",
        actor=user,
        summary=f"{user.full_name} was denied: {action}",
        message="You don't have permission to do that.",
        metadata={"Endpoint": f"{request.method} {request.path}", "Role": user.role_label},
    )
