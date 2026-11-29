"""
Request/response shapes (the DRF counterpart of Pydantic models).

JSON uses camelCase to match the TypeScript frontend (`fullName`, `isActive`…).
"""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.core.permissions import Role

from .validators import validate_username


class UserSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(read_only=True)
    fullName = serializers.CharField(source="full_name", read_only=True)
    role = serializers.ChoiceField(choices=Role.CHOICES, read_only=True)
    isActive = serializers.BooleanField(source="is_active", read_only=True)
    createdAt = serializers.DateTimeField(source="date_joined", read_only=True)
    lastLoginAt = serializers.DateTimeField(source="last_login", read_only=True, allow_null=True)


class LoginRequestSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150, trim_whitespace=True)
    password = serializers.CharField(max_length=128, trim_whitespace=False, style={"input_type": "password"})


class LoginResponseSerializer(serializers.Serializer):
    """The session token itself is only sent as an HttpOnly cookie, never in the body."""

    expiresAt = serializers.DateTimeField()
    user = UserSerializer()


_ASSIGNABLE_ERROR = {"invalid_choice": "Only Auditor or Technician can be assigned."}


class UserCreateSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=30)
    fullName = serializers.CharField(max_length=80, trim_whitespace=True)
    role = serializers.ChoiceField(choices=Role.ASSIGNABLE_CHOICES, error_messages=_ASSIGNABLE_ERROR)
    password = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)

    def validate_username(self, value: str) -> str:
        value = value.strip().lower()
        try:
            validate_username(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages[0]) from exc
        return value


class UserUpdateSerializer(serializers.Serializer):
    fullName = serializers.CharField(max_length=80, trim_whitespace=True, required=False)
    role = serializers.ChoiceField(
        choices=Role.ASSIGNABLE_CHOICES, required=False, error_messages=_ASSIGNABLE_ERROR
    )


class PasswordSerializer(serializers.Serializer):
    password = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)


class AccessSerializer(serializers.Serializer):
    isActive = serializers.BooleanField()
