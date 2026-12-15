"""Automated Consistency Tests for OPD Queue, Emergency Safety Screening, and Triage Priority."""
import uuid
import pytest

from app.services.auth_service import seed_default_accounts
from app.services.triage_service import calculate_triage_priority
from app.schemas.triage import TriageInput


@pytest.fixture(autouse=True)
def setup_accounts():
    seed_default_accounts()


def test_critical_hypoxia_emergency_screening_60_percent(authenticated_client):
    """Verify that SpO2 60% is escalated and flagged for probe recheck."""
    client = authenticated_client
    phone = f"9{uuid.uuid4().int % 1000000000:09d}"
    p_resp = client.post("/api/v1/patients", json={
        "full_name": "Hypoxic Patient Test", "age": 62, "gender": "Male", "contact": phone,
    })
    assert p_resp.status_code == 201, p_resp.text
    p_code = p_resp.json()["patient_code"]

    e_resp = client.post("/api/v1/encounters", json={
        "patient_code": p_code,
        "department": "Emergency OPD",
        "chief_complaint": "Acute respiratory distress and dizziness",
        "symptoms": ["Shortness of Breath"],
        "vitals": {"spo2": 60.0, "heart_rate": 110, "systolic_bp": 115, "diastolic_bp": 75},
    })
    assert e_resp.status_code == 201, e_resp.text
    enc_data = e_resp.json()

    assert enc_data["is_emergency"] is True
    assert enc_data["escalation_level"] == "IMMEDIATE_ESCALATION"
    assert enc_data["status"] == "ESCALATED_EMERGENCY"

    reasons_str = " ".join(enc_data["escalation_reasons"])
    assert "CRITICAL HYPOXIA" in reasons_str
    assert "SENSOR VERIFICATION" in reasons_str or "artifact" in reasons_str.lower() or "probe" in reasons_str.lower()
    assert "recheck" in enc_data["action_required"].lower()
    assert "delaying" in enc_data["action_required"].lower()

    q_resp = client.post("/api/v1/queue", json={
        "patient_code": p_code, "encounter_id": enc_data["encounter_id"], "initial_priority": 1,
    })
    assert q_resp.status_code == 201, q_resp.text
    q_data = q_resp.json()
    assert q_data["is_emergency"] is True
    assert q_data["recommended_priority"] == 1
    assert q_data["clinician_approved_priority"] == 1


def test_critical_hypoxia_ml_inference_pre_screening_override(authenticated_client):
    """Verify emergency screening runs before ML prediction and overrides low acuity."""
    payload = {
        "age": 55, "sex": "M", "arrival_mode": "walk-in",
        "chief_complaint_system": "respiratory", "mental_status_triage": "alert",
        "systolic_bp": 120.0, "diastolic_bp": 80.0, "heart_rate": 75.0,
        "respiratory_rate": 18.0, "temperature_c": 36.8, "spo2": 60.0,
        "gcs_total": 15.0, "pain_score": 1.0, "model_type": "model_b_random_forest",
    }
    resp = authenticated_client.post("/api/v1/models/predict", json=payload)
    assert resp.status_code == 200, resp.text
    res = resp.json()

    assert res["is_emergency"] is True
    assert res["urgency_tier"] == "HIGH"
    assert res["predicted_acuity"] == 1
    factors_str = " ".join(res["contributing_factors"])
    assert "EMERGENCY SAFETY OVERRIDE" in factors_str
    assert "CRITICAL HYPOXIA" in factors_str
    assert "CLINICAL GOVERNANCE" in factors_str


def test_normal_spo2_stable_case(authenticated_client):
    """Verify normal SpO2 (98%) in a routine patient is not flagged as emergency."""
    payload = {
        "age": 30, "sex": "F", "arrival_mode": "walk-in",
        "chief_complaint_system": "general", "mental_status_triage": "alert",
        "systolic_bp": 118.0, "diastolic_bp": 78.0, "heart_rate": 72.0,
        "respiratory_rate": 16.0, "temperature_c": 37.0, "spo2": 98.0,
        "gcs_total": 15.0, "pain_score": 1.0, "model_type": "model_b_random_forest",
    }
    resp = authenticated_client.post("/api/v1/models/predict", json=payload)
    assert resp.status_code == 200, resp.text
    res = resp.json()
    assert res["is_emergency"] is False
    assert res["urgency_tier"] in ["LOW", "MEDIUM"]


def test_normal_spo2_with_red_flag_symptom(authenticated_client):
    """Verify normal SpO2 with acute chest pain is properly escalated."""
    client = authenticated_client
    phone = f"9{uuid.uuid4().int % 1000000000:09d}"
    p_resp = client.post("/api/v1/patients", json={
        "full_name": "Chest Pain Patient", "age": 58, "gender": "Male", "contact": phone,
    })
    assert p_resp.status_code == 201, p_resp.text
    p_code = p_resp.json()["patient_code"]

    e_resp = client.post("/api/v1/encounters", json={
        "patient_code": p_code,
        "chief_complaint": "Crushing retrosternal chest pain radiating to left arm",
        "symptoms": ["Chest Pain"],
        "vitals": {"spo2": 98.0, "heart_rate": 92, "systolic_bp": 140, "diastolic_bp": 90},
    })
    assert e_resp.status_code == 201, e_resp.text
    enc_data = e_resp.json()
    assert enc_data["is_emergency"] is True
    assert enc_data["escalation_level"] == "IMMEDIATE_ESCALATION"
    assert any("RED-FLAG" in r for r in enc_data["escalation_reasons"])


