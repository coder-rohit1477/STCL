"""SOS endpoints.

Roles, at a glance:

* **student** raises an alert, resolves their own, manages emergency contacts
* **guardian** reads alerts for students who authorised them for SOS
* **admin** works the open queue: acknowledge and resolve

Nothing here can move a ride. See the module docstring in `safety/services.py`.
"""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsAdminRole, IsGuardian, IsStudent
from rides.models import Ride
from safety import services
from safety.models import EmergencyContact, SOSEvent
from safety.serializers import (
    EmergencyContactSerializer,
    RaiseSOSSerializer,
    ResolveSOSSerializer,
    SOSEventDetailSerializer,
    SOSEventSerializer,
)


def _student_profile(request):
    profile = getattr(request.user, "student_profile", None)
    if profile is None:
        raise PermissionDenied("No student profile is attached to this account.")
    return profile


# ------------------------------------------------------- emergency contacts


class EmergencyContactListCreateView(APIView):
    """The caller's emergency contacts, in priority order."""

    permission_classes = [IsStudent]

    @extend_schema(
        responses={200: EmergencyContactSerializer(many=True)},
        summary="List my emergency contacts",
    )
    def get(self, request):
        contacts = EmergencyContact.objects.filter(user=request.user).order_by("priority", "pk")
        return Response(EmergencyContactSerializer(contacts, many=True).data)

    @extend_schema(
        request=EmergencyContactSerializer,
        responses={201: EmergencyContactSerializer},
        summary="Add an emergency contact",
    )
    def post(self, request):
        serializer = EmergencyContactSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        contact = serializer.save(user=request.user)
        return Response(EmergencyContactSerializer(contact).data, status=status.HTTP_201_CREATED)


class EmergencyContactDetailView(APIView):
    """Remove one of the caller's emergency contacts."""

    permission_classes = [IsStudent]

    @extend_schema(responses={204: None}, summary="Delete an emergency contact")
    def delete(self, request, public_id):
        contact = get_object_or_404(EmergencyContact, public_id=public_id, user=request.user)
        contact.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# -------------------------------------------------------------------- SOS


class RaiseSOSView(APIView):
    """The SOS button.

    Records the alert and fans out to emergency contacts, guardians and admins.
    Does not touch the ride: a student pressing SOS mid-trip is still on that
    trip.
    """

    permission_classes = [IsStudent]

    @extend_schema(
        request=RaiseSOSSerializer,
        responses={201: SOSEventDetailSerializer},
        summary="Raise an emergency alert",
    )
    def post(self, request):
        serializer = RaiseSOSSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        student = _student_profile(request)

        ride: Ride | None = None
        if data.get("ride_id"):
            ride = get_object_or_404(Ride, public_id=data["ride_id"])
        elif data["attach_active_ride"]:
            # Attach trip context automatically so the client need not know.
            ride = services.active_ride_for(student)

        event = services.raise_sos(
            raised_by=request.user,
            latitude=data["latitude"],
            longitude=data["longitude"],
            ride=ride,
            note=data["note"],
        )
        return Response(SOSEventDetailSerializer(event).data, status=status.HTTP_201_CREATED)


class SOSListView(ListAPIView):
    """Alerts the caller is entitled to see, newest first."""

    permission_classes = [IsStudent | IsGuardian | IsAdminRole]
    serializer_class = SOSEventSerializer
    pagination_class = None

    @extend_schema(summary="List alerts I can see")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        return services.events_for(self.request.user)


class SOSDetailView(APIView):
    """One alert, with its per-recipient delivery trail."""

    permission_classes = [IsStudent | IsGuardian | IsAdminRole]

    @extend_schema(responses={200: SOSEventDetailSerializer}, summary="Alert detail")
    def get(self, request, public_id):
        event = services.events_for(request.user).filter(public_id=public_id).first()
        if event is None:
            raise NotFound("No such alert.")
        return Response(SOSEventDetailSerializer(event).data)


class SOSAcknowledgeView(APIView):
    """Admin takes ownership: TRIGGERED -> ACKNOWLEDGED."""

    permission_classes = [IsAdminRole]

    @extend_schema(
        request=None,
        responses={200: SOSEventDetailSerializer},
        summary="Acknowledge an alert",
    )
    def post(self, request, public_id):
        event = get_object_or_404(SOSEvent, public_id=public_id)
        updated = services.acknowledge(event_id=event.pk, actor=request.user)
        return Response(SOSEventDetailSerializer(updated).data)


class SOSResolveView(APIView):
    """Close an alert. An admin may resolve any; a raiser may stand down their own."""

    permission_classes = [IsStudent | IsAdminRole]

    @extend_schema(
        request=ResolveSOSSerializer,
        responses={200: SOSEventDetailSerializer},
        summary="Resolve an alert",
    )
    def post(self, request, public_id):
        serializer = ResolveSOSSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        event = get_object_or_404(SOSEvent, public_id=public_id)
        updated = services.resolve(
            event_id=event.pk,
            actor=request.user,
            note=serializer.validated_data["note"],
        )
        return Response(SOSEventDetailSerializer(updated).data)


# ------------------------------------------------------------- admin queue


class AdminOpenSOSView(ListAPIView):
    """The admin monitoring queue: every alert still needing attention.

    This is what "an admin can see active SOS" means — a live, ordered list of
    TRIGGERED and ACKNOWLEDGED alerts with student, ride and location context.
    """

    permission_classes = [IsAdminRole]
    serializer_class = SOSEventSerializer
    pagination_class = None

    @extend_schema(summary="Open emergency alerts (admin)")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        return services.open_events()


# Drivers are deliberately absent from every permission list above: the SRS gives
# the SOS button to students, and a driver has no business reading another
# party's emergency history.
