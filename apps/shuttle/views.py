from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import NotFound

from .models import Shuttle
from .serializers import ShuttleSerializer


class ShuttleView(APIView):
    """All signed-in roles may view the shuttle (brief §3)."""

    @extend_schema(tags=["Shuttle"], summary="Shuttle status", responses={200: ShuttleSerializer})
    def get(self, request):
        shuttle = Shuttle.primary()
        if shuttle is None:
            raise NotFound("No shuttle is configured.")
        return Response(ShuttleSerializer(shuttle).data)
