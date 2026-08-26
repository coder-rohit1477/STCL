"""Foundation smoke tests: the service boots, and auth + roles work."""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from core import domain


@pytest.fixture
def client():
    return APIClient()


def test_health_endpoint_reports_database_ok(client, db):
    response = client.get("/api/v1/health/")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert set(body["integrations"]) == {"maps", "payments", "push"}


def test_domain_contract_endpoint_serves_the_shared_enums(client, db):
    response = client.get("/api/v1/domain/")
    assert response.status_code == 200
    assert response.json()["rideTransitions"] == domain.RIDE_TRANSITIONS


def test_me_requires_authentication(client, db):
    assert client.get("/api/v1/auth/me/").status_code == 401


def test_student_registration_creates_profile(client, db):
    response = client.post(
        "/api/v1/auth/register/",
        {
            "phone": "+919111111111",
            "full_name": "New Student",
            "role": "STUDENT",
            "password": "demo-pass-1234",
            "university_id": "MUJ2427019999",
        },
    )
    assert response.status_code == 201, response.content
    assert response.json()["role"] == "STUDENT"

    from accounts.models import StudentProfile

    assert StudentProfile.objects.filter(university_id="MUJ2427019999").exists()


def test_student_registration_requires_university_id(client, db):
    response = client.post(
        "/api/v1/auth/register/",
        {
            "phone": "+919222222222",
            "full_name": "No ID",
            "role": "STUDENT",
            "password": "demo-pass-1234",
        },
    )
    assert response.status_code == 400
    assert "university_id" in response.json()


def test_admin_role_cannot_self_register(client, db):
    response = client.post(
        "/api/v1/auth/register/",
        {
            "phone": "+919333333333",
            "full_name": "Sneaky Admin",
            "role": "ADMIN",
            "password": "demo-pass-1234",
        },
    )
    assert response.status_code == 400
    assert "role" in response.json()


def test_login_returns_jwt_and_me_resolves_role(client, student):
    token_response = client.post(
        "/api/v1/auth/token/",
        {"phone": student.phone, "password": "demo-pass-1234"},
    )
    assert token_response.status_code == 200, token_response.content
    access = token_response.json()["access"]

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    me = client.get("/api/v1/auth/me/")
    assert me.status_code == 200
    assert me.json()["role"] == "STUDENT"
    assert me.json()["full_name"] == "Sarah Student"
