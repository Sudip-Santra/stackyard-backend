"""
The single entry point for writing audit entries.

Call it inside the same `transaction.atomic()` block as the change it describes,
so the change and its log entry commit (or roll back) together. Record failures
*after* the failed transaction has rolled back, otherwise the entry is lost.
"""

from typing import Any

from apps.core.context import get_context

from .models import ActivityEntry


def record_activity(
    *,
    module: str,
    action: str,
    summary: str,
    actor=None,
    outcome: str = ActivityEntry.Outcome.SUCCESS,
    target: tuple[str, str, str] | tuple[str, str] | None = None,
    message: str = "",
    changes: list[dict[str, Any]] | None = None,
    metadata: dict[str, Any] | None = None,
    attempted_username: str = "",
    at=None,
) -> ActivityEntry:
    ctx = get_context()
    target_type, target_id, target_label = (tuple(target) + ("",) * 3)[:3] if target else ("", "", "")
    extra = {"at": at} if at is not None else {}
    return ActivityEntry.objects.create(
        **extra,
        module=module,
        action=action,
        outcome=outcome,
        summary=summary[:255],
        message=message,
        actor=actor if getattr(actor, "pk", None) else None,
        actor_username=getattr(actor, "username", "") or "",
        actor_full_name=getattr(actor, "full_name", "") or "",
        actor_role=getattr(actor, "role", "") or "",
        attempted_username=attempted_username,
        target_type=target_type,
        target_id=str(target_id),
        target_label=target_label,
        changes=changes or [],
        metadata={k: v for k, v in (metadata or {}).items() if v is not None},
        request_id=ctx.request_id,
        session_ref=ctx.session_ref,
        ip=ctx.ip,
        device=ctx.device,
    )
