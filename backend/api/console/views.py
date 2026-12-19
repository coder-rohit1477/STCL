"""Admin panel endpoints, all mounted under /api/v1/admin/.

Every view here requires `IsAdminRole` — except the login endpoint, which is how
an admin gets a token in the first place. There is no other way in: the panel no
longer accepts a pasted token, and a student or driver token is refused by the
same permission class that guards the SOS queue.

The three mutating endpoints (approve, reject, complaint state) delegate to the
owning app's service, so the rules they enforce are the same ones the rest of the
backend enforces. Nothing in this module writes a model field directly.
"""

from __future__ import annotations

from django.contrib.auth import authenticate
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from accounts import verification
from accounts.serializers import DriverProfileSerializer, UserSerializer
from console import services
from console.serializers import (
    AdminFeePaymentSerializer,
    AdminLoginSerializer,
    AdminPaymentSerializer,
    AdminRideDetailSerializer,
    AdminRideSerializer,
    AdminSessionSerializer,
    AdminStudentSerializer,
    DashboardSerializer,
    RejectDriverSerializer,
)
from core import domain
from core.permissions import IsAdminRole
from core.throttling import LOGIN_THROTTLES
from engagement import complaints as complaint_service
from engagement.serializers import ComplaintSerializer, ComplaintStateSerializer

#: How many rows a register returns. The same cap and the same reasoning as the
#: notification inbox: a prototype does not need cursors, and an unbounded list
#: is a footgun.
PAGE_LIMIT = 200


# --------------------------------------------------------------------- auth


class AdminLoginView(APIView):
    """Sign in to the admin panel: phone + password, out comes a JWT pair.

    A deliberate wrapper around the shared `/auth/token/` endpoint rather than a
    second auth system — the tokens are issued the same way, so
    `/auth/token/refresh/` works on them unchanged.

    What it adds is a **role gate at issue time**: a student or driver signing in
    here never receives a token at all. Checking the role in the panel's
    JavaScript would be advice; checking it here is a rule.
    """

    permission_classes = [AllowAny]
    throttle_classes = LOGIN_THROTTLES

    @extend_schema(
        request=AdminLoginSerializer,
        responses={200: AdminSessionSerializer},
        summary="Admin sign-in",
    )
    def post(self, request):
        serializer = AdminLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = authenticate(
            request,
            username=serializer.validated_data["phone"],
            password=serializer.validated_data["password"],
        )
        # One message for "no such account" and for "wrong password", so this
        # endpoint cannot be used to enumerate which phone numbers exist.
        if user is None:
            raise PermissionDenied("Those sign-in details were not recognised.")
        if not user.is_active:
            raise PermissionDenied("That account is not active.")
        if not user.is_admin_role:
            raise PermissionDenied(
                "That account is not an administrator. Students and drivers use the mobile app."
            )

        refresh = RefreshToken.for_user(user)
        payload = {
            "access": str(refresh.access_token),
            "refresh": str(refresh),
            "user": UserSerializer(user).data,
        }
        return Response(AdminSessionSerializer(payload).data)


# ---------------------------------------------------------------- dashboard


class DashboardView(APIView):
    """Live counts of users, rides, revenue, alerts and complaints."""

    permission_classes = [IsAdminRole]

    @extend_schema(responses={200: DashboardSerializer}, summary="Admin dashboard")
    def get(self, request):
        return Response(DashboardSerializer(services.dashboard()).data)


# ------------------------------------------------------- driver verification


