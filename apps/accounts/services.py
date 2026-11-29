"""
Account business rules. Views stay thin: they validate input shape, call one of
these functions and serialise the result.

Every operation writes an activity entry. Successful changes are recorded in
the same transaction as the change; rejected operations are recorded after the
(rolled back) attempt so the failure itself is never lost.
"""

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from apps.activity.services import record_activity
from apps.core.context import update_context
from apps.core.exceptions import DomainError, NotFound
from apps.core.permissions import Role

from .models import AuthToken, User

MODULE = "users"


def _user_target(user: User):
    return ("user", user.username, user.full_name)


def _fail(
    *,
    actor,
    action: str,
    summary: str,
    error: DomainError,
    target=None,
    metadata=None,
    module=MODULE,
    attempted_username: str = "",
):
    record_activity(
        module=module,
        action=action,
        outcome="failure",
        actor=actor,
        summary=summary,
        message=error.detail,
        target=target,
        metadata={**(metadata or {}), **{f"Error · {k}": v for k, v in error.field_errors.items()}},
        attempted_username=attempted_username,
    )
    raise error


def _check_password(password: str, user: User | None = None) -> None:
    try:
        validate_password(password, user)
    except DjangoValidationError as exc:
        raise DomainError(exc.messages[0], field_errors={"password": exc.messages[0]}) from exc


def _is_last_active_admin(user: User) -> bool:
    return (
        user.role == Role.ADMIN
        and user.is_active
        and not User.objects.filter(role=Role.ADMIN, is_active=True).exclude(pk=user.pk).exists()
    )


# --------------------------------------------------------------------------
# Authentication
# --------------------------------------------------------------------------


def login(*, username: str, password: str) -> tuple[User, AuthToken, str]:
    name = (username or "").strip().lower()
    user = User.objects.filter(username=name).first()

    if user is None:
        # Spend comparable time hashing so response timing doesn't reveal valid usernames.
        User().set_password(password)
        _fail(
            module="auth",
            actor=None,
            action="login_failed",
            summary=f'Sign-in failed for unknown user "{name}"',
            error=DomainError("Incorrect username or password."),
            metadata={"Reason": "Unknown username"},
            attempted_username=name[:150],
        )
    if not user.check_password(password):
        _fail(
            module="auth",
            actor=user,
            action="login_failed",
            summary=f"Sign-in failed for {user.full_name}",
            error=DomainError("Incorrect username or password."),
            metadata={"Reason": "Wrong password"},
        )
    if not user.is_active:
        _fail(
            module="auth",
            actor=user,
            action="login_failed",
            summary=f"Sign-in blocked for {user.full_name}",
            error=DomainError("Access for this account has been removed.", status_code=403),
            metadata={"Reason": "Access removed"},
        )

    with transaction.atomic():
        token, raw = AuthToken.issue(user)
        user.last_login = timezone.now()
        user.save(update_fields=["last_login"])
        update_context(session_ref=token.ref)
        record_activity(
            module="auth",
            action="login",
            actor=user,
            summary=f"{user.full_name} signed in",
            target=("session", token.ref),
            metadata={"Role": user.role_label, "Session expires": token.expires_at.isoformat()},
        )
    return user, token, raw


def logout(*, user: User, token: AuthToken) -> None:
    with transaction.atomic():
        ref = token.ref
        token.delete()
        record_activity(
            module="auth",
            action="logout",
            actor=user,
            summary=f"{user.full_name} signed out",
            target=("session", ref),
        )


# --------------------------------------------------------------------------
# User administration (admin only — enforced by the view's permission class)
# --------------------------------------------------------------------------


def create_user(*, actor: User, username: str, full_name: str, role: str, password: str) -> User:
    username = username.strip().lower()
    meta = {"Username": username, "Role": Role.LABELS.get(role, role)}
    summary = f'Creating user "{username}" failed'
    try:
        if role not in Role.ASSIGNABLE:
            raise DomainError("Only Auditor or Technician can be assigned.",
                              field_errors={"role": "Only Auditor or Technician can be assigned."})
        if User.objects.filter(username=username).exists():
            raise DomainError(
                "Please fix the highlighted fields.",
                field_errors={"username": "Username is already taken"},
                status_code=409,
            )
        _check_password(password)
    except DomainError as err:
        _fail(actor=actor, action="user_create_failed", summary=summary, error=err, metadata=meta)

    with transaction.atomic():
        user = User(username=username, full_name=full_name.strip(), role=role, is_active=True)
        user.set_password(password)
        user.save()
        record_activity(
            module=MODULE,
            action="user_created",
            actor=actor,
            summary=f"{user.full_name} added as {user.role_label}",
            target=_user_target(user),
            changes=[
                {"field": "Username", "from": None, "to": user.username},
                {"field": "Full name", "from": None, "to": user.full_name},
                {"field": "Role", "from": None, "to": user.role_label},
                {"field": "Password", "from": None, "to": "Set (hidden)"},
            ],
        )
    return user


