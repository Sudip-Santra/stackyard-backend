"""
Auditor dashboard figures.

Daily occupancy definition
--------------------------
For a past day D, "occupied" is the number of storage locations holding a
pallet at the **end of D** (23:59:59.999999 in WAREHOUSE_TIME_ZONE): pallets
loaded at or before that instant and not unloaded until after it. "Free" is
24 minus that. Today's value is the live count right now.

Values are derived from the pallet records (loaded_at / unloaded_at), so the
history is always consistent with current state: the last point equals what
the map shows, and every earlier point is explained by recorded movements.
The sample history comes from the reproducible demo stock in `seed_demo`.
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Count, Min, Q, Sum
from django.utils import timezone

from apps.warehouse.layout import COLUMNS, ROWS, STORAGE_CAPACITY, TRANSFER_POINT
from apps.warehouse.models import Movement, Pallet

HISTORY_DAYS = 7
DEFINITION = (
    "Past days: storage locations occupied at the end of the day (23:59:59, "
    f"{settings.WAREHOUSE_TIME_ZONE}). Today: live count. Derived from pallet load/unload times."
)


def _tz() -> ZoneInfo:
    return ZoneInfo(settings.WAREHOUSE_TIME_ZONE)


def _end_of_day(day: date) -> datetime:
    return datetime.combine(day, time.max, tzinfo=_tz())


def _occupied_at(moment: datetime) -> Q:
    return Q(loaded_at__lte=moment) & (Q(unloaded_at__isnull=True) | Q(unloaded_at__gt=moment))


def occupancy_history(days: int = HISTORY_DAYS, *, now: datetime | None = None) -> list[dict]:
    """`days` points, oldest first; the last one is today's live value."""
    now = now or timezone.now()
    today = timezone.localtime(now, _tz()).date()
    past = [today - timedelta(days=offset) for offset in range(days - 1, 0, -1)]

    # One query: a conditional COUNT per day end.
    counts = Pallet.objects.aggregate(
        **{f"d{i}": Count("id", filter=_occupied_at(_end_of_day(day))) for i, day in enumerate(past)}
    )
    live = Pallet.objects.filter(status=Pallet.Status.IN_STOCK).count()

    points = [
        {"date": day, "occupied": counts[f"d{i}"], "free": STORAGE_CAPACITY - counts[f"d{i}"], "live": False}
        for i, day in enumerate(past)
    ]
    points.append({"date": today, "occupied": live, "free": STORAGE_CAPACITY - live, "live": True})
    return points


def summary(*, now: datetime | None = None) -> dict:
    now = now or timezone.now()
    in_stock = Pallet.objects.filter(status=Pallet.Status.IN_STOCK)
    totals = in_stock.aggregate(pallets=Count("id"), units=Sum("quantity"), oldest=Min("loaded_at"))
    occupied = totals["pallets"]

    by_location = set(in_stock.values_list("location_id", flat=True))
    by_row = []
    for row in ROWS:
        codes = [f"{c}{row}" for c in COLUMNS if f"{c}{row}" != TRANSFER_POINT]
        by_row.append({"row": row, "capacity": len(codes), "occupied": sum(c in by_location for c in codes)})

    since = now - timedelta(hours=24)
    moves = Movement.objects.filter(at__gte=since).aggregate(
        loads=Count("id", filter=Q(type=Movement.Type.LOAD)),
        unloads=Count("id", filter=Q(type=Movement.Type.UNLOAD)),
    )

    oldest = in_stock.order_by("loaded_at").first()
    return {
        "capacity": STORAGE_CAPACITY,
        "occupied": occupied,
        "free": STORAGE_CAPACITY - occupied,
        "utilization": round(occupied / STORAGE_CAPACITY * 100, 1),
        "unitsInStock": totals["units"] or 0,
        "palletsInStock": occupied,
        "movements24h": moves,
        "byRow": by_row,
        "oldestPallet": (
            {"palletNumber": oldest.pallet_number, "location": oldest.location_id, "loadedAt": oldest.loaded_at}
            if oldest
            else None
        ),
        "generatedAt": now,
    }