class AdminDriverListView(ListAPIView):
    """The driver register, filterable by verification state.

    `?verification=PENDING&awaiting_review=true` is the verification queue: the
    drivers who have actually handed something in and are waiting on an admin.
    """

    permission_classes = [IsAdminRole]
    serializer_class = DriverProfileSerializer
    pagination_class = None

    @extend_schema(
        parameters=[
            OpenApiParameter("verification", str, description="PENDING | VERIFIED | REJECTED"),
            OpenApiParameter("online", bool, description="Filter by availability"),
            OpenApiParameter(
                "awaiting_review",
                bool,
                description="Only drivers whose documents are submitted and unreviewed",
            ),
        ],
        summary="List drivers (admin)",
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_serializer_context(self):
        return {"request": self.request}

    def get_queryset(self):
        params = self.request.query_params
        if params.get("awaiting_review") == "true":
            return verification.pending_queue()[:PAGE_LIMIT]

        online = params.get("online")
        return verification.drivers(
            verification_state=_state_filter(params.get("verification"), "verificationStates"),
            online=None if online is None else online == "true",
        )[:PAGE_LIMIT]


class AdminDriverDetailView(APIView):
    """One driver, with the three documents an admin reviews."""

    permission_classes = [IsAdminRole]

    @extend_schema(responses={200: DriverProfileSerializer}, summary="Driver detail (admin)")
    def get(self, request, public_id):
        driver = verification.drivers().filter(public_id=public_id).first()
        if driver is None:
            raise NotFound("No such driver.")
        return Response(DriverProfileSerializer(driver, context={"request": request}).data)


class AdminDriverApproveView(APIView):
    """Approve a driver's documents: PENDING -> VERIFIED.

    After this the driver may go online and accept rides. Approving does not put
    them online — that stays their decision.
    """

    permission_classes = [IsAdminRole]

    @extend_schema(
        request=None,
        responses={200: DriverProfileSerializer},
        summary="Approve a driver",
    )
    def post(self, request, public_id):
        driver = verification.approve(public_id=public_id, actor=request.user)
        return Response(DriverProfileSerializer(driver, context={"request": request}).data)


class AdminDriverRejectView(APIView):
    """Reject a driver's documents, with a reason they can act on."""

    permission_classes = [IsAdminRole]

    @extend_schema(
        request=RejectDriverSerializer,
        responses={200: DriverProfileSerializer},
        summary="Reject a driver",
    )
    def post(self, request, public_id):
        serializer = RejectDriverSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        driver = verification.reject(
            public_id=public_id,
            actor=request.user,
            reason=serializer.validated_data["reason"],
        )
        return Response(DriverProfileSerializer(driver, context={"request": request}).data)


# ----------------------------------------------------------------- students


class AdminStudentListView(ListAPIView):
    """The student register."""

    permission_classes = [IsAdminRole]
    serializer_class = AdminStudentSerializer
    pagination_class = None

    @extend_schema(
        parameters=[
            OpenApiParameter("verification", str, description="PENDING | VERIFIED | REJECTED"),
            OpenApiParameter("search", str, description="Name, phone or university ID"),
        ],
        summary="List students (admin)",
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        params = self.request.query_params
        return services.students(
            verification_state=_state_filter(params.get("verification"), "verificationStates"),
            search=params.get("search", "").strip(),
        )[:PAGE_LIMIT]


# -------------------------------------------------------------------- rides


class AdminRideListView(ListAPIView):
    """Every ride, at every stage of its lifecycle.

    `?state=ACTIVE` is the panel's default: the three in-flight states at once.
    """

    permission_classes = [IsAdminRole]
    serializer_class = AdminRideSerializer
    pagination_class = None

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "state",
                str,
                description="A ride state, or ACTIVE for all three in-flight states",
            ),
            OpenApiParameter("search", str, description="Student, driver or address"),
        ],
        summary="List rides (admin)",
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        params = self.request.query_params
        state = params.get("state")
        if state and state != "ACTIVE":
            state = _state_filter(state, "rideStates")
        return services.rides(state=state, search=params.get("search", "").strip())[:PAGE_LIMIT]


class AdminRideDetailView(APIView):
    """One ride: both parties, the vehicle, the state and where the driver is.

    The map and ETA come from the same tracking data the student sees, so the
    admin view cannot disagree with the student view.
    """

    permission_classes = [IsAdminRole]

    @extend_schema(responses={200: AdminRideDetailSerializer}, summary="Ride detail (admin)")
    def get(self, request, public_id):
        ride = services.ride_detail(public_id)
        return Response(AdminRideDetailSerializer(ride, context={"request": request}).data)


# --------------------------------------------------------------- complaints


class AdminComplaintListView(ListAPIView):
    """The complaint queue: Open, In review and Resolved.

    `?state=OPEN_ONLY` narrows to the ones still needing attention.
    """

    permission_classes = [IsAdminRole]
    serializer_class = ComplaintSerializer
    pagination_class = None

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "state",
                str,
                description="A complaint state, or OPEN_ONLY for everything unresolved",
            )
        ],
        summary="List complaints (admin)",
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        state = self.request.query_params.get("state")
        if state and state != "OPEN_ONLY":
            state = _state_filter(state, "complaintStates")
        return services.complaints(state=state)[:PAGE_LIMIT]


class AdminComplaintStateView(APIView):
    """Move a complaint on, with a response the person who complained will see."""

    permission_classes = [IsAdminRole]

    @extend_schema(
        request=ComplaintStateSerializer,
        responses={200: ComplaintSerializer},
        summary="Update a complaint's state",
    )
    def post(self, request, public_id):
        serializer = ComplaintStateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        complaint = complaint_service.set_state(
            public_id=public_id,
            actor=request.user,
            target=serializer.validated_data["state"],
            response=serializer.validated_data["response"],
        )
        return Response(ComplaintSerializer(complaint).data)


# ----------------------------------------------------------------- payments


class AdminPaymentListView(ListAPIView):
    """The payment ledger — **read-only**.

    There is no admin endpoint that creates, refunds or re-states a payment.
    A payment reaches PAID only by presenting a signature the server verifies,
    and no amount of admin authority is a substitute for one.
    """

    permission_classes = [IsAdminRole]
    serializer_class = AdminPaymentSerializer
    pagination_class = None

    @extend_schema(
        parameters=[OpenApiParameter("state", str, description="A payment state")],
        summary="List payments (admin, read-only)",
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        state = _state_filter(self.request.query_params.get("state"), "paymentStates")
        return services.payments(state=state)[:PAGE_LIMIT]


class AdminFeePaymentListView(ListAPIView):
    """The monthly-fee ledger. **Read-only**, for the same reason as payments."""

    permission_classes = [IsAdminRole]
    serializer_class = AdminFeePaymentSerializer
    pagination_class = None

    @extend_schema(
        parameters=[OpenApiParameter("state", str, description="A payment state")],
        summary="List monthly-fee payments (admin, read-only)",
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        state = _state_filter(self.request.query_params.get("state"), "paymentStates")
        return services.fee_payments(state=state)[:PAGE_LIMIT]


# ------------------------------------------------------------------ helpers


def _state_filter(value: str | None, contract_key: str) -> str | None:
    """Accept a filter value only if the shared contract knows it.

    An unknown value is dropped rather than passed to the ORM, so a typo in a
    query string returns the unfiltered list instead of a 500.
    """
    if not value:
        return None
    return value if value in domain.values(contract_key) else None
