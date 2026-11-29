from django.conf import settings
from django.db import models
from django.utils import timezone


class ActivityEntry(models.Model):
    """
    Append-only audit trail. Actor details are snapshotted so the history stays
    accurate even if the user is later renamed, re-roled or deactivated.
    """

    class Module(models.TextChoices):
        AUTH = "auth", "Authentication"
        STOCK = "stock", "Stock"
        SHUTTLE = "shuttle", "Shuttle"
        USERS = "users", "Users"

    class Outcome(models.TextChoices):
        SUCCESS = "success", "Success"
        FAILURE = "failure", "Failure"

    at = models.DateTimeField(default=timezone.now, db_index=True)
    module = models.CharField(max_length=16, choices=Module.choices)
    action = models.CharField(max_length=40)
    outcome = models.CharField(max_length=8, choices=Outcome.choices, default=Outcome.SUCCESS)
    summary = models.CharField(max_length=255)
    message = models.TextField(blank=True)

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="activity",
    )
    actor_username = models.CharField(max_length=150, blank=True)
    actor_full_name = models.CharField(max_length=150, blank=True)
    actor_role = models.CharField(max_length=16, blank=True)
    attempted_username = models.CharField(max_length=150, blank=True)

    target_type = models.CharField(max_length=16, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    target_label = models.CharField(max_length=255, blank=True)

    changes = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    request_id = models.CharField(max_length=64, blank=True)
    session_ref = models.CharField(max_length=32, blank=True)
    ip = models.CharField(max_length=64, blank=True)
    device = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["-at", "-id"]
        indexes = [
            models.Index(fields=["module", "at"]),
            models.Index(fields=["outcome", "at"]),
        ]

    def __str__(self) -> str:
        return f"#{self.pk} {self.action} {self.summary}"