def get_user(user_id: int) -> User:
    user = User.objects.filter(pk=user_id).first()
    if user is None:
        raise NotFound("User not found.")
    return user


def update_user(*, actor: User, user_id: int, full_name: str | None = None, role: str | None = None) -> User:
    user = get_user(user_id)
    new_name = full_name.strip() if full_name is not None else user.full_name
    new_role = role or user.role
    try:
        if new_role != user.role and user.pk == actor.pk:
            raise DomainError("You can't change your own role.", field_errors={"role": "You can't change your own role."})
        if new_role != user.role and user.role == Role.ADMIN:
            msg = "Admin accounts are provisioned at setup; their role can't be changed here."
            raise DomainError(msg, field_errors={"role": msg})
        if new_role not in Role.ASSIGNABLE and new_role != user.role:
            raise DomainError("Only Auditor or Technician can be assigned.",
                              field_errors={"role": "Only Auditor or Technician can be assigned."})
        if new_role != Role.ADMIN and _is_last_active_admin(user):
            raise DomainError(
                "At least one active admin must remain.",
                field_errors={"role": "This is the last active admin."},
            )
    except DomainError as err:
        _fail(
            actor=actor,
            action="user_update_failed",
            summary=f"Updating {user.full_name} failed",
            error=err,
            target=_user_target(user),
        )

    changes = [
        c
        for c in (
            {"field": "Full name", "from": user.full_name, "to": new_name},
            {"field": "Role", "from": user.role_label, "to": Role.LABELS[new_role]},
        )
        if c["from"] != c["to"]
    ]
    with transaction.atomic():
        user.full_name, user.role = new_name, new_role
        user.save(update_fields=["full_name", "role"])
        record_activity(
            module=MODULE,
            action="user_updated",
            actor=actor,
            summary=f"{user.full_name} updated" if changes else f"{user.full_name} saved with no changes",
            target=_user_target(user),
            changes=changes,
        )
    return user


def set_password(*, actor: User, user_id: int, password: str, current_token: AuthToken | None = None) -> int:
    """Sets a new password and signs the user out everywhere (except the caller's own session)."""
    user = get_user(user_id)
    try:
        _check_password(password, user)
    except DomainError as err:
        _fail(
            actor=actor,
            action="password_reset",
            summary=f"Password reset for {user.full_name} failed",
            error=err,
            target=_user_target(user),
        )
    with transaction.atomic():
        user.set_password(password)
        user.save(update_fields=["password"])
        tokens = AuthToken.objects.filter(user=user)
        if current_token is not None:
            tokens = tokens.exclude(pk=current_token.pk)
        revoked, _ = tokens.delete()
        record_activity(
            module=MODULE,
            action="password_reset",
            actor=actor,
            summary=f"Password reset for {user.full_name}",
            target=_user_target(user),
            changes=[{"field": "Password", "from": "(hidden)", "to": "(hidden, changed)"}],
            metadata={"Sessions revoked": revoked},
        )
    return revoked


def set_access(*, actor: User, user_id: int, is_active: bool) -> User:
    user = get_user(user_id)
    action = "access_restored" if is_active else "access_removed"
    try:
        if user.pk == actor.pk:
            raise DomainError("You can't change access for your own account.")
        if not is_active and _is_last_active_admin(user):
            raise DomainError("At least one active admin must remain.")
    except DomainError as err:
        verb = "Restoring" if is_active else "Removing"
        _fail(
            actor=actor,
            action=action,
            summary=f"{verb} access for {user.full_name} failed",
            error=err,
            target=_user_target(user),
        )

    with transaction.atomic():
        before = user.is_active
        user.is_active = is_active
        user.save(update_fields=["is_active"])
        revoked = 0 if is_active else AuthToken.objects.filter(user=user).delete()[0]
        record_activity(
            module=MODULE,
            action=action,
            actor=actor,
            summary=f"Access {'restored' if is_active else 'removed'} for {user.full_name}",
            target=_user_target(user),
            changes=[
                {
                    "field": "Status",
                    "from": "Active" if before else "Access removed",
                    "to": "Active" if is_active else "Access removed",
                }
            ],
            metadata=None if is_active else {"Sessions revoked": revoked},
        )
    return user
