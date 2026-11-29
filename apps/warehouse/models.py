from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from .layout import TRANSFER_POINT


class Location(models.Model):
    """One of the 25 floor cells. Rows are created by migration 0002 and never change."""

    class Kind(models.TextChoices):
        TRANSFER = "transfer", "Transfer point"
        STORAGE = "storage", "Storage"

    code = models.CharField(max_length=2, primary_key=True)
    column = models.CharField(max_length=1)
    row = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=8, choices=Kind.choices)

    class Meta:
        ordering = ["row", "column"]
        constraints = [
            models.UniqueConstraint(fields=["column", "row"], name="location_unique_cell"),
        ]

    @property
    def is_storage(self) -> bool:
        return self.kind == self.Kind.STORAGE

    def __str__(self) -> str:
        return self.code


class Pallet(models.Model):
    """
    A pallet that is, or was, in stock. Unloaded pallets are kept (status
    `unloaded`, location cleared) so movement history stays meaningful.

    Integrity is enforced by the database, not only by application checks:
      * at most one in-stock pallet per location        (one pallet per storage cell)
      * pallet numbers / barcodes unique among in-stock  (no duplicate physical pallet)
      * in-stock pallets have a location, and never A1   (A1 is transient)
    """

    class Status(models.TextChoices):
        IN_STOCK = "in_stock", "In stock"
        UNLOADED = "unloaded", "Unloaded"

    pallet_number = models.CharField(max_length=32)
    barcode = models.CharField(max_length=32)
    product = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1), MaxValueValidator(100_000)])
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.IN_STOCK)
    location = models.ForeignKey(
        Location, null=True, blank=True, on_delete=models.PROTECT, related_name="pallets"
    )

    loaded_at = models.DateTimeField()
    loaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    unloaded_at = models.DateTimeField(null=True, blank=True)
    unloaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        indexes = [models.Index(fields=["status", "loaded_at"])]
        constraints = [
            models.UniqueConstraint(
                fields=["location"], condition=Q(status="in_stock"), name="one_pallet_per_location"
            ),
            models.UniqueConstraint(
                fields=["pallet_number"], condition=Q(status="in_stock"), name="unique_in_stock_pallet_number"
            ),
            models.UniqueConstraint(
                fields=["barcode"], condition=Q(status="in_stock"), name="unique_in_stock_barcode"
            ),
            models.CheckConstraint(
                condition=Q(status="unloaded") | (Q(location__isnull=False) & ~Q(location=TRANSFER_POINT)),
                name="in_stock_pallet_in_storage_location",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=1) & Q(quantity__lte=100_000), name="pallet_quantity_range"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.pallet_number} @ {self.location_id or '-'}"


class Movement(models.Model):
    """Every shuttle transfer: load (A1 → location) or unload (location → A1)."""

    class Type(models.TextChoices):
        LOAD = "load", "Load"
        UNLOAD = "unload", "Unload"

    type = models.CharField(max_length=8, choices=Type.choices)
    pallet = models.ForeignKey(Pallet, on_delete=models.PROTECT, related_name="movements")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="movements")
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-at", "-id"]

    def __str__(self) -> str:
        return f"{self.type} {self.pallet_id} {self.location_id}"
