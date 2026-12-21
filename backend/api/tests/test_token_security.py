"""Refresh tokens: rotation, reuse detection, sign-out, sign-out everywhere.

The threat: a refresh token copied off a device (a backup, a shared
browser, malware). Before this, such a copy worked for a day, as often as
its holder liked, and signing out did not stop it.
"""

from __future__ import annotations

import logging
import time
from datetime import timedelta

import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

pytestmark = pytest.mark.django_db

LOGIN = "/api/v1/auth/token/"
REFRESH = "/api/v1/auth/token/refresh/"
LOGOUT = "/api/v1/auth/logout/"
LOGOUT_ALL = "/api/v1/auth/logout/all/"
ME = "/api/v1/auth/me/"


def sign_in(user) -> dict:
    response = APIClient().post(LOGIN, {"phone": user.phone, "password": "demo-pass-1234"})
    assert response.status_code == 200, response.content
    return response.json()


def refresh(token: str):
    return APIClient().post(REFRESH, {"refresh": token})


def code(response) -> str | None:
    return response.json().get("code")


@pytest.fixture
def strict(settings):
    """No grace window: any second use of a retired token is reuse."""
    settings.STCL_JWT_REUSE_GRACE_SECONDS = 0


# ---------------------------------------------------------------- rotation


def test_a_refresh_returns_a_new_pair_and_the_new_access_token_works(student):
    first = sign_in(student)
    response = refresh(first["refresh"])

    assert response.status_code == 200
    pair = response.json()
    assert pair["refresh"] != first["refresh"]
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {pair['access']}")
    assert client.get(ME).json()["phone"] == student.phone


def test_the_new_refresh_token_keeps_working_down_a_chain(student):
    token = sign_in(student)["refresh"]
    for _ in range(4):
        response = refresh(token)
        assert response.status_code == 200
        token = response.json()["refresh"]


def test_each_refresh_retires_the_token_it_was_given(student):
    token = sign_in(student)["refresh"]
    refresh(token)

    jti = RefreshToken(refresh(token).json()["refresh"])["jti"]  # grace re-issue
    assert BlacklistedToken.objects.filter(token__jti=RefreshToken(token, verify=False)["jti"])
    assert not BlacklistedToken.objects.filter(token__jti=jti).exists()


def test_a_token_issued_before_tracking_began_can_still_be_refreshed(student):
    """Sessions signed in before this release have no OutstandingToken row."""
    token = sign_in(student)["refresh"]
    OutstandingToken.objects.all().delete()

    assert refresh(token).status_code == 200
    assert refresh(token).status_code == 200  # within grace


def test_an_expired_access_token_in_the_header_does_not_block_a_refresh(student):
    pair = sign_in(student)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer not-a-valid-token")
    assert client.post(REFRESH, {"refresh": pair["refresh"]}).status_code == 200


# ---------------------------------------------------------------- refusals


@pytest.mark.parametrize(
    "body, status",
    [({}, 400), ({"refresh": ""}, 400), ({"refresh": "garbage"}, 401)],
)
def test_malformed_refresh_requests_are_refused(body, status):
    assert APIClient().post(REFRESH, body).status_code == status


def test_an_access_token_is_not_a_refresh_token(student):
    assert refresh(sign_in(student)["access"]).status_code == 401


def test_an_expired_refresh_token_is_refused(student):
    token = RefreshToken.for_user(student)
    token.set_exp(lifetime=timedelta(seconds=-1))
    assert refresh(str(token)).status_code == 401


def test_a_tampered_refresh_token_is_refused(student):
    token = sign_in(student)["refresh"]
    head, body, signature = token.split(".")
    flipped = signature[:-2] + ("AA" if signature[-2:] != "AA" else "BB")
    assert refresh(f"{head}.{body}.{flipped}").status_code == 401


def test_a_deactivated_user_cannot_refresh_and_nothing_is_retired(student):
    token = sign_in(student)["refresh"]
    student.is_active = False
    student.save()

    response = refresh(token)
    assert response.status_code == 401
    assert code(response) == "no_active_account"
    assert not BlacklistedToken.objects.exists()


# ---------------------------------------------------------------- reuse


def test_a_retired_token_used_again_within_the_grace_window_gets_a_pair(student):
    """Two tabs refreshing together, or a phone that lost the response."""
    token = sign_in(student)["refresh"]
    first = refresh(token)
    second = refresh(token)

    assert first.status_code == second.status_code == 200
    assert refresh(first.json()["refresh"]).status_code == 200
    assert refresh(second.json()["refresh"]).status_code == 200


def test_reuse_after_the_window_revokes_every_session_of_that_user(student, strict, caplog):
    token = sign_in(student)["refresh"]
    rotated = refresh(token).json()["refresh"]
    other_device = sign_in(student)["refresh"]

    with caplog.at_level(logging.WARNING, logger="stcl.security"):
        response = refresh(token)  # the copy comes back

    assert response.status_code == 401
    assert code(response) == "token_reused"
    # Both holders are out: we cannot tell the user from the thief.
    assert refresh(rotated).status_code == 401
    assert refresh(other_device).status_code == 401
    assert any("refresh token reused" in r.getMessage() for r in caplog.records)
    # The log names the account, never a token.
    assert all(token not in r.getMessage() for r in caplog.records)


