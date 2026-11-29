from django.conf import settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension


class SessionTokenScheme(OpenApiAuthenticationExtension):
    """Documents both ways to authenticate in /docs."""

    target_class = "apps.accounts.authentication.SessionTokenAuthentication"
    name = ["SessionCookie", "BearerAuth"]

    def get_security_definition(self, auto_schema):
        return [
            {
                "type": "apiKey",
                "in": "cookie",
                "name": settings.AUTH_COOKIE_NAME,
                "description": "HttpOnly cookie set by POST /api/auth/login. "
                "In Swagger, just call login first; the browser sends the cookie automatically.",
            },
            {
                "type": "http",
                "scheme": "bearer",
                "description": "For API clients and tests: the session token as a Bearer header.",
            },
        ]
