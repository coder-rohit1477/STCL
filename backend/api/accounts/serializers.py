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


# ------------------------------------------- Phase 5: driver documents


class DriverProfileSerializer(serializers.ModelSerializer):
    """A driver's own view of their verification status.

    This is the screen that answers "why can I not go online?" — so it carries
    the rejection reason, which documents are on file, and the two booleans the
    ride endpoints actually gate on.
    """

    id = serializers.UUIDField(source="public_id", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    phone = serializers.CharField(source="user.phone", read_only=True)
    verification_state_label = serializers.SerializerMethodField()
    is_verified = serializers.BooleanField(read_only=True)
    can_accept_rides = serializers.BooleanField(read_only=True)
    has_submitted_documents = serializers.BooleanField(read_only=True)
    allowed_verification_transitions = serializers.ListField(
        child=serializers.CharField(), read_only=True
    )
    documents = serializers.SerializerMethodField()
    vehicle = serializers.SerializerMethodField()
    verified_by_name = serializers.SerializerMethodField()

    class Meta:
        model = DriverProfile
        fields = (
            "id",
            "full_name",
            "phone",
            "licence_number",
            "identity_number",
            "verification_state",
            "verification_state_label",
            "is_verified",
            "is_online",
            "can_accept_rides",
            "has_submitted_documents",
            "allowed_verification_transitions",
            "documents",
            "vehicle",
            "rejection_reason",
            "documents_submitted_at",
            "verified_at",
            "verified_by_name",
            "average_rating",
            "created_at",
        )
        read_only_fields = fields

    def get_verification_state_label(self, driver: DriverProfile) -> str:
        return dict(domain.VERIFICATION_STATE_CHOICES).get(
            driver.verification_state, driver.verification_state
        )

    def get_verified_by_name(self, driver: DriverProfile) -> str | None:
        return driver.verified_by.full_name if driver.verified_by_id else None

    def get_documents(self, driver: DriverProfile) -> list[dict]:
        """The three documents an admin reviews, each with whether a file is on file.

        `file_url` is null when nothing was uploaded. That is deliberate and
        honest: the reference number was declared but no scan is attached, and
        the admin panel says so rather than showing an empty frame.
        """
        vehicle = driver.vehicles.filter(is_active=True).first()
        return [
            _document(
                "LICENCE",
                "Driving licence",
                reference=driver.licence_number,
                file_field=driver.licence_document,
                context=self.context,
            ),
            _document(
                "IDENTITY",
                "Government ID",
                reference=driver.identity_number,
                file_field=driver.identity_document,
                context=self.context,
            ),
            _document(
                "VEHICLE_RC",
                "Vehicle registration (RC)",
                reference=vehicle.registration_number if vehicle else "",
                file_field=vehicle.registration_document if vehicle else None,
                context=self.context,
            ),
        ]

    def get_vehicle(self, driver: DriverProfile) -> dict | None:
        vehicle = driver.vehicles.filter(is_active=True).first()
        if vehicle is None:
            return None
        return {
            "registration_number": vehicle.registration_number,
            "make": vehicle.make,
            "model": vehicle.model,
            "colour": vehicle.colour,
            "seat_capacity": vehicle.seat_capacity,
            "verification_state": vehicle.verification_state,
        }


def _document(kind: str, label: str, *, reference: str, file_field, context) -> dict:
    """One reviewable document, as the admin panel reads it."""
    url = None
    if file_field:
        request = context.get("request")
        url = request.build_absolute_uri(file_field.url) if request else file_field.url
    return {
        "kind": kind,
        "label": label,
        "reference": reference or "",
        "has_reference": bool(reference),
        "has_file": bool(file_field),
        "file_url": url,
    }


class DriverDocumentSubmitSerializer(serializers.Serializer):
    """A driver handing their documents to the admin queue.

    Files are optional so the flow works from a device without a file picker:
    a declared reference number is enough to submit, and the admin panel shows
    exactly which slots have a scan attached and which do not. Neither the
    verification state nor `is_online` is a field here — a driver cannot verify
    themselves.
    """

    licence_number = serializers.CharField(max_length=40, required=False)
    identity_number = serializers.CharField(max_length=40, required=False, allow_blank=True)
    licence_document = serializers.FileField(required=False)
    identity_document = serializers.FileField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(
                "Provide at least one document detail to submit for review."
            )
        return attrs


class StudentProfileSerializer(serializers.Serializer):
    """A student's own identity, as only they see it.

    A plain `Serializer` with named fields rather than a `ModelSerializer`: a
    column added to `StudentProfile` later must not become student-visible
    because nobody remembered to exclude it. What is exposed here is exposed on
    purpose.

    Two fields are deliberately absent.

    **Home coordinates.** `home_latitude` and `home_longitude` exist solely as an
    input to pickup grouping — no client in this project reads them, and precise
    coordinates are the most sensitive datum on the profile. The student's own
    `home_address` is the human-meaningful version and is what a portal shows.

    **`base_monthly_fee`.** The resolved figure already appears on every
    statement, and a second source for one number is how the two drift apart.
    """

    id = serializers.UUIDField(source="public_id", read_only=True)
    university_id = serializers.CharField(read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    phone = serializers.CharField(source="user.phone", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    college_name = serializers.CharField(read_only=True)
    home_address = serializers.CharField(read_only=True)
    verification_state = serializers.CharField(read_only=True)
    verification_state_label = serializers.SerializerMethodField()
    commute_weekdays = serializers.SerializerMethodField()
    commute_weekdays_source = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)

    def get_verification_state_label(self, student) -> str:
        return dict(domain.VERIFICATION_STATE_CHOICES).get(
            student.verification_state, student.verification_state
        )

    def get_commute_weekdays(self, student) -> list[str]:
        """The days this student actually travels, defaults resolved.

        Resolved rather than raw, because an empty list on the profile means
        "use the institution default" and a student reading their own schedule
        needs the answer, not the sentinel.
        """
        from django.conf import settings

        return list(student.commute_weekdays or settings.STCL_COMMUTE_WEEKDAYS)

    def get_commute_weekdays_source(self, student) -> str:
        return "STUDENT" if student.commute_weekdays else "INSTITUTION_DEFAULT"


class RefreshRequestSerializer(serializers.Serializer):
    """A refresh token, for `/auth/token/refresh/` and `/auth/logout/`."""

    refresh = serializers.CharField()


class TokenPairSerializer(serializers.Serializer):
    """A fresh access token and the refresh token that replaces the old one."""

    access = serializers.CharField()
    refresh = serializers.CharField()


class RevokedSerializer(serializers.Serializer):
    revoked = serializers.IntegerField(help_text="Refresh tokens revoked.")
