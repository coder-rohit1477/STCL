"""Request ids, the access log, the log formats and the JSON 500."""

from __future__ import annotations

import json
import logging
import re

import pytest
from django.test import Client
from django.urls import path
from rest_framework.test import APIClient

from core.observability import JSONFormatter, RequestIDFilter

HEX_ID = re.compile(r"^[0-9a-f]{32}$")


def test_every_response_carries_a_fresh_request_id(client, db):
    first = client.get("/api/v1/health/")
    second = client.get("/api/v1/health/")

    assert HEX_ID.match(first["X-Request-ID"])
    assert first["X-Request-ID"] != second["X-Request-ID"]


def test_an_upstream_request_id_is_kept(client, db):
    response = client.get("/api/v1/health/", HTTP_X_REQUEST_ID="edge-7f3a9c21")

    assert response["X-Request-ID"] == "edge-7f3a9c21"


@pytest.mark.parametrize("bad", ["short", "has spaces in it", "x" * 65, "line\nbreak-123"])
def test_an_unusable_upstream_id_is_replaced(client, db, bad):
    """Never written into logs verbatim: it is attacker-controlled input."""
    response = client.get("/api/v1/health/", HTTP_X_REQUEST_ID=bad)

    assert HEX_ID.match(response["X-Request-ID"])


def test_one_access_line_per_request_with_the_jwt_user(caplog, api_factory, student):
    api = api_factory()
    api.login_as(student)

    caplog.clear()  # drop the sign-in request's own line
    with caplog.at_level(logging.INFO, logger="stcl.access"):
        response = api.get("/api/v1/auth/me/")

    [line] = [r for r in caplog.records if r.name == "stcl.access"]
    assert line.levelno == logging.INFO
    assert line.http == {
        "method": "GET",
        "path": "/api/v1/auth/me/",
        "status": 200,
        "duration_ms": line.http["duration_ms"],
    }
    assert line.http["duration_ms"] >= 0
    assert line.user_id == student.pk
    assert line.request_id == response["X-Request-ID"]


def test_anonymous_requests_log_no_user(caplog, db):
    with caplog.at_level(logging.INFO, logger="stcl.access"):
        APIClient().get("/api/v1/auth/me/")

    [line] = [r for r in caplog.records if r.name == "stcl.access"]
    assert line.http["status"] == 401
    assert line.user_id is None


def test_health_probes_stay_out_of_the_info_log(caplog, client, db):
    with caplog.at_level(logging.DEBUG, logger="stcl.access"):
        client.get("/api/v1/health/")

    [line] = [r for r in caplog.records if r.name == "stcl.access"]
    assert line.levelno == logging.DEBUG


def test_json_lines_carry_the_request_id_and_structured_fields():
    record = logging.LogRecord("stcl.access", logging.INFO, __file__, 1, "GET / 200", None, None)
    record.http = {"status": 200}
    record.user_id = 7
    RequestIDFilter().filter(record)

    line = json.loads(JSONFormatter().format(record))

    assert line["level"] == "INFO"
    assert line["logger"] == "stcl.access"
    assert line["message"] == "GET / 200"
    assert line["request_id"] == "-"  # outside a request
    assert line["http"] == {"status": 200}
    assert line["user_id"] == 7
    assert "T" in line["ts"]


def _boom(request):
    raise RuntimeError("deliberate failure for the 500 test")


urlpatterns = [path("boom/", _boom)]
handler500 = "core.exceptions.server_error"


@pytest.mark.urls("tests.test_observability")
def test_an_unhandled_error_is_json_with_the_request_id_and_logged(caplog, db):
    with caplog.at_level(logging.INFO, logger="stcl.access"):
        response = Client(raise_request_exception=False).get("/boom/")

    assert response.status_code == 500
    assert response["Content-Type"] == "application/json"
    body = response.json()
    assert body["request_id"] == response["X-Request-ID"]
    assert "deliberate" not in json.dumps(body), "internals must not reach the client"
    [line] = [r for r in caplog.records if r.name == "stcl.access"]
    assert line.levelno == logging.ERROR
    assert line.request_id == body["request_id"]
