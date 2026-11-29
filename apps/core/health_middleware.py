"""
Serve the readiness probe before Host-header validation.

Platform health checkers (e.g. Render's) call /health/ on the instance's internal
address, so their Host header isn't in ALLOWED_HOSTS and Django would answer
400 (DisallowedHost) before the view runs. The probe returns nothing that
depends on the host, so it is safe to answer here; every other path still goes
through normal host validation.
"""

from django.utils.deprecation import MiddlewareMixin

HEALTH_PATH = "/health/"


class HealthCheckMiddleware(MiddlewareMixin):
    def process_request(self, request):
        if request.path == HEALTH_PATH and request.method in ("GET", "HEAD"):
            from .views import health  # local import: views import DRF

            response = health(request)
            response.render()
            return response
        return None
