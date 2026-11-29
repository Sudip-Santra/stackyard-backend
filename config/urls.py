from django.urls import include, path
from drf_spectacular.views import (
    SpectacularJSONAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

from apps.core.home import home
from apps.core.views import health

urlpatterns = [
    path("", home, name="home"),
    path("health/", health, name="health"),
    path("api/", include("apps.accounts.urls")),
    path("api/", include("apps.warehouse.urls")),
    path("api/", include("apps.shuttle.urls")),
    path("api/", include("apps.dashboard.urls")),
    path("api/", include("apps.activity.urls")),
    # API docs (FastAPI-style): /docs (Swagger UI), /redoc, /openapi.json
    path("openapi.json", SpectacularJSONAPIView.as_view(), name="openapi-schema"),
    path("docs", SpectacularSwaggerView.as_view(url_name="openapi-schema"), name="docs"),
    path("redoc", SpectacularRedocView.as_view(url_name="openapi-schema"), name="redoc"),
]
