from django.conf import settings
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsAuditorOrAdmin
from apps.core.serializers import ErrorSerializer
from apps.warehouse.layout import STORAGE_CAPACITY

from . import services
from .serializers import DashboardSummarySerializer, OccupancyHistorySerializer

FORBIDDEN = {403: OpenApiResponse(ErrorSerializer, description="Technicians can't view the dashboard")}


class DashboardSummaryView(APIView):
    """Auditor dashboard figures (auditors and admins only)."""

    permission_classes = [IsAuditorOrAdmin]

    @extend_schema(tags=["Dashboard"], summary="Current statistics",
                   responses={200: DashboardSummarySerializer, **FORBIDDEN})
    def get(self, request):
        return Response(DashboardSummarySerializer(services.summary()).data, headers={"Cache-Control": "no-store"})


class OccupancyHistoryView(APIView):
    permission_classes = [IsAuditorOrAdmin]

    @extend_schema(tags=["Dashboard"], summary="Occupied vs free storage, last 7 days",
                   description=services.__doc__, responses={200: OccupancyHistorySerializer, **FORBIDDEN})
    def get(self, request):
        data = {
            "definition": services.DEFINITION,
            "timeZone": settings.WAREHOUSE_TIME_ZONE,
            "capacity": STORAGE_CAPACITY,
            "points": services.occupancy_history(),
        }
        return Response(OccupancyHistorySerializer(data).data, headers={"Cache-Control": "no-store"})
