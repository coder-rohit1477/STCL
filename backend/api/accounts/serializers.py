"""Auth and identity serializers."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import serializers

from accounts.models import DriverProfile, Guardian, StudentProfile
from core import domain

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    """The `me` payload — what each client uses to pick its role experience."""

    class Meta:
        model = User
        fields = (
            "public_id",
            "phone",
            "email",
            "full_name",
            "role",
            "is_phone_verified",
            "created_at",
        )
        read_only_fields = fields


class RegistrationSerializer(serializers.ModelSerializer):
    """Self-registration for students, drivers and guardians.

    ADMIN accounts are deliberately not creatable here — they are provisioned
    with `manage.py createsuperuser` or from the Django admin.
    """

    password = serializers.CharField(write_only=True, min_length=8)
    role = serializers.ChoiceField(
        choices=[
            (value, label) for value, label in domain.ROLE_CHOICES if value != domain.ROLE_ADMIN
        ]
    )
    university_id = serializers.CharField(required=False, allow_blank=True)
    licence_number = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model = User
        fields = (
            "phone",
            "email",
            "full_name",
            "role",
            "password",
            "university_id",
            "licence_number",
        )

    def validate(self, attrs):
        role = attrs["role"]
        if role == domain.ROLE_STUDENT and not attrs.get("university_id"):
            raise serializers.ValidationError(
                {"university_id": "Required when registering as a student."}
            )
        if role == domain.ROLE_DRIVER and not attrs.get("licence_number"):
            raise serializers.ValidationError(
                {"licence_number": "Required when registering as a driver."}
            )
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        university_id = validated_data.pop("university_id", "")
        licence_number = validated_data.pop("licence_number", "")
        password = validated_data.pop("password")

        user = User.objects.create_user(password=password, **validated_data)

        if user.role == domain.ROLE_STUDENT:
            StudentProfile.objects.create(user=user, university_id=university_id)
        elif user.role == domain.ROLE_DRIVER:
            DriverProfile.objects.create(user=user, licence_number=licence_number)
        # A GUARDIAN account is linked to a student in a separate authorisation
        # step (a student invites their guardian), so no profile row is created here.
        return user


class GuardianSerializer(serializers.ModelSerializer):
    student_university_id = serializers.CharField(source="student.university_id", read_only=True)

    class Meta:
        model = Guardian
        fields = (
            "public_id",
            "student_university_id",
            "relationship",
            "can_view_live_location",
            "receives_ride_notifications",
            "receives_sos_alerts",
        )
        read_only_fields = fields


# ------------------------------------------------------- Phase 3: guardians


class GuardianLinkSerializer(serializers.ModelSerializer):
    """A guardian link, as the student sees it."""

    id = serializers.UUIDField(source="public_id", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    phone = serializers.CharField(source="user.phone", read_only=True)
    is_authorised = serializers.BooleanField(read_only=True)

    class Meta:
        model = Guardian
        fields = (
            "id",
            "full_name",
            "phone",
            "relationship",
            "can_view_live_location",
            "receives_ride_notifications",
            "receives_sos_alerts",
            "is_authorised",
            "authorised_at",
            "created_at",
        )
        read_only_fields = fields


class GuardianAuthoriseSerializer(serializers.Serializer):
    """Student authorising a guardian by phone number."""

    phone = serializers.CharField(max_length=20)
    relationship = serializers.CharField(
        max_length=40, required=False, allow_blank=True, default=""
    )
    can_view_live_location = serializers.BooleanField(default=True)
    receives_ride_notifications = serializers.BooleanField(default=True)
    receives_sos_alerts = serializers.BooleanField(default=True)


class GuardianPermissionsSerializer(serializers.Serializer):
    """Partial update of what a guardian may see."""

    relationship = serializers.CharField(max_length=40, required=False, allow_blank=True)
    can_view_live_location = serializers.BooleanField(required=False)
    receives_ride_notifications = serializers.BooleanField(required=False)
    receives_sos_alerts = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one field to change.")
        return attrs


class GuardianStudentSerializer(serializers.ModelSerializer):
    """A student, as one of their guardians sees them."""

    id = serializers.UUIDField(source="public_id", read_only=True)
    student_id = serializers.UUIDField(source="student.public_id", read_only=True)
    full_name = serializers.CharField(source="student.user.full_name", read_only=True)
    university_id = serializers.CharField(source="student.university_id", read_only=True)

    class Meta:
        model = Guardian
        fields = (
            "id",
            "student_id",
            "full_name",
            "university_id",
            "relationship",
            "can_view_live_location",
            "receives_ride_notifications",
            "receives_sos_alerts",
            "authorised_at",
        )
        read_only_fields = fields
