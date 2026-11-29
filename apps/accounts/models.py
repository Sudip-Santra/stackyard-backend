import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone

from apps.core.permissions import Role


class User(AbstractUser):
    """
    Application user. `is_active=False` means access has been removed: the
    account and its history are kept, but it cannot sign in or use tokens.
    """

    full_name = models.CharField(max_length=80)
    role = models.CharField(max_length=16, choices=Role.CHOICES, default=Role.TECHNICIAN)

    REQUIRED_FIELDS = ["full_name"]

    @property
    def role_label(self) -> str:
        return Role.LABELS.get(self.role, self.role)

    def __str__(self) -> str:
        return f"{self.username} ({self.role})"


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


class AuthTokenQuerySet(models.QuerySet):
    def active(self):
        return self.filter(expires_at__gt=timezone.now())


class AuthToken(models.Model):
    """
    One row per signed-in session. Only a SHA-256 hash of the bearer token is
    stored, so a database leak does not expose usable tokens. `ref` is a short,
    non-secret id shown in the audit log ("ses_…").
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tokens")
    key_hash = models.CharField(max_length=64, unique=True)
    ref = models.CharField(max_length=24, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(db_index=True)

    objects = AuthTokenQuerySet.as_manager()

    @classmethod
    def issue(cls, user) -> tuple["AuthToken", str]:
        """Create a session token; returns (row, raw_token). The raw token is shown once."""
        raw = secrets.token_urlsafe(32)
        token = cls.objects.create(
            user=user,
            key_hash=_hash(raw),
            ref=f"ses_{secrets.token_hex(5)}",
            expires_at=timezone.now() + timedelta(hours=settings.AUTH_TOKEN_TTL_HOURS),
        )
        return token, raw

    @classmethod
    def lookup(cls, raw: str) -> "AuthToken | None":
        return cls.objects.active().select_related("user").filter(key_hash=_hash(raw)).first()

    def __str__(self) -> str:
        return f"{self.ref} → {self.user_id}"
