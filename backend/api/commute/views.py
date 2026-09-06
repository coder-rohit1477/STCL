"""The student's read-only view of their own commute and fees.

Three endpoints, all `GET`, all scoped to the caller.

**None of them takes an identifier**, in the path or anywhere else. That is the
security design rather than an omission: an endpoint with nothing to look up has
nothing to look up *wrongly*, so there is no object reference to tamper with and
no filter to widen. Unknown query parameters are inert because none is read.

Nothing here calculates a fee. `MonthlyFeeStatement` is what Phase E wrote, and
these views read it.
"""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from commute.models import MonthlyFeeStatement, StudentAssignment
from commute.serializers import (
    StudentAssignmentSerializer,
    StudentFeeStatementSerializer,
)
from core.permissions import IsStudent


def _student_profile(request):
    """The caller's student profile.

    Mirrors `rides.views._student_profile`: an account carrying the STUDENT role
    with no profile attached is a broken account, not a server error, so it is
    refused rather than allowed to raise.
    """
    profile = getattr(request.user, "student_profile", None)
    if profile is None:
        raise PermissionDenied("No student profile is attached to this account.")
    return profile


def _statements_for(student):
    """Every statement belonging to this student, newest month first.

    The queryset is built from the profile, so there is no parameter a caller
    could supply that would widen it.
    """
    return (
        MonthlyFeeStatement.objects.filter(student=student)
        .prefetch_related("payments")
        .order_by("-period_year", "-period_month")
    )


class StudentCommuteView(APIView):
    """The student's cab, driver and place in the pickup run.

    Returns `assignment: null` with a **200** when the student has no seat.
    Having no cab yet is a state of the world, not a failed request, and a
    portal needs to say "you have not been assigned a cab" rather than show an
    error page.
    """

    permission_classes = [IsStudent]

    @extend_schema(
        responses={200: StudentAssignmentSerializer},
        summary="My cab assignment, driver and pickup position",
    )
    def get(self, request):
        student = _student_profile(request)
        assignment = (
            StudentAssignment.objects.filter(student=student, is_active=True)
            .select_related(
                "cab_assignment",
                "cab_assignment__cluster",
                "cab_assignment__vehicle",
                "cab_assignment__driver",
                "cab_assignment__driver__user",
            )
            .first()
        )
        if assignment is None:
            return Response({"assignment": None})
        return Response({"assignment": StudentAssignmentSerializer(assignment).data})


class StudentFeeListView(APIView):
    """Every monthly statement this student has, newest first.

    Unpaginated, matching every other list in this project: a student
    accumulates at most twelve of these a year.
    """

    permission_classes = [IsStudent]

    @extend_schema(
        responses={200: StudentFeeStatementSerializer(many=True)},
        summary="My monthly fee statements",
    )
    def get(self, request):
        statements = _statements_for(_student_profile(request))
        return Response(StudentFeeStatementSerializer(statements, many=True).data)


class StudentCurrentFeeView(APIView):
    """This month's statement, or an honest `null`.

    The month is named in the response either way, so a student is never left
    guessing which period they are looking at when no statement has been
    produced yet.

    `localdate()` is read here to decide which month "current" means. That is an
    API-layer concern: the fee engine itself never reads a clock, and this view
    only selects a row rather than computing anything.
    """

    permission_classes = [IsStudent]

    @extend_schema(
        responses={200: StudentFeeStatementSerializer},
        summary="This month's fee statement",
    )
    def get(self, request):
        from django.utils import timezone

        student = _student_profile(request)
        today = timezone.localdate()
        statement = (
            _statements_for(student)
            .filter(period_year=today.year, period_month=today.month)
            .first()
        )
        return Response(
            {
                "period": {"year": today.year, "month": today.month},
                "statement": (
                    StudentFeeStatementSerializer(statement).data if statement else None
                ),
            }
        )
