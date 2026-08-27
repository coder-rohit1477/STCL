"""Identity and profile models: User, StudentProfile, DriverProfile, Guardian."""

from __future__ import annotations

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models

from core import domain
from core.models import TimeStampedModel


class UserManager(BaseUserManager):
    """Phone-number-first manager — STCL users sign in with a phone number."""

    use_in_migrations = True

    def create_user(self, phone: str, password: str | None = None, **extra):
        if not phone:
            raise ValueError("A phone number is required.")
        email = extra.pop("email", "")
        user = self.model(phone=phone, email=self.normalize_email(email), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone: str, password: str | None = None, **extra):
        extra.setdefault("role", domain.ROLE_ADMIN)
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("is_phone_verified", True)
        if extra["is_staff"] is not True or extra["is_superuser"] is not True:
            raise ValueError("Superuser must have is_staff and is_superuser set.")
        return self.create_user(phone, password, **extra)


class User(AbstractBaseUser, PermissionsMixin, TimeStampedModel):
    """A single account table for all four roles.

    The SRS describes one registration/verification system covering students,
    drivers, admins and guardians, so role lives on the user and the
    role-specific fields live in the profile tables below.
    """

    phone = models.CharField(max_length=20, unique=True, db_index=True)
    email = models.EmailField(blank=True)
    full_name = models.CharField(max_length=150)
    role = models.CharField(max_length=16, choices=domain.ROLE_CHOICES, default=domain.ROLE_STUDENT)
    is_phone_verified = models.BooleanField(
        default=False, help_text="Set once the OTP challenge has been passed."
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    objects = UserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = ["full_name"]

    class Meta(TimeStampedModel.Meta):
        db_table = "accounts_user"

    def __str__(self) -> str:
        return f"{self.full_name} ({self.role})"

    @property
    def is_student(self) -> bool:
        return self.role == domain.ROLE_STUDENT

    @property
    def is_driver(self) -> bool:
        return self.role == domain.ROLE_DRIVER

    @property
    def is_guardian(self) -> bool:
        return self.role == domain.ROLE_GUARDIAN

    @property
    def is_admin_role(self) -> bool:
        return self.role == domain.ROLE_ADMIN


class StudentProfile(TimeStampedModel):
    """Student-specific data. University ID is the verification anchor."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="student_profile")
    university_id = models.CharField(max_length=40, unique=True)
    college_name = models.CharField(max_length=150, blank=True)
    home_address = models.CharField(max_length=255, blank=True)
    verification_state = models.CharField(
        max_length=16,
        choices=domain.VERIFICATION_STATE_CHOICES,
        default="PENDING",
    )

    class Meta(TimeStampedModel.Meta):
        db_table = "accounts_student_profile"

    def __str__(self) -> str:
        return f"Student {self.university_id}"

    @property
    def is_verified(self) -> bool:
        return self.verification_state == "VERIFIED"


class DriverProfile(TimeStampedModel):
    """Driver-specific data plus the admin document-verification workflow."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="driver_profile")
    licence_number = models.CharField(max_length=40, unique=True)
    licence_document = models.FileField(upload_to="driver_docs/licence/", blank=True)
    identity_document = models.FileField(upload_to="driver_docs/identity/", blank=True)
    verification_state = models.CharField(
        max_length=16,
        choices=domain.VERIFICATION_STATE_CHOICES,
        default="PENDING",
        db_index=True,
    )
    rejection_reason = models.TextField(blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="drivers_verified",
        limit_choices_to={"role": domain.ROLE_ADMIN},
    )
    is_online = models.BooleanField(default=False, help_text="Driver has toggled availability on.")
    average_rating = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "accounts_driver_profile"

    def __str__(self) -> str:
        return f"Driver {self.licence_number} ({self.verification_state})"

    @property
    def is_verified(self) -> bool:
        return self.verification_state == "VERIFIED"

    @property
    def can_accept_rides(self) -> bool:
        return self.is_verified and self.is_online


class Guardian(TimeStampedModel):
    """A parent/guardian authorised to track a specific student's rides.

    Modelled as a first-class entity (not a UI-only concept) because the SRS
    describes guardian tracking as a functional requirement with its own portal
    and its own notifications.
    """

    # A ForeignKey, not OneToOne: one guardian may look after several students
    # (siblings at the same university). The UniqueConstraint below is what stops
    # a duplicate link, and it only becomes reachable because this is an FK.
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="guardian_links",
        help_text="The guardian's own login account.",
        limit_choices_to={"role": domain.ROLE_GUARDIAN},
    )
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="guardians")
    relationship = models.CharField(
        max_length=40, blank=True, help_text="e.g. Mother, Father, Uncle."
    )
    can_view_live_location = models.BooleanField(default=True)
    receives_ride_notifications = models.BooleanField(default=True)
    receives_sos_alerts = models.BooleanField(default=True)
    authorised_at = models.DateTimeField(null=True, blank=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "accounts_guardian"
        constraints = [
            models.UniqueConstraint(fields=["user", "student"], name="unique_guardian_per_student")
        ]
        indexes = [
            models.Index(fields=["user"], name="guardian_user_idx"),
            models.Index(fields=["student"], name="guardian_student_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.user.full_name} -> {self.student.university_id}"

    @property
    def is_authorised(self) -> bool:
        """A link only counts once the student has authorised it."""
        return self.authorised_at is not None

    @property
    def may_track(self) -> bool:
        """Authorised *and* permitted to see live location."""
        return self.is_authorised and self.can_view_live_location
