"""Notification inbox and device registration.

Every authenticated role has an inbox — students, drivers, guardians and admins
all receive notifications, so these endpoints are role-agnostic and scoped to
`request.user`.
"""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from engagement import complaints, services
from engagement.models import Notification
from engagement.serializers import (
    ComplaintSerializer,
    DeviceTokenSerializer,
    MarkAllReadSerializer,
    NotificationSerializer,
    RaiseComplaintSerializer,
    RegisterDeviceSerializer,
    UnreadCountSerializer,
)

#: Inbox page size. Deliberately capped rather than paginated: a prototype inbox
#: does not need cursors, and an unbounded list is a footgun.
INBOX_LIMIT = 100


class NotificationListView(APIView):
    """My notifications, newest first.

    `?unread=true` narrows to unread only.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses={200: NotificationSerializer(many=True)},
        summary="My notifications",
    )
    def get(self, request):
        rows = Notification.objects.filter(recipient=request.user).select_related("ride")
        if request.query_params.get("unread") == "true":
            rows = rows.filter(is_read=False)
        rows = rows.order_by("-created_at")[:INBOX_LIMIT]
        return Response(NotificationSerializer(rows, many=True).data)


class UnreadCountView(APIView):
    """How many unread notifications I have — drives the badge."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: UnreadCountSerializer}, summary="Unread count")
    def get(self, request):
        payload = {"unread": services.unread_count(request.user)}
        return Response(UnreadCountSerializer(payload).data)


class MarkReadView(APIView):
    """Mark one of my notifications read. Idempotent."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=None,
        responses={200: NotificationSerializer},
        summary="Mark a notification read",
    )
    def post(self, request, public_id):
        notification = get_object_or_404(Notification, public_id=public_id, recipient=request.user)
        updated = services.mark_read(notification)
        return Response(NotificationSerializer(updated).data)


class MarkAllReadView(APIView):
    """Mark every unread notification read."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={200: MarkAllReadSerializer}, summary="Mark all read")
    def post(self, request):
        marked = services.mark_all_read(request.user)
        return Response(MarkAllReadSerializer({"marked": marked}).data)


class DeviceTokenView(APIView):
    """Register or retire this device's push token.

    Registering does **not** enable push: Firebase Cloud Messaging is a later
    phase. The row is stored so that phase has somewhere to read from, and
    `pushed_at` on notifications stays null until then.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=RegisterDeviceSerializer,
        responses={201: DeviceTokenSerializer},
        summary="Register a device for future push",
    )
    def post(self, request):
        serializer = RegisterDeviceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        device = services.register_device(
            request.user,
            token=serializer.validated_data["token"],
            platform=serializer.validated_data["platform"],
        )
        return Response(DeviceTokenSerializer(device).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        request=RegisterDeviceSerializer,
        responses={204: None},
        summary="Retire a device token",
    )
    def delete(self, request):
        serializer = RegisterDeviceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.retire_device(request.user, token=serializer.validated_data["token"])
        return Response(status=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------ Phase 5: complaints


class ComplaintListCreateView(APIView):
    """My complaints: list them, or file a new one.

    Open to every authenticated role. An admin calling this sees every
    complaint — the same queryset the admin panel reads — because
    `complaints.for_user` widens the scope for them and nobody else.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses={200: ComplaintSerializer(many=True)},
        summary="List complaints I can see",
    )
    def get(self, request):
        rows = complaints.for_user(request.user)[: complaints.LIST_LIMIT]
        return Response(ComplaintSerializer(rows, many=True).data)

    @extend_schema(
        request=RaiseComplaintSerializer,
        responses={201: ComplaintSerializer},
        summary="File a complaint",
    )
    def post(self, request):
        serializer = RaiseComplaintSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        complaint = complaints.raise_complaint(
            raised_by=request.user,
            subject=data["subject"],
            description=data["description"],
            ride_public_id=data.get("ride_id"),
        )
        return Response(ComplaintSerializer(complaint).data, status=status.HTTP_201_CREATED)


class ComplaintDetailView(APIView):
    """One complaint, including the admin's response once there is one."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: ComplaintSerializer}, summary="Complaint detail")
    def get(self, request, public_id):
        complaint = complaints.visible_one(request.user, public_id)
        return Response(ComplaintSerializer(complaint).data)
