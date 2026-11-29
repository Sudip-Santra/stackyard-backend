from datetime import timedelta

from django.utils import timezone
from rest_framework import authentication, exceptions

from apps.core.context import update_context

from .models import AuthToken

# Avoid a DB write on every request (the map polls every 5s).
_TOUCH_INTERVAL = timedelta(minutes=1)


class BearerTokenAuthentication(authentication.BaseAuthentication):
    """`Authorization: Bearer <token>` against hashed, expiring AuthToken rows."""

    keyword = "Bearer"

    def authenticate(self, request):
        header = authentication.get_authorization_header(request).decode("latin-1")
        if not header:
            return None
        parts = header.split()
        if len(parts) != 2 or parts[0].lower() != self.keyword.lower():
            raise exceptions.AuthenticationFailed("Invalid Authorization header. Use: Bearer <token>.")

        token = AuthToken.lookup(parts[1])
        if token is None:
            raise exceptions.AuthenticationFailed("Your session has expired. Sign in again.")
        if not token.user.is_active:
            raise exceptions.AuthenticationFailed("Access for this account has been removed.")

        now = timezone.now()
        if token.last_used_at is None or now - token.last_used_at > _TOUCH_INTERVAL:
            AuthToken.objects.filter(pk=token.pk).update(last_used_at=now)

        update_context(session_ref=token.ref)
        return token.user, token

    def authenticate_header(self, request):
        # Makes DRF answer 401 (not 403) for missing/invalid credentials.
        return self.keyword
