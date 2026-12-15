"""Integration tests for authentication and role-based authorization."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas.auth import UserCreate
from app.services.auth_service import seed_default_accounts

client = TestClient(app)


@pytest.fixture(autouse=True)
def ensure_seed_accounts():
    """Ensure development/test seed accounts exist before each test."""
    seed_default_accounts()


def login_as(email: str, password: str) -> str:
    """Log in and return the bearer access token."""
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth_headers(token: str) -> dict:
    """Build Authorization headers for an access token."""
    return {"Authorization": f"Bearer {token}"}


def test_seed_accounts_login():
    """Verify Doctor, Receptionist, and Admin development accounts can log in."""
    expected = [
        ("doctor@medqueue.org", "doctor123", "Doctor"),
        ("receptionist@medqueue.org", "receptionist123", "Receptionist"),
        ("admin@medqueue.org", "admin123", "Admin"),
    ]

    for email, password, expected_role in expected:
        response = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["access_token"]
        assert body["user"]["role"] == expected_role


def test_invalid_login():
    """Wrong credentials must return 401 Unauthorized."""
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "doctor@medqueue.org",
            "password": "wrongpassword123",
        },
    )
    assert response.status_code == 401


def test_anonymous_signup_is_rejected():
    """Unauthenticated users must not be able to create staff accounts."""
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": f"anonymous-{uuid4().hex[:8]}@hospital.org",
            "password": "securepass123",
            "full_name": "Anonymous Signup Attempt",
            "role": "Doctor",
            "department": "General Medicine",
        },
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("doctor@medqueue.org", "doctor123"),
        ("receptionist@medqueue.org", "receptionist123"),
    ],
)
def test_non_admin_signup_is_rejected(email: str, password: str):
    """Doctors and Receptionists must not create staff accounts."""
    token = login_as(email, password)
    response = client.post(
        "/api/v1/auth/signup",
        headers=auth_headers(token),
        json={
            "email": f"blocked-{uuid4().hex[:8]}@hospital.org",
            "password": "securepass123",
            "full_name": "Blocked Signup Attempt",
            "role": "Doctor",
            "department": "General Medicine",
        },
    )
    assert response.status_code == 403


def test_admin_can_create_staff_account_and_user_can_access_profile():
    """An Admin can create a Doctor account, which can then log in and view /me."""
    admin_token = login_as("admin@medqueue.org", "admin123")
    email = f"newdoctor-{uuid4().hex[:8]}@hospital.org"

    signup_response = client.post(
        "/api/v1/auth/signup",
        headers=auth_headers(admin_token),
        json={
            "email": email,
            "password": "securepass123",
            "full_name": "Dr. Arun Varma",
            "role": "Doctor",
            "department": "Cardiology",
        },
    )
    assert signup_response.status_code == 201, signup_response.text

    created_user = signup_response.json()
    assert created_user["email"] == email
    assert created_user["role"] == "Doctor"
    assert created_user["department"] == "Cardiology"
    assert created_user["user_id"].startswith("USR-")

    doctor_token = login_as(email, "securepass123")
    me_response = client.get(
        "/api/v1/auth/me",
        headers=auth_headers(doctor_token),
    )
    assert me_response.status_code == 200, me_response.text
    assert me_response.json()["email"] == email


def test_invalid_role_is_rejected():
    """Roles outside the permitted Literal values must fail request validation."""
    admin_token = login_as("admin@medqueue.org", "admin123")

    response = client.post(
        "/api/v1/auth/signup",
        headers=auth_headers(admin_token),
        json={
            "email": f"invalid-role-{uuid4().hex[:8]}@hospital.org",
            "password": "securepass123",
            "full_name": "Invalid Role User",
            "role": "SuperAdmin",
            "department": "General Medicine",
        },
    )
    assert response.status_code == 422


def test_department_defaults_to_general_medicine():
    """New user schemas default to Doctor and General Medicine."""
    payload = UserCreate(
        email=f"department-{uuid4().hex[:8]}@hospital.org",
        password="securepass123",
        full_name="Department Default Test",
    )
    assert payload.role == "Doctor"
    assert payload.department == "General Medicine"


def test_unauthorized_profile_access():
    """The /me endpoint must reject missing and malformed bearer tokens."""
    missing_token_response = client.get("/api/v1/auth/me")
    assert missing_token_response.status_code == 401

    malformed_token_response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer invalidtoken123"},
    )
    assert malformed_token_response.status_code == 401


def test_admin_role_restriction_on_user_listing():
    """Only Admin can list staff users."""
    receptionist_token = login_as(
        "receptionist@medqueue.org",
        "receptionist123",
    )
    forbidden_response = client.get(
        "/api/v1/auth/users",
        headers=auth_headers(receptionist_token),
    )
    assert forbidden_response.status_code == 403

    admin_token = login_as("admin@medqueue.org", "admin123")
    allowed_response = client.get(
        "/api/v1/auth/users",
        headers=auth_headers(admin_token),
    )
    assert allowed_response.status_code == 200, allowed_response.text
    assert len(allowed_response.json()) >= 3
