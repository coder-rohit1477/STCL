"""Notification inbox and device-token serializers."""

from __future__ import annotations

from rest_framework import serializers

from core import domain
from engagement.models import DeviceToken, Notification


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
