"""
Stock operations. Each runs in one transaction:

    lock the location row → check rules → write pallet + movement →
    park the shuttle at A1 → record activity

Concurrency: `select_for_update()` serialises competing requests for the same
location on PostgreSQL (SQLite serialises all writers anyway). The partial
unique constraints on Pallet are the final guard: if two requests still race,
the loser hits IntegrityError, which is turned into a 409 Conflict.
"""

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.activity.services import record_activity
from apps.core.exceptions import Conflict, DomainError, NotFound
from apps.shuttle.models import Shuttle

from .layout import STORAGE_CAPACITY, TRANSFER_POINT
from .models import Location, Movement, Pallet

FAULT_MESSAGE = "The shuttle is reporting a fault. Stock operations are paused."


def _fail(*, actor, action: str, summary: str, error: DomainError, target=None, metadata=None):
    """Record a rejected operation (after its transaction rolled back), then re-raise."""
    record_activity(
        module="stock",
        action=action,
        outcome="failure",
        actor=actor,
        summary=summary,
        message=error.detail,
        target=target,
        metadata={**(metadata or {}), **{f"Error · {k}": v for k, v in error.field_errors.items()}},
    )
    raise error


def _ready_shuttle() -> Shuttle:
    shuttle = Shuttle.primary()
    if shuttle is None:
        raise Conflict("No shuttle is configured for this warehouse.")
    if shuttle.status == Shuttle.Status.FAULT:
        raise Conflict(FAULT_MESSAGE)
    return shuttle


def _park(shuttle: Shuttle) -> None:
    """Operations complete immediately: the shuttle ends back at the transfer point."""
    shuttle.position_id = TRANSFER_POINT
    shuttle.save(update_fields=["position", "updated_at"])


def occupied_count() -> int:
    return Pallet.objects.filter(status=Pallet.Status.IN_STOCK).count()


def in_stock_pallets():
    return Pallet.objects.filter(status=Pallet.Status.IN_STOCK).select_related("location", "loaded_by")


# --------------------------------------------------------------------------
# Load
# --------------------------------------------------------------------------


def load_pallet(*, actor, pallet_number: str, barcode: str, product: str, quantity: int, location: str) -> Pallet:
    """Palletize at A1, then the shuttle moves the pallet to `location`."""
    code = location.upper()
    attempt = {
        "Pallet number": pallet_number,
        "Barcode": barcode,
        "Item": product,
        "Quantity": quantity,
        "Destination": code,
    }
    try:
        with transaction.atomic():
            loc = Location.objects.select_for_update().filter(code=code).first()
            if loc is None:
                raise DomainError("Unknown location.", field_errors={"location": f"{code} is not on the floor"})
            if not loc.is_storage:
                raise DomainError(
                    "A1 is the transfer point and can't store pallets.",
                    field_errors={"location": "Choose a storage location (not A1)"},
                )

            stock = Pallet.objects.filter(status=Pallet.Status.IN_STOCK)
            field_errors = {}
            if stock.filter(pallet_number=pallet_number).exists():
                field_errors["palletNumber"] = "This pallet is already in stock"
            if stock.filter(barcode=barcode).exists():
                field_errors["barcode"] = "A pallet with this barcode is already in stock"
            if field_errors:
                raise Conflict("Please fix the highlighted fields.", field_errors=field_errors)
            if stock.filter(location=loc).exists():
                raise Conflict(
                    f"{code} was just filled by another session. Pick another location.",
                    field_errors={"location": f"{code} is no longer free"},
                )
            shuttle = _ready_shuttle()

            now = timezone.now()
            pallet = Pallet.objects.create(
                pallet_number=pallet_number,
                barcode=barcode,
                product=product,
                quantity=quantity,
                location=loc,
                loaded_at=now,
                loaded_by=actor,
            )
            Movement.objects.create(type=Movement.Type.LOAD, pallet=pallet, location=loc, performed_by=actor, at=now)
            _park(shuttle)
            _record_success(actor, pallet, shuttle, loading=True)
            return pallet
    except IntegrityError:
        # Lost a race the checks above couldn't see (constraint is the final guard).
        error = Conflict(
            f"{code} or this pallet was just taken by another session. Refresh and try again.",
            field_errors={"location": f"{code} is no longer free"},
        )
        _fail(actor=actor, action="load_failed", summary=f"Load of {pallet_number} to {code} failed",
              error=error, target=("location", code), metadata=attempt)
    except DomainError as error:
        _fail(actor=actor, action="load_failed", summary=f"Load of {pallet_number} to {code} failed",
              error=error, target=("location", code), metadata=attempt)


