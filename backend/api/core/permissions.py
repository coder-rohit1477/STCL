"""Role-based DRF permission classes.

Roles come from the shared domain contract (packages/shared/domain.json) so the
backend can never drift from what the mobile and admin clients expect.
"""

from __future__ import annotations

from rest_framework.permissions import BasePermission

from core import domain


class HasRole(BasePermission):
    """Base class: subclasses declare `required_roles`."""

    required_roles: tuple[str, ...] = ()

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not (user and user.is_authenticated):
            return False
        return user.role in self.required_roles


class IsStudent(HasRole):
    required_roles = (domain.ROLE_STUDENT,)


class IsDriver(HasRole):
    required_roles = (domain.ROLE_DRIVER,)


class IsGuardian(HasRole):
    required_roles = (domain.ROLE_GUARDIAN,)


class IsAdminRole(HasRole):
    required_roles = (domain.ROLE_ADMIN,)


class IsStudentOrGuardian(HasRole):
    """Guardians share the student's read-only view of a ride (SRS scenario 2)."""

    required_roles = (domain.ROLE_STUDENT, domain.ROLE_GUARDIAN)


class IsVerifiedDriver(IsDriver):
    """A driver may only act on rides once an admin has verified their documents."""

    def has_permission(self, request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        profile = getattr(request.user, "driver_profile", None)
        return bool(profile and profile.is_verified)
