"""Admin sign-in.

The Phase 5 promise is "no more pasted tokens": an admin signs in with a phone
number and a password, and a non-admin never receives an admin-panel token at
all. These tests are what make that a rule rather than a claim.
"""

from __future__ import annotations

import pytest

LOGIN = "/api/v1/admin/login/"
DASHBOARD = "/api/v1/admin/dashboard/"


def test_admin_signs_in_and_receives_a_token_pair(api, admin_user):
    response = api.post(LOGIN, {"phone": admin_user.phone, "password": "demo-pass-1234"})

    assert response.status_code == 200
    body = response.json()
    assert body["access"] and body["refresh"]
    assert body["user"]["role"] == "ADMIN"
    assert body["user"]["full_name"] == admin_user.full_name


def test_the_issued_access_token_opens_the_admin_panel(api, admin_user):
    token = api.post(LOGIN, {"phone": admin_user.phone, "password": "demo-pass-1234"}).json()[
        "access"
    ]
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    assert api.get(DASHBOARD).status_code == 200


def test_the_issued_refresh_token_works_on_the_shared_refresh_endpoint(api, admin_user):
    """Admin login is a wrapper, not a second auth system."""
    refresh = api.post(LOGIN, {"phone": admin_user.phone, "password": "demo-pass-1234"}).json()[
        "refresh"
    ]

    response = api.post("/api/v1/auth/token/refresh/", {"refresh": refresh})

    assert response.status_code == 200
    assert response.json()["access"]


@pytest.mark.parametrize("role_fixture", ["student", "driver", "guardian_user"])
def test_a_non_admin_cannot_sign_in_to_the_panel(api, request, role_fixture):
    """The role gate is at issue time — no token is handed out at all."""
    user = request.getfixturevalue(role_fixture)

    response = api.post(LOGIN, {"phone": user.phone, "password": "demo-pass-1234"})

    assert response.status_code == 403
    assert "access" not in response.json()


def test_a_wrong_password_is_refused(api, admin_user):
    response = api.post(LOGIN, {"phone": admin_user.phone, "password": "not-the-password"})

    assert response.status_code == 403
    assert "access" not in response.json()


def test_an_unknown_phone_number_gives_the_same_answer_as_a_wrong_password(api, admin_user):
    """No account enumeration: both failures read identically."""
    wrong_password = api.post(LOGIN, {"phone": admin_user.phone, "password": "nope-nope-nope"})
    unknown_phone = api.post(LOGIN, {"phone": "+910000000000", "password": "nope-nope-nope"})

    assert wrong_password.status_code == unknown_phone.status_code == 403
    assert wrong_password.json() == unknown_phone.json()


def test_a_deactivated_admin_cannot_sign_in(api, admin_user):
    admin_user.is_active = False
    admin_user.save(update_fields=["is_active"])

    assert (
        api.post(LOGIN, {"phone": admin_user.phone, "password": "demo-pass-1234"}).status_code
        == 403
    )


def test_the_dashboard_rejects_an_anonymous_caller(api):
    assert api.get(DASHBOARD).status_code == 401


@pytest.mark.parametrize(
    "path",
    [
        DASHBOARD,
        "/api/v1/admin/drivers/",
        "/api/v1/admin/students/",
        "/api/v1/admin/rides/",
        "/api/v1/admin/complaints/",
        "/api/v1/admin/payments/",
        "/api/v1/admin/sos/",
    ],
)
def test_every_admin_path_refuses_a_student_token(api, student, path):
    """A student token is not a weaker admin token — it is no admin token."""
    assert api.login_as(student).get(path).status_code == 403


@pytest.mark.parametrize(
    "path",
    [
        DASHBOARD,
        "/api/v1/admin/drivers/",
        "/api/v1/admin/rides/",
        "/api/v1/admin/complaints/",
    ],
)
def test_every_admin_path_refuses_a_driver_token(api, verified_online_driver, path):
    assert api.login_as(verified_online_driver).get(path).status_code == 403


def test_a_guardian_token_cannot_read_the_admin_ride_register(api, guardian_user):
    """Guardians are read-only over *their* students, not over the platform."""
    assert api.login_as(guardian_user).get("/api/v1/admin/rides/").status_code == 403
