"""Rate limits on sign-in, refresh and registration.

conftest turns every limit off; each test here turns on only the one it is
about, with a small number so the limit is reached in a few requests. Clients
are told apart by REMOTE_ADDR, which is what the server sees with no proxy.
"""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

TOKEN = "/api/v1/auth/token/"
ADMIN_LOGIN = "/api/v1/admin/login/"
REFRESH = "/api/v1/auth/token/refresh/"
REGISTER = "/api/v1/auth/register/"


def _limit(settings, **rates):
    settings.STCL_THROTTLE_RATES = {**settings.STCL_THROTTLE_RATES, **rates}


def _client(ip: str) -> APIClient:
    return APIClient(REMOTE_ADDR=ip)


def _wrong_login(client, phone="+919000000001", url=TOKEN):
    return client.post(url, {"phone": phone, "password": "wrong"}, format="json")


@pytest.mark.parametrize("url", [TOKEN, ADMIN_LOGIN])
def test_sign_in_is_limited_per_client_ip(settings, student, url):
    _limit(settings, login_ip="3/min")
    attacker = _client("203.0.113.10")

    statuses = [_wrong_login(attacker, url=url).status_code for _ in range(3)]
    blocked = _wrong_login(attacker, url=url)

    assert 429 not in statuses
    assert blocked.status_code == 429
    assert int(blocked["Retry-After"]) > 0
    assert blocked.json()["detail"].startswith("Too many attempts. Please try again in ")
    # A different machine is unaffected.
    assert _wrong_login(_client("203.0.113.20"), url=url).status_code != 429


def test_sign_in_is_limited_per_account_across_ips(settings, student):
    _limit(settings, login_account="2/min")

    for n in range(2):
        assert _wrong_login(_client(f"198.51.100.{n}")).status_code != 429
    blocked = _wrong_login(_client("198.51.100.99"))

    assert blocked.status_code == 429
    # Another account, from the same machines, is unaffected.
    assert _wrong_login(_client("198.51.100.99"), phone="+919000000555").status_code != 429


def test_the_correct_password_is_refused_too_once_limited(settings, student):
    """A limit that a right guess could slip through would not be a limit."""
    _limit(settings, login_account="1/min")
    _wrong_login(_client("192.0.2.1"))

    right = _client("192.0.2.2").post(
        TOKEN, {"phone": "+919000000001", "password": "demo-pass-1234"}, format="json"
    )

    assert right.status_code == 429
    assert "access" not in right.json()


def test_a_spoofed_forwarded_for_header_does_not_escape_the_limit(settings, student):
    """With no proxy configured, X-Forwarded-For is the client's own claim."""
    _limit(settings, login_ip="2/min")
    attacker = _client("203.0.113.50")

    for n in range(2):
        attacker.post(
            TOKEN,
            {"phone": "+919000000001", "password": "wrong"},
            format="json",
            HTTP_X_FORWARDED_FOR=f"10.0.0.{n}",
        )
    blocked = attacker.post(
        TOKEN,
        {"phone": "+919000000001", "password": "wrong"},
        format="json",
        HTTP_X_FORWARDED_FOR="10.0.0.99",
    )

    assert blocked.status_code == 429


def test_behind_one_proxy_the_forwarded_client_address_is_used(settings, student):
    """On Render (STCL_NUM_PROXIES=1) every request arrives from the proxy."""
    _limit(settings, login_ip="1/min")
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}
    proxy = _client("10.10.10.10")

    first = proxy.post(
        TOKEN, {"phone": "x", "password": "y"}, format="json", HTTP_X_FORWARDED_FOR="203.0.113.1"
    )
    other_client = proxy.post(
        TOKEN, {"phone": "x", "password": "y"}, format="json", HTTP_X_FORWARDED_FOR="203.0.113.2"
    )
    same_client = proxy.post(
        TOKEN, {"phone": "x", "password": "y"}, format="json", HTTP_X_FORWARDED_FOR="203.0.113.1"
    )

    assert first.status_code != 429
    assert other_client.status_code != 429
    assert same_client.status_code == 429


def test_registration_is_limited_per_client_ip(settings, db):
    _limit(settings, register_ip="1/hour")
    client = _client("203.0.113.70")
    payload = {
        "phone": "+919333333333",
        "full_name": "First Student",
        "role": "STUDENT",
        "password": "demo-pass-1234",
        "university_id": "MUJ2427018888",
    }

    assert client.post(REGISTER, payload, format="json").status_code == 201
    second = client.post(
        REGISTER, {**payload, "phone": "+919444444444", "university_id": "MUJ2427017777"}
    )
    assert second.status_code == 429


def test_token_refresh_is_limited_per_client_ip(settings, db):
    _limit(settings, token_refresh_ip="1/min")
    client = _client("203.0.113.80")

    assert client.post(REFRESH, {"refresh": "not-a-token"}, format="json").status_code == 401
    assert client.post(REFRESH, {"refresh": "not-a-token"}, format="json").status_code == 429


def test_limits_are_on_by_default(settings):
    """conftest switches them off for the suite; the shipped defaults are real."""
    from importlib import reload

    from config import settings as config_settings

    shipped = reload(config_settings).STCL_THROTTLE_RATES

    assert all(shipped.values()), shipped
