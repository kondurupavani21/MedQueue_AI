"""Pytest configuration and test isolation/authentication fixtures."""

import mongomock
import pytest
from fastapi.testclient import TestClient

import app.database.mongodb as mongodb
from app.main import app
from app.services.auth_service import seed_default_accounts
from app.services.llm_service import ai_summary_service


@pytest.fixture(autouse=True)
def clean_test_state():
    """Isolate every test using a fresh in-memory MongoDB database."""
    previous_client = mongodb._client_instance
    previous_db = mongodb._db_instance
    previous_mock = mongodb._is_mock
    previous_summary_db = ai_summary_service.db

    test_client = mongomock.MongoClient()

    try:
        mongodb._client_instance = test_client
        mongodb._db_instance = test_client["medqueue_ai_test"]
        mongodb._is_mock = True

        db = mongodb.get_mongodb()
        ai_summary_service.db = db

        # Reset transient operational collections.
        db["queue_entries"].delete_many({})
        db["announcement_events"].delete_many({})
        db["doctor_overrides"].delete_many({})
        db["ai_summaries"].delete_many({})
        db["patients"].delete_many({})
        db["encounters"].delete_many({})
        db["medical_history"].delete_many({})
        db["medical_documents"].delete_many({})

        # Keep only the known development/test seed accounts.
        db["users"].delete_many(
            {
                "email": {
                    "$nin": [
                        "doctor@medqueue.org",
                        "receptionist@medqueue.org",
                        "admin@medqueue.org",
                    ]
                }
            }
        )
        seed_default_accounts()

        yield

    finally:
        # Restore original database references even if setup or test fails.
        ai_summary_service.db = previous_summary_db
        mongodb._client_instance = previous_client
        mongodb._db_instance = previous_db
        mongodb._is_mock = previous_mock
        test_client.close()


@pytest.fixture
def authenticated_client():
    """Return a TestClient authenticated as the seeded Doctor account.

    Tests should use this fixture when calling endpoints that require a
    Doctor, Receptionist, or Admin bearer token. Use role-specific fixtures
    when the endpoint permission itself is being tested.
    """
    with TestClient(app) as client:
        login_response = client.post(
            "/api/v1/auth/login",
            json={
                "email": "doctor@medqueue.org",
                "password": "doctor123",
            },
        )
        assert login_response.status_code == 200, login_response.text

        token = login_response.json()["access_token"]
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client


@pytest.fixture
def receptionist_client():
    """Return a TestClient authenticated as the seeded Receptionist account."""
    with TestClient(app) as client:
        login_response = client.post(
            "/api/v1/auth/login",
            json={
                "email": "receptionist@medqueue.org",
                "password": "receptionist123",
            },
        )
        assert login_response.status_code == 200, login_response.text

        token = login_response.json()["access_token"]
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client


@pytest.fixture
def admin_client():
    """Return a TestClient authenticated as the seeded Admin account."""
    with TestClient(app) as client:
        login_response = client.post(
            "/api/v1/auth/login",
            json={
                "email": "admin@medqueue.org",
                "password": "admin123",
            },
        )
        assert login_response.status_code == 200, login_response.text

        token = login_response.json()["access_token"]
        client.headers.update({"Authorization": f"Bearer {token}"})
        yield client