def test_the_grace_window_really_closes(student, settings):
    settings.STCL_JWT_REUSE_GRACE_SECONDS = 1
    token = sign_in(student)["refresh"]
    assert refresh(token).status_code == 200
    time.sleep(1.2)
    assert code(refresh(token)) == "token_reused"


def test_reuse_revokes_only_that_users_sessions(student, other_student, strict):
    token = sign_in(student)["refresh"]
    refresh(token)
    bystander = sign_in(other_student)["refresh"]

    refresh(token)
    assert refresh(bystander).status_code == 200


# ---------------------------------------------------------------- sign-out


def test_signing_out_revokes_the_refresh_token(student):
    pair = sign_in(student)
    assert APIClient().post(LOGOUT, {"refresh": pair["refresh"]}).status_code == 204
    assert refresh(pair["refresh"]).status_code == 401


def test_a_signed_out_token_gets_no_grace_window(student):
    """Grace is for rotation races only: a revoked token never earns a pair."""
    pair = sign_in(student)
    APIClient().post(LOGOUT, {"refresh": pair["refresh"]})
    response = refresh(pair["refresh"])
    assert response.status_code == 401
    assert code(response) == "token_reused"


def test_signing_out_leaves_the_users_other_devices_signed_in(student):
    phone, laptop = sign_in(student), sign_in(student)
    APIClient().post(LOGOUT, {"refresh": phone["refresh"]})

    assert BlacklistedToken.objects.count() == 1  # the phone's token only
    assert refresh(laptop["refresh"]).status_code == 200


def test_signing_out_needs_no_access_token_and_is_idempotent(student):
    token = sign_in(student)["refresh"]
    client = APIClient()
    assert client.post(LOGOUT, {"refresh": token}).status_code == 204
    assert client.post(LOGOUT, {"refresh": token}).status_code == 204


def test_signing_out_with_an_expired_token_succeeds_quietly(student):
    token = RefreshToken.for_user(student)
    token.set_exp(lifetime=timedelta(seconds=-1))
    assert APIClient().post(LOGOUT, {"refresh": str(token)}).status_code == 204


@pytest.mark.parametrize("body, status", [({}, 400), ({"refresh": "garbage"}, 401)])
def test_signing_out_refuses_what_is_not_a_token(body, status):
    assert APIClient().post(LOGOUT, body).status_code == status


def test_signing_out_with_an_access_token_is_refused(student):
    assert APIClient().post(LOGOUT, {"refresh": sign_in(student)["access"]}).status_code == 401


# ---------------------------------------------------------------- everywhere


def test_sign_out_everywhere_revokes_every_session(student):
    sessions = [sign_in(student) for _ in range(3)]
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {sessions[0]['access']}")

    response = client.post(LOGOUT_ALL)
    assert response.status_code == 200
    assert response.json() == {"revoked": 3}
    assert all(refresh(s["refresh"]).status_code == 401 for s in sessions)


def test_sign_out_everywhere_needs_a_signed_in_caller():
    assert APIClient().post(LOGOUT_ALL).status_code == 401


def test_sign_out_everywhere_touches_no_one_else(student, other_student):
    mine, theirs = sign_in(student), sign_in(other_student)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {mine['access']}")
    client.post(LOGOUT_ALL)
    assert refresh(theirs["refresh"]).status_code == 200


def test_revocation_reaches_access_tokens_within_five_minutes():
    """Stated limit: access tokens are not tracked, so revocation reaches
    them only when they expire. That is acceptable only while they are short."""
    assert AccessToken.lifetime <= timedelta(minutes=5)


# ---------------------------------------------------------------- other issuers


def test_the_admin_sign_in_token_rotates_like_any_other(api, admin_user):
    token = api.post(
        "/api/v1/admin/login/", {"phone": admin_user.phone, "password": "demo-pass-1234"}
    ).json()["refresh"]
    assert OutstandingToken.objects.filter(user=admin_user).exists()
    assert refresh(token).status_code == 200


def test_sign_out_is_rate_limited(settings, student):
    settings.STCL_THROTTLE_RATES = {**settings.STCL_THROTTLE_RATES, "token_refresh_ip": "2/min"}
    client = APIClient()
    statuses = [client.post(LOGOUT, {"refresh": "garbage"}).status_code for _ in range(3)]
    assert statuses[-1] == 429


# ---------------------------------------------------------------- concurrency


def test_two_simultaneous_refreshes_of_one_token_are_decided_in_turn(
    transactional_db, django_db_serialized_rollback, student
):
    """Two tabs refresh at the same instant. Without the row lock both read
    "not retired" and the second blacklist insert collides; with it, the
    second waits, sees the rotation, and gets its own pair inside the grace
    window. Neither errors, and the token is retired exactly once."""
    import threading

    from django.db import connections

    token = sign_in(student)["refresh"]
    barrier = threading.Barrier(2)
    results: list[int] = []

    def worker():
        try:
            barrier.wait()
            results.append(refresh(token).status_code)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results == [200, 200]
    assert BlacklistedToken.objects.count() == 1
