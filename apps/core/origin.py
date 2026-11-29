"""
CSRF defence for cookie-authenticated requests.

A state-changing request that relies on the session cookie must carry an
`Origin` (or, failing that, `Referer`) header naming a trusted origin: one of
CORS_ALLOWED_ORIGINS (the UI) or the API's own origin (e.g. Swagger at /docs).
Browsers always send Origin on cross-origin POSTs and can't forge it, so a
malicious site can't ride on the user's cookie. Combined with SameSite=Lax.
"""

from urllib.parse import urlsplit

from django.conf import settings
from rest_framework import exceptions


def _origin_of(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""


def check_trusted_origin(request) -> None:
    origin = request.META.get("HTTP_ORIGIN") or _origin_of(request.META.get("HTTP_REFERER", ""))
    if not origin or origin == "null":
        raise exceptions.PermissionDenied("Request origin missing. Cross-site requests are not allowed.")
    trusted = set(settings.CORS_ALLOWED_ORIGINS)
    trusted.add(f"{request.scheme}://{request.get_host()}")
    if origin.rstrip("/") not in trusted:
        raise exceptions.PermissionDenied("Untrusted request origin.")
