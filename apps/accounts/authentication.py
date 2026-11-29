"""
Session authentication.

Browsers authenticate with an HttpOnly cookie set by POST /api/auth/login
(JavaScript can't read it, so XSS can't steal the session). API clients and
tests may instead send `Authorization: Bearer <token>`.

The token is random, stored only as a SHA-256 hash, and expires after
AUTH_TOKEN_TTL_DAYS. Sign-out, password reset and access removal delete it
server-side, so a session can be revoked at any time.

Because browsers attach cookies automatically, cookie-authenticated unsafe
requests (POST/PATCH/…) must come from a trusted Origin (see `origin_check`).
"""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework import authentication, exceptions

from apps.core.context import update_context
from apps.core.origin import check_trusted_origin

from .models import AuthToken

# Avoid a DB write on every request (the map polls every 5s).
_TOUCH_INTERVAL = timedelta(minutes=1)
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class SessionTokenAuthentication(authentication.BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        header = authentication.get_authorization_header(request).decode("latin-1")
        if header:
            parts = header.split()
            if len(parts) != 2 or parts[0].lower() != self.keyword.lower():
                raise exceptions.AuthenticationFailed("Invalid Authorization header. Use: Bearer <token>.")
            return self._resolve(parts[1])

        raw = request.COOKIES.get(settings.AUTH_COOKIE_NAME)
        if not raw:
            return None
        if request.method not in _SAFE_METHODS:
            # Cookie auth is ambient: guard state-changing requests against CSRF.
            check_trusted_origin(request)
        return self._resolve(raw)

    def _resolve(self, raw: str):
        token = AuthToken.lookup(raw)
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


def set_session_cookie(response, raw_token: str, expires_at) -> None:
    # Cookie lifetime matches the token row exactly (Django derives Expires from max_age).
    max_age = max(0, round((expires_at - timezone.now()).total_seconds()))
    response.set_cookie(
        settings.AUTH_COOKIE_NAME,
        raw_token,
        max_age=max_age,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
        domain=settings.AUTH_COOKIE_DOMAIN,
        path="/",
    )


def clear_session_cookie(response) -> None:
    response.delete_cookie(
        settings.AUTH_COOKIE_NAME,
        path="/",
        domain=settings.AUTH_COOKIE_DOMAIN,
        samesite=settings.AUTH_COOKIE_SAMESITE,
    )
