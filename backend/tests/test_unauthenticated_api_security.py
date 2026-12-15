"""Unauthenticated-access regression tests for protected API resources."""

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/v1/patients"),
        ("GET", "/api/v1/patients/PATIENT-UNAUTH-TEST"),
        ("GET", "/api/v1/patients/PATIENT-UNAUTH-TEST/encounters"),
        ("GET", "/api/v1/encounters/ENC-UNAUTH-TEST"),
        ("GET", "/api/v1/queue"),
        ("GET", "/api/v1/queue/summary"),
        ("GET", "/api/v1/queue/config"),
    ],
)
def test_protected_patient_encounter_and_queue_routes_reject_missing_token(
    method, path
):
    """Protected patient, encounter, and queue reads reject missing credentials."""
    with TestClient(app) as client:
        response = client.request(method, path)

    assert response.status_code == 401, (
        f"{method} {path} should reject unauthenticated access; "
        f"received {response.status_code}: {response.text}"
    )
