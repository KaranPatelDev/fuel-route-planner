from rest_framework.response import Response
from rest_framework.views import APIView

from planner.models import FuelStation


class HealthView(APIView):
    """Liveness probe used by the hosting platform."""

    throttle_classes: list = []

    def get(self, request):
        return Response({"status": "ok", "stations_loaded": FuelStation.objects.count()})
