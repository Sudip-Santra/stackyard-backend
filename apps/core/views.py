import time

from django.conf import settings
from django.db import DatabaseError, connection
from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

HealthResponse = inline_serializer(
    name="HealthResponse",
    fields={
        "status": serializers.ChoiceField(choices=["ok", "degraded"]),
        "service": serializers.CharField(),
        "version": serializers.CharField(),
        "time": serializers.DateTimeField(),
        "checks": inline_serializer(
            name="HealthChecks",
            fields={
                "database": inline_serializer(
                    name="DatabaseCheck",
                    fields={
                        "status": serializers.ChoiceField(choices=["up", "down"]),
                        "engine": serializers.CharField(),
                        "latency_ms": serializers.FloatField(required=False),
                        "error": serializers.CharField(required=False),
                    },
                )
            },
        ),
    },
)


def check_database() -> dict:
    """Round-trip a trivial query and report status, engine and latency."""
    engine = connection.vendor  # "postgresql" | "sqlite" | ...
    started = time.perf_counter()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError as exc:
        return {
            "status": "down",
            "engine": engine,
            # Class name only: don't leak hostnames/credentials in a public endpoint.
            "error": exc.__class__.__name__,
        }
    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    return {"status": "up", "engine": engine, "latency_ms": latency_ms}


@extend_schema(
    tags=["System"],
    summary="Health / readiness check",
    auth=[],
    responses={
        200: OpenApiResponse(HealthResponse, description="API and database are up"),
        503: OpenApiResponse(HealthResponse, description="Database unreachable"),
    },
)
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def health(request):
    """
    Readiness probe. Public (no auth) so the evaluator and hosting platform can
    poll it. Returns 200 only when the API *and* its database are usable,
    otherwise 503 so orchestrators treat the instance as not ready.
    """
    database = check_database()
    healthy = database["status"] == "up"
    return Response(
        {
            "status": "ok" if healthy else "degraded",
            "service": "stackyard-api",
            "version": settings.APP_VERSION,
            "time": timezone.now().isoformat(),
            "checks": {"database": database},
        },
        status=200 if healthy else 503,
        headers={"Cache-Control": "no-store"},
    )
