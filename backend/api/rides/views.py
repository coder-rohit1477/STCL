"""Ride endpoints for the Phase 1 booking flow.

Authorization is enforced here and in `rides.services`, never in the client:
a student cannot accept a ride, a driver cannot book one, and neither can read a
ride they are not party to.
"""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from core import domain
from core.permissions import IsDriver, IsStudent, IsVerifiedDriver
from rides import services
from rides.models import Ride
from rides.serializers import (
    DriverAvailabilitySerializer,
    DriverAvailabilityStateSerializer,
    FareQuoteRequestSerializer,
    FareQuoteSerializer,
    RideCreateSerializer,
    RideRequestSerializer,
    RideSerializer,
    quote_payload,
)


def _student_profile(request):
    profile = getattr(request.user, "student_profile", None)
    if profile is None:
        raise PermissionDenied("No student profile is attached to this account.")
    return profile


def _driver_profile(request):
    profile = getattr(request.user, "driver_profile", None)
    if profile is None:
        raise PermissionDenied("No driver profile is attached to this account.")
    return profile


# --------------------------------------------------------------- student


class FareQuoteView(APIView):
    """Preview the fixed fare for a trip before booking it."""

    permission_classes = [IsStudent]

    @extend_schema(
        request=FareQuoteRequestSerializer,
        responses={200: FareQuoteSerializer},
        summary="Quote the fare for a trip",
    )
    def post(self, request):
        serializer = FareQuoteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = quote_payload(
            serializer.validated_data["pickup_latitude"],
            serializer.validated_data["pickup_longitude"],
            serializer.validated_data["dropoff_latitude"],
            serializer.validated_data["dropoff_longitude"],
        )
        return Response(FareQuoteSerializer(payload).data)


class StudentRideListCreateView(APIView):
    """Create a ride, or list the calling student's ride history."""

    permission_classes = [IsStudent]

    @extend_schema(
        responses={200: RideSerializer(many=True)},
        summary="List my rides (newest first)",
    )
    def get(self, request):
        rides = (
            Ride.objects.filter(student=_student_profile(request))
            .select_related("driver", "driver__user", "vehicle")
            .order_by("-created_at")
        )
        return Response(RideSerializer(rides, many=True).data)

    @extend_schema(
        request=RideCreateSerializer,
        responses={201: RideSerializer},
        summary="Book a ride (NOW or SCHEDULED)",
    )
    def post(self, request):
        serializer = RideCreateSerializer(
            data=request.data, context={"student": _student_profile(request)}
        )
        serializer.is_valid(raise_exception=True)
        ride = serializer.save()
        return Response(
            RideSerializer(ride).data,
            status=status.HTTP_201_CREATED,
        )


class StudentActiveRideView(APIView):
    """The student's current in-flight ride, if any."""

    permission_classes = [IsStudent]

    @extend_schema(
        responses={200: RideSerializer},
        summary="My active ride",
    )
    def get(self, request):
        ride = (
            Ride.objects.filter(student=_student_profile(request))
            .exclude(state__in=domain.TERMINAL_RIDE_STATES)
            .select_related("driver", "driver__user", "vehicle")
            .order_by("-created_at")
            .first()
        )
        if ride is None:
            return Response({"detail": "No active ride."}, status=status.HTTP_404_NOT_FOUND)
        return Response(RideSerializer(ride).data)


# ---------------------------------------------------------------- driver


class DriverAvailabilityView(APIView):
    """Read or set the calling driver's ONLINE / OFFLINE availability."""

    permission_classes = [IsDriver]

    @staticmethod
    def _state(profile) -> dict:
        return {
            "availability": "ONLINE" if profile.is_online else "OFFLINE",
            "is_online": profile.is_online,
            "is_verified": profile.is_verified,
            "verification_state": profile.verification_state,
            "can_accept_rides": profile.can_accept_rides,
        }

    @extend_schema(
        responses={200: DriverAvailabilityStateSerializer},
        summary="My availability",
    )
    def get(self, request):
        profile = _driver_profile(request)
        return Response(DriverAvailabilityStateSerializer(self._state(profile)).data)

    @extend_schema(
        request=DriverAvailabilitySerializer,
        responses={200: DriverAvailabilityStateSerializer},
        summary="Go online or offline",
    )
    def post(self, request):
        serializer = DriverAvailabilitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = _driver_profile(request)
        going_online = serializer.validated_data["availability"] == "ONLINE"

        # An unverified driver must not be able to enter the dispatch pool.
        if going_online and not profile.is_verified:
            raise PermissionDenied(
                "Your documents are still pending admin verification, so you cannot go online yet."
            )

        profile.is_online = going_online
        profile.save(update_fields=["is_online", "updated_at"])
        return Response(DriverAvailabilityStateSerializer(self._state(profile)).data)


class DriverAvailableRidesView(ListAPIView):
    """Open ride requests a verified, online driver may accept."""

    permission_classes = [IsVerifiedDriver]
    serializer_class = RideRequestSerializer
    pagination_class = None

    @extend_schema(summary="List open ride requests")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        profile = _driver_profile(self.request)
        if not profile.is_online:
            # Not an error — an offline driver simply has no queue.
            return Ride.objects.none()
        return services.available_rides_for(profile)


class DriverActiveRidesView(ListAPIView):
    """Rides assigned to the calling driver that are still in flight."""

    permission_classes = [IsDriver]
    serializer_class = RideRequestSerializer
    pagination_class = None

    @extend_schema(summary="List my active rides")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        return services.active_rides_for(_driver_profile(self.request))


class DriverAcceptRideView(APIView):
    """Accept an open ride request: REQUESTED -> ACCEPTED."""

    permission_classes = [IsVerifiedDriver]

    @extend_schema(
        request=None,
        responses={200: RideRequestSerializer},
        summary="Accept a ride request",
    )
    def post(self, request, public_id):
        driver = _driver_profile(request)
        ride = get_object_or_404(Ride, public_id=public_id)
        accepted = services.accept_ride(ride_id=ride.pk, driver=driver)
        return Response(RideRequestSerializer(accepted).data)


# ------------------------------------------------------- shared detail view


class RideDetailView(APIView):
    """Retrieve one ride, scoped to the caller's relationship with it.

    * the owning **student** sees the full ride, including driver and vehicle
    * the assigned **driver** sees their copy
    * any **verified, online driver** may inspect a still-open request before
      deciding to accept it

    Anyone else gets 404 rather than 403 — a caller who is not party to a ride
    should not be able to confirm that it exists.
    """

    permission_classes = [IsStudent | IsDriver]

    def get(self, request, public_id):
        ride = get_object_or_404(
            Ride.objects.select_related(
                "student", "student__user", "driver", "driver__user", "vehicle"
            ),
            public_id=public_id,
        )
        user = request.user

        if user.is_student:
            student = getattr(user, "student_profile", None)
            if student is None or ride.student_id != student.pk:
                raise NotFound("No such ride.")
            return Response(RideSerializer(ride).data)

        driver = getattr(user, "driver_profile", None)
        if driver is None:
            raise NotFound("No such ride.")

        is_assigned = ride.driver_id == driver.pk
        is_open_request = ride.driver_id is None and ride.state == domain.RIDE_REQUESTED

        if is_assigned:
            return Response(RideRequestSerializer(ride).data)
        if is_open_request and driver.can_accept_rides:
            return Response(RideRequestSerializer(ride).data)
        raise NotFound("No such ride.")
