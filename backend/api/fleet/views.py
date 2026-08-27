"""Vehicle registration, from the driver's side.

Only the driver registers a vehicle, and only an admin verifies it — the RC is
reviewed alongside the licence and the ID in `accounts.verification.approve`, so
there is no separate "verify vehicle" endpoint a driver could reach.
"""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import verification
from core.permissions import IsDriver
from fleet.models import Vehicle
from fleet.serializers import VehicleRegisterSerializer, VehicleSerializer


def _driver_profile(request):
    profile = getattr(request.user, "driver_profile", None)
    if profile is None:
        raise PermissionDenied("No driver profile is attached to this account.")
    return profile


class DriverVehicleView(APIView):
    """The calling driver's vehicles: list them, or register/update the active one."""

    permission_classes = [IsDriver]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(
        responses={200: VehicleSerializer(many=True)},
        summary="My vehicles (active first)",
    )
    def get(self, request):
        rows = Vehicle.objects.filter(driver=_driver_profile(request)).order_by(
            "-is_active", "-created_at"
        )
        return Response(VehicleSerializer(rows, many=True).data)

    @extend_schema(
        request=VehicleRegisterSerializer,
        responses={201: VehicleSerializer},
        summary="Register or update my vehicle",
    )
    def post(self, request):
        serializer = VehicleRegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        vehicle = verification.register_vehicle(
            driver=_driver_profile(request), **serializer.validated_data
        )
        return Response(VehicleSerializer(vehicle).data, status=status.HTTP_201_CREATED)
