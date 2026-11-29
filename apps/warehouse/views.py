from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import CanOperateStock
from apps.core.serializers import ErrorSerializer
from apps.shuttle.models import Shuttle

from . import services
from .layout import STORAGE_CAPACITY, sort_key
from .models import Movement
from .serializers import (
    LoadRequestSerializer,
    MovementSerializer,
    PalletSerializer,
    WarehouseSnapshotSerializer,
)

STOCK_ERRORS = {
    400: OpenApiResponse(ErrorSerializer, description="Invalid input"),
    403: OpenApiResponse(ErrorSerializer, description="Role may not operate stock"),
    409: OpenApiResponse(ErrorSerializer, description="Location taken / already empty / duplicate pallet / shuttle fault"),
}


class WarehouseView(APIView):
    """Whole-floor snapshot; the UI polls this every 5 seconds. All roles."""

    @extend_schema(tags=["Warehouse"], summary="Floor snapshot (pallets in stock + shuttle)",
                   responses={200: WarehouseSnapshotSerializer})
    def get(self, request):
        pallets = sorted(services.in_stock_pallets(), key=lambda p: sort_key(p.location_id))
        occupied = len(pallets)
        data = {
            "pallets": pallets,
            "shuttle": Shuttle.primary(),
            "capacity": STORAGE_CAPACITY,
            "occupied": occupied,
            "free": STORAGE_CAPACITY - occupied,
            "syncedAt": timezone.now(),
        }
        return Response(WarehouseSnapshotSerializer(data).data, headers={"Cache-Control": "no-store"})


class LoadView(APIView):
    permission_classes = [CanOperateStock]

    @extend_schema(tags=["Warehouse"], summary="Load a pallet (A1 → storage location)",
                   request=LoadRequestSerializer, responses={201: PalletSerializer, **STOCK_ERRORS})
    def post(self, request):
        body = LoadRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        pallet = services.load_pallet(
            actor=request.user,
            pallet_number=d["palletNumber"],
            barcode=d["barcode"],
            product=d["product"],
            quantity=d["quantity"],
            location=d["location"],
        )
        return Response(PalletSerializer(pallet).data, status=status.HTTP_201_CREATED)


class UnloadView(APIView):
    permission_classes = [CanOperateStock]

    @extend_schema(tags=["Warehouse"], summary="Unload the pallet at a location (→ A1, leaves stock)",
                   request=None, responses={200: PalletSerializer, **STOCK_ERRORS})
    def post(self, request, code: str):
        pallet = services.unload_pallet(actor=request.user, location=code)
        return Response(PalletSerializer(pallet).data)


class MovementListView(APIView):
    @extend_schema(
        tags=["Warehouse"],
        summary="Recent shuttle movements",
        parameters=[OpenApiParameter("limit", int, description="1–100, default 20")],
        responses={200: MovementSerializer(many=True)},
    )
    def get(self, request):
        try:
            limit = max(1, min(100, int(request.query_params.get("limit", 20))))
        except ValueError:
            limit = 20
        moves = Movement.objects.select_related("pallet", "performed_by")[:limit]
        return Response(MovementSerializer(moves, many=True).data)
