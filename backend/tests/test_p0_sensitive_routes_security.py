"""Regression coverage for previously exposed clinical and administrative routes."""

import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/v1/models/status"),
        ("GET", "/api/v1/models/evaluation"),
        ("POST", "/api/v1/models/predict"),
        ("POST", "/api/v1/models/train"),
        ("POST", "/api/v1/triage/assess"),
        ("GET", "/api/v1/patients/P-UNAUTH/history"),
        ("POST", "/api/v1/patients/P-UNAUTH/history"),
        ("POST", "/api/v1/patients/P-UNAUTH/previous-consultations"),
        ("GET", "/api/v1/patients/P-UNAUTH/previous-consultations"),
        ("GET", "/api/v1/previous-consultations/PCON-UNAUTH"),
        ("PATCH", "/api/v1/previous-consultations/PCON-UNAUTH"),
        ("PATCH", "/api/v1/previous-consultations/PCON-UNAUTH/verify"),
        ("DELETE", "/api/v1/previous-consultations/PCON-UNAUTH"),
        ("POST", "/api/v1/consultations"),
        ("GET", "/api/v1/consultations"),
        ("GET", "/api/v1/consultations/patient/P-UNAUTH"),
        ("GET", "/api/v1/simulation/calibration"),
        ("GET", "/api/v1/simulation/results"),
        ("POST", "/api/v1/simulation/run"),
        ("GET", "/api/v1/stats/daily"),
    ],
)
def test_sensitive_routes_reject_missing_token(method, path):
    with TestClient(app) as client:
        response = client.request(method, path, json={} if method in {"POST", "PATCH"} else None)
    assert response.status_code == 401, (
        f"{method} {path} should require authentication; "
        f"received {response.status_code}: {response.text}"
    )
