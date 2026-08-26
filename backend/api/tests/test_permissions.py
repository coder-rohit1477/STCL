"""Role-based authorization primitives."""

from __future__ import annotations

from types import SimpleNamespace

from core import permissions


def _request(user):
    return SimpleNamespace(user=user)


def test_is_student_allows_only_students(student, driver):
    perm = permissions.IsStudent()
    assert perm.has_permission(_request(student), None)
    assert not perm.has_permission(_request(driver), None)


def test_is_driver_allows_only_drivers(student, driver):
    perm = permissions.IsDriver()
    assert perm.has_permission(_request(driver), None)
    assert not perm.has_permission(_request(student), None)


def test_student_or_guardian_accepts_both(student):
    perm = permissions.IsStudentOrGuardian()
    assert perm.has_permission(_request(student), None)


def test_unauthenticated_user_is_denied(db):
    from django.contrib.auth.models import AnonymousUser

    assert not permissions.IsStudent().has_permission(_request(AnonymousUser()), None)


def test_unverified_driver_cannot_act(driver):
    perm = permissions.IsVerifiedDriver()
    assert not perm.has_permission(_request(driver), None), (
        "a PENDING driver must not pass IsVerifiedDriver"
    )

    profile = driver.driver_profile
    profile.verification_state = "VERIFIED"
    profile.save(update_fields=["verification_state"])
    driver.refresh_from_db()

    assert perm.has_permission(_request(driver), None)
