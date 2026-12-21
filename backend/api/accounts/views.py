"""Authentication and identity endpoints."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from accounts import services, tokens, verification
from accounts.serializers import (
    DriverDocumentSubmitSerializer,
    DriverProfileSerializer,
    GuardianAuthoriseSerializer,
    GuardianLinkSerializer,
    GuardianPermissionsSerializer,
    GuardianStudentSerializer,
    RefreshRequestSerializer,
    RegistrationSerializer,
    RevokedSerializer,
    StudentProfileSerializer,
    TokenPairSerializer,
    UserSerializer,
)
from core.permissions import IsDriver, IsGuardian, IsStudent
from core.throttling import LOGIN_THROTTLES, RegisterIPThrottle, TokenRefreshIPThrottle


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


class LoginView(TokenObtainPairView):
    """`/auth/token/`: simplejwt's sign-in, rate limited per IP and per account."""

    throttle_classes = LOGIN_THROTTLES


class _TokenEndpoint(APIView):
    """A view that reads a token from the body, not the header.

    No authentication classes, so an expired access token in the header
    cannot stop a refresh or a sign-out. DRF then answers a refused token
    with 403, having no challenge to send; naming the Bearer scheme keeps it
    a 401, as simplejwt's own views do.
    """

    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [TokenRefreshIPThrottle]

    def get_authenticate_header(self, request):
        return 'Bearer realm="api"'


class RefreshView(_TokenEndpoint):
    """`/auth/token/refresh/`: a new token pair; the old refresh token is retired.

    See accounts/tokens.py for rotation, reuse detection and the grace window.
    """

    @extend_schema(
        request=RefreshRequestSerializer,
        responses={200: TokenPairSerializer},
        summary="Refresh: swap a refresh token for a new pair",
    )
    def post(self, request):
        serializer = RefreshRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(tokens.rotate(serializer.validated_data["refresh"]))


class LogoutView(_TokenEndpoint):
    """`/auth/logout/`: revoke this session's refresh token.

    Needs only the refresh token, because the access token may already have
    expired by the time someone signs out. Idempotent: an expired or already
    revoked token is a success, since either way the session is over.
    """

    @extend_schema(
        request=RefreshRequestSerializer,
        responses={204: None},
        summary="Sign out: revoke a refresh token",
    )
    def post(self, request):
        serializer = RefreshRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tokens.revoke(serializer.validated_data["refresh"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class LogoutAllView(APIView):
    """`/auth/logout/all/`: revoke every refresh token the caller holds.

    For a lost phone. Access tokens already issued stay valid for the rest of
    their five minutes; nothing can renew them.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: RevokedSerializer}, summary="Sign out everywhere")
    def post(self, request):
        revoked = tokens.revoke_all_for(request.user.pk)
        return Response({"revoked": revoked})


class RegisterView(APIView):
    """Create a STUDENT, DRIVER or GUARDIAN account."""

    permission_classes = [AllowAny]
    throttle_classes = [RegisterIPThrottle]

    @extend_schema(
        request=RegistrationSerializer,
        responses={201: UserSerializer},
        summary="Register a new account",
    )
    def post(self, request):
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class MeView(APIView):
    """Return the authenticated user, including the role driving the client UI."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: UserSerializer}, summary="Current user")
    def get(self, request):
        return Response(UserSerializer(request.user).data)


# ------------------------------------------------------- Phase 3: guardians


class StudentGuardianListCreateView(APIView):
    """A student's guardians: list them, or authorise a new one by phone."""

    permission_classes = [IsStudent]

    @extend_schema(
        responses={200: GuardianLinkSerializer(many=True)},
        summary="List my guardians",
    )
    def get(self, request):
        links = services.guardians_for(_student_profile(request))
        return Response(GuardianLinkSerializer(links, many=True).data)

    @extend_schema(
        request=GuardianAuthoriseSerializer,
        responses={201: GuardianLinkSerializer},
        summary="Authorise a guardian",
    )
    def post(self, request):
        serializer = GuardianAuthoriseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        link = services.authorise_guardian(
            student=_student_profile(request), **serializer.validated_data
        )
        return Response(GuardianLinkSerializer(link).data, status=status.HTTP_201_CREATED)


class StudentGuardianDetailView(APIView):
    """Change what one guardian may see, or revoke them entirely."""

    permission_classes = [IsStudent]

    @extend_schema(
        request=GuardianPermissionsSerializer,
        responses={200: GuardianLinkSerializer},
        summary="Update a guardian's permissions",
    )
    def patch(self, request, public_id):
        serializer = GuardianPermissionsSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        link = services.update_guardian(
            student=_student_profile(request),
            public_id=public_id,
            **serializer.validated_data,
        )
        return Response(GuardianLinkSerializer(link).data)

    @extend_schema(responses={204: None}, summary="Revoke a guardian")
    def delete(self, request, public_id):
        services.revoke_guardian(student=_student_profile(request), public_id=public_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class GuardianStudentListView(APIView):
    """The students this guardian is authorised to follow."""

    permission_classes = [IsGuardian]

    @extend_schema(
        responses={200: GuardianStudentSerializer(many=True)},
        summary="Students I can follow",
    )
    def get(self, request):
        links = services.students_for(request.user)
        return Response(GuardianStudentSerializer(links, many=True).data)


# ------------------------------------------- Phase 5: driver documents


class StudentProfileView(APIView):
    """The student's own identity and personal details.

    `/auth/me/` returns the account; this returns the person — university id,
    college, address and the commute schedule their monthly fee is calculated
    against. There is no identifier in the URL and none is accepted: the profile
    returned is always the caller's own, which is what makes another student's
    profile unreachable rather than merely forbidden.
    """

    permission_classes = [IsStudent]

    @extend_schema(
        responses={200: StudentProfileSerializer},
        summary="My student profile",
    )
    def get(self, request):
        profile = _student_profile(request)
        return Response(StudentProfileSerializer(profile).data)


class DriverProfileView(APIView):
    """The driver's own verification status.

    The screen that answers "why can I not go online yet?" — verification state,
    the rejection reason if there is one, and which of the three documents are
    on file.
    """

    permission_classes = [IsDriver]

    @extend_schema(
        responses={200: DriverProfileSerializer},
        summary="My driver profile and verification status",
    )
    def get(self, request):
        profile = _driver_profile(request)
        return Response(DriverProfileSerializer(profile, context={"request": request}).data)


class DriverDocumentSubmitView(APIView):
    """Submit documents for admin review.

    Accepts JSON (reference numbers only) or multipart (with scans attached), so
    the same endpoint serves a device with a file picker and one without.

    A driver cannot verify themselves: there is no field here that sets
    `verification_state`, and submitting always lands them in PENDING and takes
    them offline until an admin has looked.
    """

    permission_classes = [IsDriver]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(
        request=DriverDocumentSubmitSerializer,
        responses={200: DriverProfileSerializer},
        summary="Submit driver documents for verification",
    )
    def post(self, request):
        serializer = DriverDocumentSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = verification.submit_documents(
            driver=_driver_profile(request), **serializer.validated_data
        )
        return Response(DriverProfileSerializer(profile, context={"request": request}).data)
