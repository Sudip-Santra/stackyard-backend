import re
import secrets

from django.conf import settings

from .context import RequestContext, reset_context, set_context

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


def describe_device(user_agent: str) -> str:
    """Coarse, human-readable client description for the audit log."""
    ua = user_agent or ""
    if not ua:
        return "Unknown client"
    if "Edg/" in ua:
        browser = "Edge"
    elif "Chrome/" in ua:
        browser = "Chrome"
    elif "Firefox/" in ua:
        browser = "Firefox"
    elif "Safari/" in ua:
        browser = "Safari"
    elif "python-requests" in ua or "curl" in ua.lower():
        browser = "API client"
    else:
        browser = "Browser"
    if "Windows" in ua:
        os_name = "Windows"
    elif "Android" in ua:
        os_name = "Android"
    elif "iPhone" in ua or "iPad" in ua:
        os_name = "iOS"
    elif "Mac OS" in ua:
        os_name = "macOS"
    elif "Linux" in ua:
        os_name = "Linux"
    else:
        os_name = "Unknown OS"
    mobile = " · mobile" if "Mobi" in ua else ""
    return f"{browser} · {os_name}{mobile}"


def client_ip(request) -> str:
    # Only trust X-Forwarded-For when explicitly configured (behind a known proxy).
    if settings.TRUST_X_FORWARDED_FOR:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")


class RequestContextMiddleware:
    """Attaches a request id + client info to the request context and response."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.META.get("HTTP_X_REQUEST_ID", "")
        request_id = incoming if _REQUEST_ID_RE.match(incoming) else f"req_{secrets.token_hex(6)}"
        token = set_context(
            RequestContext(
                request_id=request_id,
                ip=client_ip(request),
                device=describe_device(request.META.get("HTTP_USER_AGENT", "")),
            )
        )
        try:
            response = self.get_response(request)
        finally:
            reset_context(token)
        response["X-Request-ID"] = request_id
        return response