# --------------------------------------------------------------------------
# Unload
# --------------------------------------------------------------------------


def unload_pallet(*, actor, location: str) -> Pallet:
    """The shuttle returns the pallet at `location` to A1; it leaves stock."""
    code = location.upper()
    try:
        with transaction.atomic():
            loc = Location.objects.select_for_update().filter(code=code).first()
            if loc is None:
                raise NotFound(f"Location {code} does not exist.")
            if not loc.is_storage:
                raise DomainError("A1 is the transfer point and holds no stock.")
            pallet = Pallet.objects.filter(status=Pallet.Status.IN_STOCK, location=loc).first()
            if pallet is None:
                raise Conflict(f"{code} is already empty. It may have been unloaded in another session.")
            shuttle = _ready_shuttle()

            now = timezone.now()
            pallet.status = Pallet.Status.UNLOADED
            pallet.location = None
            pallet.unloaded_at = now
            pallet.unloaded_by = actor
            pallet.save(update_fields=["status", "location", "unloaded_at", "unloaded_by"])
            Movement.objects.create(type=Movement.Type.UNLOAD, pallet=pallet, location=loc, performed_by=actor, at=now)
            _park(shuttle)
            pallet.location_code = code  # for the response; the row's location is now NULL
            _record_success(actor, pallet, shuttle, loading=False, code=code)
            return pallet
    except DomainError as error:
        _fail(actor=actor, action="unload_failed", summary=f"Unload from {code} failed",
              error=error, target=("location", code), metadata={"Location": code})


def _record_success(actor, pallet: Pallet, shuttle: Shuttle, *, loading: bool, code: str | None = None) -> None:
    code = code or pallet.location_id
    occupied = f"{occupied_count()} / {STORAGE_CAPACITY}"
    details = {
        "Pallet number": pallet.pallet_number,
        "Barcode": pallet.barcode,
        "Item": pallet.product,
        "Quantity": pallet.quantity,
        "Location": code,
    }
    if loading:
        record_activity(
            module="stock", action="pallet_loaded", actor=actor,
            summary=f"{pallet.pallet_number} loaded to {code}",
            target=("pallet", pallet.pallet_number, pallet.product),
            changes=[{"field": f"Location {code}", "from": "Free", "to": pallet.pallet_number}],
            metadata={**details, "Occupied after": occupied},
        )
    else:
        record_activity(
            module="stock", action="pallet_unloaded", actor=actor,
            summary=f"{pallet.pallet_number} unloaded from {code} to A1",
            target=("pallet", pallet.pallet_number, pallet.product),
            changes=[{"field": f"Location {code}", "from": pallet.pallet_number, "to": "Free"}],
            metadata={
                **details,
                "Stored since": pallet.loaded_at.isoformat(),
                "Loaded by": getattr(pallet.loaded_by, "username", ""),
                "Occupied after": occupied,
            },
        )
    record_activity(
        module="shuttle", action="shuttle_transfer", actor=actor,
        summary=f"{shuttle.code} moved {pallet.pallet_number}: "
        + (f"A1 → {code}" if loading else f"{code} → A1"),
        target=("pallet", pallet.pallet_number, pallet.product),
        metadata={
            "Shuttle": shuttle.code,
            "From": TRANSFER_POINT if loading else code,
            "To": code if loading else TRANSFER_POINT,
            "Reason": "Load" if loading else "Unload",
            "Battery": f"{shuttle.battery}%",
        },
    )
