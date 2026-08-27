"""SOS and emergency-contact serializers."""

from __future__ import annotations

from rest_framework import serializers

from core import domain
from safety.models import EmergencyContact, SOSAlert, SOSEvent

COORDINATE_KWARGS = {"max_digits": 9, "decimal_places": 6}


class EmergencyContactSerializer(serializers.ModelSerializer):
    """Someone to alert when this user triggers SOS."""

    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = EmergencyContact
        fields = ("id", "name", "phone", "relationship", "priority", "created_at")
        read_only_fields = ("id", "created_at")


class SOSAlertSerializer(serializers.ModelSerializer):
    """One recipient's delivery record for an alert.

    `delivered` is honest: no channel is integrated in this phase, so every row
    is written undelivered with a reason saying why.
    """

    recipient_name = serializers.SerializerMethodField()
    recipient_kind = serializers.SerializerMethodField()

    class Meta:
        model = SOSAlert
        fields = (
            "recipient_name",
            "recipient_kind",
            "channel",
            "delivered",
            "delivered_at",
            "failure_reason",
        )
        read_only_fields = fields

    def get_recipient_name(self, alert: SOSAlert) -> str:
        if alert.contact_id:
            return alert.contact.name
        if alert.recipient_user_id:
            return alert.recipient_user.full_name
        return "Unknown"

    def get_recipient_kind(self, alert: SOSAlert) -> str:
        if alert.contact_id:
            return "EMERGENCY_CONTACT"
        if alert.recipient_user_id:
            return alert.recipient_user.role
        return "UNKNOWN"


class SOSEventSerializer(serializers.ModelSerializer):
    """An SOS event.

    `triggered_at` is `created_at` under the name the domain uses; there is only
    one stored timestamp so the two can never disagree.
    """

    id = serializers.UUIDField(source="public_id", read_only=True)
    triggered_at = serializers.DateTimeField(read_only=True)
    state_label = serializers.SerializerMethodField()
    is_open = serializers.BooleanField(read_only=True)
    allowed_transitions = serializers.ListField(child=serializers.CharField(), read_only=True)
    raised_by_name = serializers.CharField(source="raised_by.full_name", read_only=True)
    raised_by_phone = serializers.CharField(source="raised_by.phone", read_only=True)
    student_name = serializers.SerializerMethodField()
    university_id = serializers.SerializerMethodField()
    ride_id = serializers.SerializerMethodField()
    ride_state = serializers.SerializerMethodField()
    dropoff_address = serializers.SerializerMethodField()
    acknowledged_by_name = serializers.SerializerMethodField()
    alert_count = serializers.SerializerMethodField()

    class Meta:
        model = SOSEvent
        fields = (
            "id",
            "state",
            "state_label",
            "is_open",
            "allowed_transitions",
            "triggered_at",
            "latitude",
            "longitude",
            "note",
            "raised_by_name",
            "raised_by_phone",
            "student_name",
            "university_id",
            "ride_id",
            "ride_state",
            "dropoff_address",
            "acknowledged_by_name",
            "acknowledged_at",
            "resolved_at",
            "alert_count",
        )
        read_only_fields = fields

    def get_state_label(self, event: SOSEvent) -> str:
        return dict(domain.SOS_STATE_CHOICES).get(event.state, event.state)

    def get_student_name(self, event: SOSEvent) -> str | None:
        return event.student.user.full_name if event.student_id else None

    def get_university_id(self, event: SOSEvent) -> str | None:
        return event.student.university_id if event.student_id else None

    def get_ride_id(self, event: SOSEvent) -> str | None:
        return str(event.ride.public_id) if event.ride_id else None

    def get_ride_state(self, event: SOSEvent) -> str | None:
        return event.ride.state if event.ride_id else None

    def get_dropoff_address(self, event: SOSEvent) -> str | None:
        return event.ride.dropoff_address if event.ride_id else None

    def get_acknowledged_by_name(self, event: SOSEvent) -> str | None:
        return event.acknowledged_by.full_name if event.acknowledged_by_id else None

    def get_alert_count(self, event: SOSEvent) -> int:
        return event.alerts.count()


class SOSEventDetailSerializer(SOSEventSerializer):
    """An event plus the per-recipient alert audit trail."""

    alerts = SOSAlertSerializer(many=True, read_only=True)

    class Meta(SOSEventSerializer.Meta):
        fields = (*SOSEventSerializer.Meta.fields, "alerts")
        read_only_fields = fields


class RaiseSOSSerializer(serializers.Serializer):
    """Triggering the SOS button.

    `ride` is optional: an alert can be raised outside a ride. When omitted, the
    backend attaches the student's active ride if they have one, so the alert
    carries trip context without the client having to work it out.
    """

    latitude = serializers.DecimalField(**COORDINATE_KWARGS)
    longitude = serializers.DecimalField(**COORDINATE_KWARGS)
    ride_id = serializers.UUIDField(required=False, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=1000, default="")
    attach_active_ride = serializers.BooleanField(
        default=True,
        help_text="Attach the caller's active ride when no ride_id is given.",
    )


class ResolveSOSSerializer(serializers.Serializer):
    """Optional note recorded when closing an alert."""

    note = serializers.CharField(required=False, allow_blank=True, max_length=1000, default="")
