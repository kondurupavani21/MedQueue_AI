"""Deterministic tests for ML inference operational review safeguards."""

import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.ml.inference import predictor_instance


client = TestClient(app)


class StubProbabilityModel:
    """Minimal model stub with controlled class predictions and probabilities."""

    classes_ = np.array([0, 1, 2, 3, 4])

    def __init__(self, probabilities):
        self.probabilities = np.asarray(probabilities, dtype=float)

    def predict(self, feature_frame):
        return np.array([4])  # Zero-based class 4 maps to acuity level 5.

    def predict_proba(self, feature_frame):
        return np.array([self.probabilities])


def _stable_prediction_payload():
    """Use a stable synthetic presentation so emergency screening stays inactive."""
    return {
        "age": 35,
        "sex": "M",
        "arrival_mode": "walk-in",
        "chief_complaint_system": "general",
        "mental_status_triage": "alert",
        "systolic_bp": 120.0,
        "diastolic_bp": 80.0,
        "heart_rate": 72.0,
        "respiratory_rate": 16.0,
        "temperature_c": 36.8,
        "spo2": 98.0,
        "gcs_total": 15.0,
        "pain_score": 2.0,
        "model_type": "model_b_xgboost",
    }


def _install_stub_model(monkeypatch, probabilities):
    """Replace model loading and metadata access for this API request only."""
    stub_model = StubProbabilityModel(probabilities)

    monkeypatch.setattr(
        predictor_instance,
        "load_model",
        lambda model_identifier: stub_model,
    )
    monkeypatch.setattr(
        predictor_instance,
        "get_metadata",
        lambda: {"features_b": []},
    )


def test_low_model_confidence_requires_review(monkeypatch,authenticated_client):
    """Low confidence should add the explicit clinician-review reason."""
    # Predicted acuity 5 has probability 0.50; the top-two margin is 0.25.
    # This isolates the low-confidence trigger from the close-probability trigger.
    _install_stub_model(
        monkeypatch,
        [0.05, 0.10, 0.10, 0.25, 0.50],
    )

    response = authenticated_client.post(
        "/api/v1/models/predict",
        json=_stable_prediction_payload(),
    )

    assert response.status_code == 200
    result = response.json()

    assert result["confidence"] == 0.5
    assert result["review_required"] is True
    assert (
        "LOW_MODEL_CONFIDENCE: prediction requires clinician review"
        in result["review_reasons"]
    )
    assert not any(
        reason.startswith("CLOSE_CLASS_PROBABILITIES:")
        for reason in result["review_reasons"]
    )
    assert result["is_emergency"] is False


def test_close_class_probabilities_requires_review(monkeypatch,authenticated_client):
    """A narrow top-two probability margin should add its review reason."""
    # The top probabilities are 0.36 and 0.34 (margin 0.02).
    _install_stub_model(
        monkeypatch,
        [0.02, 0.08, 0.20, 0.34, 0.36],
    )

    response = authenticated_client.post(
        "/api/v1/models/predict",
        json=_stable_prediction_payload(),
    )

    assert response.status_code == 200
    result = response.json()

    assert result["review_required"] is True
    assert (
        "CLOSE_CLASS_PROBABILITIES: model classes are insufficiently separated"
        in result["review_reasons"]
    )
    assert result["is_emergency"] is False
    assert result["model_predicted_acuity"] == 5
    assert result["final_acuity"] == 5
