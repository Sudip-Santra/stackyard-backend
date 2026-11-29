"""Read-side queries for the activity log."""

import re

from django.db.models import Count, Q, TextField
from django.db.models.functions import Cast

from .models import ActivityEntry

_ID_RE = re.compile(r"^#?(\d+)$")

SEARCH_FIELDS = (
    "summary",
    "action",
    "message",
    "actor_username",
    "actor_full_name",
    "attempted_username",
    "target_id",
    "target_label",
    "request_id",
    "session_ref",
    "ip",
    "metadata_text",
)


def search_activity(*, q: str = "", modules=None, outcome=None, from_=None, to=None):
    """
    Returns (filtered queryset, per-module counts). Module counts ignore the
    module filter so the UI chips can show how many events each module has
    under the other filters.
    """
    qs = ActivityEntry.objects.all()
    if from_:
        qs = qs.filter(at__gte=from_)
    if to:
        qs = qs.filter(at__lte=to)
    if outcome:
        qs = qs.filter(outcome=outcome)
    q = (q or "").strip()
    if q:
        qs = qs.annotate(metadata_text=Cast("metadata", TextField()))
        cond = Q()
        for field in SEARCH_FIELDS:
            cond |= Q(**{f"{field}__icontains": q})
        if match := _ID_RE.match(q):
            cond |= Q(pk=int(match.group(1)))
        qs = qs.filter(cond)

    counts = {m.value: 0 for m in ActivityEntry.Module}
    for row in qs.order_by().values("module").annotate(n=Count("id")):
        counts[row["module"]] = row["n"]

    if modules:
        qs = qs.filter(module__in=modules)
    return qs.order_by("-at", "-id"), counts
