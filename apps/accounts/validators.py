import re

from django.core.exceptions import ValidationError

USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,30}$")


def validate_username(value: str) -> None:
    if not USERNAME_RE.match(value):
        raise ValidationError("3–30 lowercase letters, digits, . _ -")


class PasswordPolicyValidator:
    """12–128 characters, no whitespace (the brief's rule for demo passwords)."""

    def validate(self, password, user=None):
        if re.search(r"\s", password):
            raise ValidationError("No spaces allowed.", code="password_whitespace")
        if len(password) < 12:
            raise ValidationError("At least 12 characters.", code="password_too_short")
        if len(password) > 128:
            raise ValidationError("At most 128 characters.", code="password_too_long")

    def get_help_text(self):
        return "12–128 characters, no spaces."
