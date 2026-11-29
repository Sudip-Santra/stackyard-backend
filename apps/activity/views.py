from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsAuditorOrAdmin
from apps.core.serializers import ErrorSerializer

from .selectors import search_activity
from .serializers import MODULES, ActivityEntrySerializer, ActivityPageSerializer, ActivityQuerySerializer


class ActivityListView(APIView):
    """Audit trail of every sign-in, stock movement, shuttle transfer and user change."""

    permission_classes = [IsAuditorOrAdmin]

    @extend_schema(
        tags=["Activity"],
        summary="Search the activity log",
        parameters=[
            OpenApiParameter("q", str, description="Free-text search"),
            OpenApiParameter("modules", str, description=f"Comma-separated: {', '.join(MODULES)}"),
            OpenApiParameter("outcome", str, enum=["success", "failure"]),
            OpenApiParameter("from", str, description="ISO 8601 datetime, inclusive"),
            OpenApiParameter("to", str, description="ISO 8601 datetime, inclusive"),
            OpenApiParameter("offset", int, description="Default 0"),
            OpenApiParameter("limit", int, description="1–5000, default 50"),
        ],
        responses={
            200: ActivityPageSerializer,
            400: OpenApiResponse(ErrorSerializer, description="Invalid filter"),
            403: OpenApiResponse(ErrorSerializer, description="Technicians can't view the log"),
        },
    )
    def get(self, request):
        params = ActivityQuerySerializer(data=request.query_params.dict())
        params.is_valid(raise_exception=True)
        p = params.validated_data
        qs, counts = search_activity(
            q=p.get("q", ""),
            modules=p.get("modules"),
            outcome=p.get("outcome"),
            from_=p.get("from"),
            to=p.get("to"),
        )
        offset, limit = p["offset"], p["limit"]
        page = list(qs[offset : offset + limit])
        return Response(
            {
                "items": ActivityEntrySerializer(page, many=True).data,
                "total": qs.count(),
                "moduleCounts": counts,
                "offset": offset,
                "limit": limit,
            },
            headers={"Cache-Control": "no-store"},
        )