def test_missing_vitals_handling(authenticated_client):
    """Verify omitted vitals are explicitly recorded as missing and not silently defaulted."""
    client = authenticated_client
    phone = f"9{uuid.uuid4().int % 1000000000:09d}"
    p_resp = client.post("/api/v1/patients", json={
        "full_name": "Missing Vitals Patient", "age": 40, "gender": "Female", "contact": phone,
    })
    assert p_resp.status_code == 201, p_resp.text
    p_code = p_resp.json()["patient_code"]

    e_resp = client.post("/api/v1/encounters", json={
        "patient_code": p_code,
        "chief_complaint": "Dermatological rash",
        "symptoms": ["Allergic Reaction"],
        "vitals": {},
    })
    assert e_resp.status_code == 201, e_resp.text
    indicators = e_resp.json()["missingness_indicators"]
    assert indicators["spo2_missing"] is True
    assert indicators["systolic_bp_missing"] is True
    assert indicators["heart_rate_missing"] is True


def test_queue_count_consistency_across_endpoints(authenticated_client):
    """Verify queue counts agree across queue, summary, board, and daily stats endpoints."""
    client = authenticated_client
    phone_new = f"9{uuid.uuid4().int % 1000000000:09d}"
    phone_ret = f"9{uuid.uuid4().int % 1000000000:09d}"

    p1_resp = client.post("/api/v1/patients", json={
        "full_name": "Queue Patient 1", "age": 30, "gender": "Female", "contact": phone_new,
    })
    assert p1_resp.status_code == 201, p1_resp.text
    p1 = p1_resp.json()["patient_code"]

    e1_resp = client.post("/api/v1/encounters", json={
        "patient_code": p1, "chief_complaint": "General visit", "vitals": {"spo2": 98.0},
    })
    assert e1_resp.status_code == 201, e1_resp.text
    e1 = e1_resp.json()["encounter_id"]
    q1_resp = client.post("/api/v1/queue", json={
        "patient_code": p1, "encounter_id": e1, "initial_priority": 3,
    })
    assert q1_resp.status_code == 201, q1_resp.text

    p2_resp = client.post("/api/v1/patients", json={
        "full_name": "Queue Patient 2", "age": 45, "gender": "Male", "contact": phone_ret,
    })
    assert p2_resp.status_code == 201, p2_resp.text
    p2 = p2_resp.json()["patient_code"]

    p2_match_resp = client.post("/api/v1/patients", json={
    "patient_code": p2,  # Explicitly selected existing patient
    "full_name": "Queue Patient 2",
    "age": 45,
    "gender": "Male",
    "contact": phone_ret,
})
    assert p2_match_resp.status_code == 201, p2_match_resp.text
    assert p2 == p2_match_resp.json()["patient_code"]

    e2_resp = client.post("/api/v1/encounters", json={
        "patient_code": p2, "visit_type": "RETURNING",
        "chief_complaint": "Returning visit", "vitals": {"spo2": 97.0},
    })
    assert e2_resp.status_code == 201, e2_resp.text
    e2 = e2_resp.json()["encounter_id"]
    q2_resp = client.post("/api/v1/queue", json={
        "patient_code": p2, "encounter_id": e2, "initial_priority": 3,
    })
    assert q2_resp.status_code == 201, q2_resp.text

    active_queue_resp = client.get("/api/v1/queue")
    assert active_queue_resp.status_code == 200, active_queue_resp.text
    active_queue = active_queue_resp.json()
    waiting_in_queue = sum(1 for q in active_queue if q["queue_status"] == "WAITING")

    summary_resp = client.get("/api/v1/queue/summary")
    assert summary_resp.status_code == 200, summary_resp.text
    waiting_in_summary = summary_resp.json()["total_waiting"]

    board_resp = client.get("/api/v1/announcements/board")
    assert board_resp.status_code == 200, board_resp.text
    waiting_in_board = board_resp.json()["total_waiting"]

    stats_resp = client.get("/api/v1/stats/daily")
    assert stats_resp.status_code == 200, stats_resp.text
    waiting_in_stats = stats_resp.json()["waiting_count"]

    assert waiting_in_queue == waiting_in_summary
    assert waiting_in_summary == waiting_in_board
    assert waiting_in_board == waiting_in_stats


def test_triage_service_priority_calculation():
    """Verify triage_service priority and severity calculations."""
    hypoxic_input = TriageInput(
        age=45, spo2=60.0, heart_rate=75, blood_pressure="120/80",
        temperature=98.6, symptoms=["cough"],
    )
    res_hypoxic = calculate_triage_priority(hypoxic_input)
    assert res_hypoxic.severity == "HIGH"
    assert res_hypoxic.is_emergency is True
    assert res_hypoxic.priority_score >= 90

    stable_input = TriageInput(
        age=30, spo2=98.0, heart_rate=72, blood_pressure="120/80",
        temperature=98.6, symptoms=["mild fatigue"],
    )
    res_stable = calculate_triage_priority(stable_input)
    assert res_stable.severity == "LOW"
    assert res_stable.is_emergency is False
    assert res_stable.priority_score < 45
