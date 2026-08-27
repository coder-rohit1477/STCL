"""Notification inbox and device-token serializers."""

from __future__ import annotations

from rest_framework import serializers

from core import domain
from engagement.models import Complaint, DeviceToken, Notification


class NotificationSerializer(serializers.ModelSerializer):
    """One notification in a user's inbox.

    `pushed_at` is exposed deliberately: it is always null in this phase, which
    is the honest signal that nothing was pushed.
    """

    id = serializers.UUIDField(source="public_id", read_only=True)
    kind_label = serializers.SerializerMethodField()
    ride_id = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = (
            "id",
            "kind",
            "kind_label",
            "title",
            "body",
            "ride_id",
            "is_read",
            "read_at",
            "pushed_at",
            "created_at",
        )
        read_only_fields = fields

    def get_kind_label(self, notification: Notification) -> str:
        return dict(domain.NOTIFICATION_KIND_CHOICES).get(notification.kind, notification.kind)

    def get_ride_id(self, notification: Notification) -> str | None:
        return str(notification.ride.public_id) if notification.ride_id else None


class UnreadCountSerializer(serializers.Serializer):
    unread = serializers.IntegerField()


class MarkAllReadSerializer(serializers.Serializer):
    marked = serializers.IntegerField()


class DeviceTokenSerializer(serializers.ModelSerializer):
    """A registered device.

    Registering a token does **not** enable push — Firebase Cloud Messaging is a
    later phase. The rows exist so that phase has somewhere to read from.
    """

    class Meta:
        model = DeviceToken
        fields = ("token", "platform", "is_active", "created_at")
        read_only_fields = ("is_active", "created_at")


class RegisterDeviceSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=255)
    platform = serializers.ChoiceField(choices=["android", "ios", "web"], default="android")


# ------------------------------------------------ Phase 5: complaints


class ComplaintSerializer(serializers.ModelSerializer):
    """A complaint, as its author and the admin panel both read it.

    One shape for both audiences: there is nothing on a complaint an admin may
    see that its author may not, and `handled_by_name` is the opposite of a
    secret — the student should know who answered them.
    """

    id = serializers.UUIDField(source="public_id", read_only=True)
    reference = serializers.SerializerMethodField()
    state_label = serializers.SerializerMethodField()
    is_open = serializers.BooleanField(read_only=True)
    allowed_transitions = serializers.ListField(child=serializers.CharField(), read_only=True)
    raised_by_name = serializers.CharField(source="raised_by.full_name", read_only=True)
    raised_by_phone = serializers.CharField(source="raised_by.phone", read_only=True)
    raised_by_role = serializers.CharField(source="raised_by.role", read_only=True)
    ride_id = serializers.SerializerMethodField()
    ride_summary = serializers.SerializerMethodField()
    ride_state = serializers.SerializerMethodField()
    handled_by_name = serializers.SerializerMethodField()
    admin_response = serializers.CharField(source="resolution_note", read_only=True)

    class Meta:
        model = Complaint
        fields = (
            "id",
            "reference",
            "subject",
            "description",
            "state",
            "state_label",
            "is_open",
            "allowed_transitions",
            "raised_by_name",
            "raised_by_phone",
            "raised_by_role",
            "ride_id",
            "ride_summary",
            "ride_state",
            "admin_response",
            "handled_by_name",
            "resolved_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_reference(self, complaint: Complaint) -> str:
        """A short quotable reference, the same convention payments use."""
        return str(complaint.public_id).split("-")[0].upper()

    def get_state_label(self, complaint: Complaint) -> str:
        return dict(domain.COMPLAINT_STATE_CHOICES).get(complaint.state, complaint.state)

    def get_ride_id(self, complaint: Complaint) -> str | None:
        return str(complaint.ride.public_id) if complaint.ride_id else None

    def get_ride_summary(self, complaint: Complaint) -> str | None:
        if not complaint.ride_id:
            return None
        return f"{complaint.ride.pickup_address} → {complaint.ride.dropoff_address}"

    def get_ride_state(self, complaint: Complaint) -> str | None:
        return complaint.ride.state if complaint.ride_id else None

    def get_handled_by_name(self, complaint: Complaint) -> str | None:
        return complaint.handled_by.full_name if complaint.handled_by_id else None


class RaiseComplaintSerializer(serializers.Serializer):
    """Filing a complaint. `state` is not a field — every complaint starts OPEN."""

    subject = serializers.CharField(max_length=150)
    description = serializers.CharField(max_length=4000)
    ride_id = serializers.UUIDField(required=False, allow_null=True)


class ComplaintStateSerializer(serializers.Serializer):
    """An admin moving a complaint on.

    Only the states an admin can actually move a complaint *to* are offered;
    OPEN is absent because nothing reopens a complaint in this phase.
    """

    state = serializers.ChoiceField(
        choices=[
            (value, label)
            for value, label in domain.COMPLAINT_STATE_CHOICES
            if value != domain.COMPLAINT_OPEN
        ]
    )
    response = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=4000,
        default="",
        help_text="Shown to the person who complained. Required when closing one.",
    )
