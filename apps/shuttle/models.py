from django.db import models
from django.db.models import Q


class Shuttle(models.Model):
    """
    The floor shuttle. Values live in the database (brief §3); there is no
    hardware link, so status/battery only change via data, not simulation.
    """

    class Status(models.TextChoices):
        IDLE = "idle", "Idle"
        BUSY = "busy", "Busy"
        CHARGING = "charging", "Charging"
        FAULT = "fault", "Fault"

    code = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=64)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.IDLE)
    battery = models.PositiveSmallIntegerField(default=100)
    position = models.ForeignKey(
        "warehouse.Location", on_delete=models.PROTECT, related_name="+", default="A1"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(battery__gte=0) & Q(battery__lte=100), name="shuttle_battery_0_100"),
        ]

    @classmethod
    def primary(cls) -> "Shuttle":
        """The single shuttle this warehouse has (created by migration)."""
        return cls.objects.select_related("position").order_by("id").first()

    def __str__(self) -> str:
        return self.code
