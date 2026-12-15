"""Automated Integration & Safety Tests for Patients, Encounters, and Emergency Screening."""
import pytest


def test_register_new_patient(authenticated_client):
    """Test registering a brand new patient profile."""
    payload = {
        "full_name": "Ravi Kumar",
        "age": 45,
        "gender": "Male",
        "contact": "9876543210",
        "emergency_contact": "9876543211",
        "blood_group": "B+",
        "preferred_language": "Telugu",
        "accessibility_needs": "None",
    }
    response = authenticated_client.post("/api/v1/patients", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["full_name"] == "Ravi Kumar"
    assert data["patient_code"].startswith("P")
    assert data["patient_code"][1:].isdigit()   
    assert data["total_encounters"] == 0
    assert data["preferred_language"] == "Telugu"


def test_shared_phone_does_not_merge_different_patients(authenticated_client):
    """A shared family phone number must not silently merge patient profiles."""

    base = {
        "age": 52,
        "gender": "Female",
        "contact": "9123456789",
    }

    first = authenticated_client.post(
        "/api/v1/patients",
        json={**base, "full_name": "Sunita Devi"},
    )

    second = authenticated_client.post(
        "/api/v1/patients",
        json={**base, "full_name": "Sunita Devi Updated"},
    )

    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text

    assert first.json()["patient_code"] != second.json()["patient_code"]


def test_create_standard_encounter(authenticated_client):
    """Test creating an encounter for a stable outpatient."""
    # Register patient
    p_resp = authenticated_client.post("/api/v1/patients", json={
        "full_name": "Aarav Sharma",
        "age": 30,
        "gender": "Male",
        "contact": "9988776655",
    })
    p_code = p_resp.json()["patient_code"]

    enc_payload = {
        "patient_code": p_code,
        "department": "General Medicine",
        "visit_type": "NEW",
        "chief_complaint": "Mild seasonal dry cough for 3 days",
        "complaint_category": "Respiratory",
        "symptom_duration": "3 days",
        "symptoms": ["Cough", "Mild Headache"],
        "vitals": {
            "temperature": 98.6,
            "heart_rate": 72,
            "respiratory_rate": 16,
            "systolic_bp": 120,
            "diastolic_bp": 80,
            "spo2": 99.0,
            "blood_sugar": 105.0,
            "pain_score": 1,
        },
        "measurement_source": "TRIAGE_NURSE",
    }

    e_resp = authenticated_client.post("/api/v1/encounters", json=enc_payload)
    assert e_resp.status_code == 201
    data = e_resp.json()
    assert data["encounter_id"].startswith("ENC-")
    assert data["is_emergency"] is False
    assert data["escalation_level"] == "STANDARD"
    assert data["status"] == "WAITING"
    assert data["missingness_indicators"]["spo2_missing"] is False


def test_create_emergency_encounter_hypoxia(authenticated_client):
    """Test that critical SpO2 (<90%) triggers immediate emergency escalation."""
    p_resp = authenticated_client.post("/api/v1/patients", json={
        "full_name": "Lakshmi Narayana",
        "age": 68,
        "gender": "Male",
        "contact": "9555444333",
    })
    p_code = p_resp.json()["patient_code"]

    enc_payload = {
        "patient_code": p_code,
        "department": "Pulmonology",
        "visit_type": "RETURNING",
        "chief_complaint": "Severe breathlessness, unable to speak in full sentences",
        "symptoms": ["Difficulty Breathing", "Fatigue"],
        "vitals": {
            "spo2": 86.0,  # Critical hypoxia threshold < 90%
            "heart_rate": 118,
            "respiratory_rate": 30,
            "systolic_bp": 135,
            "diastolic_bp": 85,
        },
    }

    e_resp = authenticated_client.post("/api/v1/encounters", json=enc_payload)
    assert e_resp.status_code == 201
    data = e_resp.json()
    assert data["is_emergency"] is True
    assert data["escalation_level"] == "IMMEDIATE_ESCALATION"
    assert data["status"] == "ESCALATED_EMERGENCY"
    assert any("CRITICAL HYPOXIA" in r for r in data["escalation_reasons"])
    assert "IMMEDIATE CLINICAL ESCALATION REQUIRED" in data["action_required"]


def test_create_emergency_encounter_hypertensive_crisis(authenticated_client):
    """Test that SBP >= 180 triggers hypertensive crisis emergency alert."""
    p_resp = authenticated_client.post("/api/v1/patients", json={
        "full_name": "Kalyani Rao",
        "age": 59,
        "gender": "Female",
        "contact": "9444333222",
    })
    p_code = p_resp.json()["patient_code"]

    enc_payload = {
        "patient_code": p_code,
        "department": "Cardiology",
        "visit_type": "NEW",
        "chief_complaint": "Pounding occipital headache and blurred vision",
        "symptoms": ["Severe Headache", "High Blood Pressure"],
        "vitals": {
            "systolic_bp": 195,  # Hypertensive crisis >= 180
            "diastolic_bp": 115,  # >= 110
            "heart_rate": 88,
            "spo2": 97.0,
        },
    }

    e_resp = authenticated_client.post("/api/v1/encounters", json=enc_payload)
    assert e_resp.status_code == 201
    data = e_resp.json()
    assert data["is_emergency"] is True
    assert data["escalation_level"] == "IMMEDIATE_ESCALATION"
    assert any("HYPERTENSIVE CRISIS" in r for r in data["escalation_reasons"])


def test_explicit_missingness_representation(authenticated_client):
    """Test that missing vitals are explicitly recorded as missing and not fabricated."""
    p_resp = authenticated_client.post("/api/v1/patients", json={
        "full_name": "Meera Patel",
        "age": 25,
        "gender": "Female",
        "contact": "9333222111",
    })
    p_code = p_resp.json()["patient_code"]

    # Intake where blood pressure and respiratory rate could not be obtained
    enc_payload = {
        "patient_code": p_code,
        "chief_complaint": "Follow-up rash on forearm",
        "symptoms": ["Allergic Reaction"],
        "vitals": {
            "temperature": 98.4,
            "heart_rate": 74,
            "spo2": 99.0,
            # systolic_bp, diastolic_bp, respiratory_rate are omitted
        },
    }

    e_resp = authenticated_client.post("/api/v1/encounters", json=enc_payload)
    assert e_resp.status_code == 201
    data = e_resp.json()
    indicators = data["missingness_indicators"]
    assert indicators["systolic_bp_missing"] is True
    assert indicators["diastolic_bp_missing"] is True
    assert indicators["respiratory_rate_missing"] is True
    assert indicators["temperature_missing"] is False
    assert indicators["heart_rate_missing"] is False
    # Verify vitals dict has None rather than fake numbers
    assert data["vitals"]["systolic_bp"] is None


def test_get_patient_encounters_list(authenticated_client):
    """Test retrieving chronological encounters for a patient."""
    p_resp = authenticated_client.post("/api/v1/patients", json={
        "full_name": "Venkat Raman",
        "age": 42,
        "gender": "Male",
        "contact": "9222111000",
    })
    p_code = p_resp.json()["patient_code"]

    authenticated_client.post("/api/v1/encounters", json={
        "patient_code": p_code,
        "chief_complaint": "Visit 1 fever",
        "symptoms": ["Fever"],
    })
    authenticated_client.post("/api/v1/encounters", json={
        "patient_code": p_code,
        "chief_complaint": "Visit 2 follow up",
        "symptoms": ["Fatigue"],
    })

    list_resp = authenticated_client.get(f"/api/v1/patients/{p_code}/encounters")
    assert list_resp.status_code == 200
    encounters = list_resp.json()
    assert len(encounters) == 2
    assert encounters[0]["patient_code"] == p_code


def test_search_patients(authenticated_client):
    """Test searching patient directory by name or phone."""
    authenticated_client.post("/api/v1/patients", json={
        "full_name": "UniqueSearchableName",
        "age": 35,
        "gender": "Female",
        "contact": "9111000999",
    })

    search_resp = authenticated_client.get("/api/v1/patients?query=UniqueSearchable")
    assert search_resp.status_code == 200
    results = search_resp.json()
    assert len(results) >= 1
    assert any(r["full_name"] == "UniqueSearchableName" for r in results)
@pytest.mark.parametrize(
    "avpu, expected_emergency, expected_level, expected_missing",
    [
        ("ALERT", False, "STANDARD", False),
        ("UNRESPONSIVE", True, "IMMEDIATE_ESCALATION", False),
        (None, False, "STANDARD", True),
    ],
)
def test_avpu_encounter_creation_and_history_persistence(
    authenticated_client,
    avpu,
    expected_emergency,
    expected_level,
    expected_missing,
):
    """Verify AVPU is screened, stored, and returned in encounter history."""
    patient_resp = authenticated_client.post(
        "/api/v1/patients",
        json={
            "full_name": "AVPU Integration Test",
            "age": 35,
            "gender": "Male",
            "contact": "9000001234",
        },
    )
    assert patient_resp.status_code == 201
    patient_code = patient_resp.json()["patient_code"]

    encounter_payload = {
        "patient_code": patient_code,
        "department": "General Medicine",
        "visit_type": "NEW",
        "chief_complaint": "Routine assessment",
        "symptoms": [],
        "vitals": {},
        "avpu": avpu,
    }

    create_resp = authenticated_client.post(
        "/api/v1/encounters",
        json=encounter_payload,
    )

    assert create_resp.status_code == 201
    created = create_resp.json()

    assert created["avpu"] == avpu
    assert created["is_emergency"] is expected_emergency
    assert created["escalation_level"] == expected_level
    assert created["missingness_indicators"]["avpu_missing"] is expected_missing

    history_resp = authenticated_client.get(
        f"/api/v1/patients/{patient_code}/encounters"
    )

    assert history_resp.status_code == 200
    history = history_resp.json()

    assert len(history) == 1
    assert history[0]["encounter_id"] == created["encounter_id"]
    assert history[0]["avpu"] == avpu


# =============================================================================
# PHASE 1 SECURITY: STAFF CONCERNS AND ENCOUNTER ROLE PERMISSIONS
# =============================================================================

def _register_patient(client, name="Security Test Patient", contact="9000012345"):
    response = client.post(
        "/api/v1/patients",
        json={
            "full_name": name,
            "age": 34,
            "gender": "Other",
            "contact": contact,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["patient_code"]


def _routine_encounter_payload(patient_code):
    return {
        "patient_code": patient_code,
        "department": "General Medicine",
        "visit_type": "NEW",
        "chief_complaint": "Mild headache since yesterday",
        "symptoms": ["Mild Headache"],
        "vitals": {
            "temperature": 98.4,
            "heart_rate": 76,
            "respiratory_rate": 16,
            "systolic_bp": 118,
            "diastolic_bp": 78,
            "spo2": 98.0,
            "pain_score": 2,
        },
    }


def test_receptionist_cannot_create_routine_encounter(receptionist_client):
    """Receptionists must submit a staff concern to create an encounter."""
    patient_code = _register_patient(
        receptionist_client,
        name="Receptionist Routine Restriction",
        contact="9000012401",
    )
    response = receptionist_client.post(
        "/api/v1/encounters",
        json=_routine_encounter_payload(patient_code),
    )
    assert response.status_code == 403


def test_receptionist_can_create_encounter_with_staff_concern(receptionist_client):
    """A receptionist concern is persisted separately from clinical emergency screening."""
    from app.database.mongodb import get_encounters_col, get_audit_events_col

    patient_code = _register_patient(
        receptionist_client,
        name="Receptionist Escalation Patient",
        contact="9000012402",
    )
    payload = _routine_encounter_payload(patient_code)
    payload["staff_escalation"] = {
        "concern_type": "URGENT_REVIEW",
        "reason": "Patient appears unusually weak and requests prompt clinical assessment.",
    }

    response = receptionist_client.post("/api/v1/encounters", json=payload)
    assert response.status_code == 201, response.text
    data = response.json()

    # Staff concern must not itself set the clinical emergency classification.
    assert data["is_emergency"] is False
    assert data["escalation_level"] == "STANDARD"
    assert data["status"] == "WAITING"

    concern = data["staff_escalation"]
    assert concern["concern_type"] == "URGENT_REVIEW"
    assert concern["reason"] == payload["staff_escalation"]["reason"]
    assert concern["submitted_by_user_id"] == "USR-REC-001"
    assert concern["submitted_by_role"] == "Receptionist"
    assert concern["submitted_at"]
    assert concern["review_status"] == "PENDING"
    assert concern["reviewed_by_user_id"] is None
    assert concern["reviewed_at"] is None

    stored = get_encounters_col().find_one(
        {"encounter_id": data["encounter_id"]}
    )
    assert stored is not None
    assert stored["created_by_user_id"] == "USR-REC-001"
    assert stored["created_by_role"] == "Receptionist"
    assert stored["staff_escalation"]["review_status"] == "PENDING"

    audit = get_audit_events_col().find_one(
        {
            "action": "STAFF_ESCALATION_RAISED",
            "resource_id": data["encounter_id"],
        }
    )
    assert audit is not None
    assert audit["user_id"] == "USR-REC-001"
    assert audit["user_role"] == "Receptionist"


def test_receptionist_cannot_retrieve_full_encounter(receptionist_client, authenticated_client):
    """Receptionists may raise concerns but cannot read full clinical encounter details."""
    patient_code = _register_patient(
        authenticated_client,
        name="Encounter Read Restriction",
        contact="9000012403",
    )
    created = authenticated_client.post(
        "/api/v1/encounters",
        json=_routine_encounter_payload(patient_code),
    )
    assert created.status_code == 201, created.text

    response = receptionist_client.get(
        f"/api/v1/encounters/{created.json()['encounter_id']}"
    )
    assert response.status_code == 403


def test_receptionist_cannot_submit_consultation(receptionist_client, authenticated_client):
    """Receptionists cannot submit clinician consultation documentation."""
    patient_code = _register_patient(
        authenticated_client,
        name="Consultation Role Restriction",
        contact="9000012404",
    )
    created = authenticated_client.post(
        "/api/v1/encounters",
        json=_routine_encounter_payload(patient_code),
    )
    assert created.status_code == 201, created.text

    response = receptionist_client.post(
        f"/api/v1/encounters/{created.json()['encounter_id']}/consultation",
        json={
            "queue_entry_id": "QUEUE-ROLE-CHECK",
            "doctor_name": "Spoofed Doctor Name",
            "diagnosis": "Test diagnosis",
            "prescription": [],
            "doctor_notes": "Role check should reject before service invocation.",
        },
    )
    assert response.status_code == 403


def test_admin_can_create_and_retrieve_encounter(admin_client):
    """Admin retains the agreed clinical encounter create/read permissions."""
    patient_code = _register_patient(
        admin_client,
        name="Admin Encounter Access",
        contact="9000012405",
    )
    created = admin_client.post(
        "/api/v1/encounters",
        json=_routine_encounter_payload(patient_code),
    )
    assert created.status_code == 201, created.text

    encounter_id = created.json()["encounter_id"]
    retrieved = admin_client.get(f"/api/v1/encounters/{encounter_id}")
    assert retrieved.status_code == 200, retrieved.text
    assert retrieved.json()["encounter_id"] == encounter_id


def test_doctor_can_submit_staff_concern(authenticated_client):
    """Doctors may also raise a separately recorded staff concern."""
    patient_code = _register_patient(
        authenticated_client,
        name="Doctor Concern Submission",
        contact="9000012406",
    )
    payload = _routine_encounter_payload(patient_code)
    payload["staff_escalation"] = {
        "concern_type": "POSSIBLE_EMERGENCY",
        "reason": "Patient reports a sudden concerning change requiring prompt assessment.",
    }

    response = authenticated_client.post("/api/v1/encounters", json=payload)
    assert response.status_code == 201, response.text
    concern = response.json()["staff_escalation"]
    assert concern["submitted_by_user_id"] == "USR-DOC-001"
    assert concern["submitted_by_role"] == "Doctor"
    assert concern["review_status"] == "PENDING"


def test_explicit_patient_code_reuses_only_matching_profile(authenticated_client):
    original = authenticated_client.post(
        "/api/v1/patients",
        json={
            "full_name": "Explicit Returning Patient",
            "age": 41,
            "gender": "Female",
            "contact": "9000099002",
            "registration_request_id": "explicit-patient-original-01",
        },
    )
    assert original.status_code == 201, original.text
    code = original.json()["patient_code"]

    selected = authenticated_client.post(
        "/api/v1/patients",
        json={
            "patient_code": code,
            "full_name": "Explicit Returning Patient",
            "age": 41,
            "gender": "Female",
            "contact": "9000099002",
        },
    )
    assert selected.status_code == 201, selected.text
    assert selected.json()["patient_code"] == code


def test_explicit_patient_code_rejects_demographic_mismatch(authenticated_client):
    original = authenticated_client.post(
        "/api/v1/patients",
        json={
            "full_name": "Correct Patient Name",
            "age": 41,
            "gender": "Female",
            "contact": "9000099003",
            "registration_request_id": "explicit-patient-original-02",
        },
    )
    assert original.status_code == 201, original.text
    code = original.json()["patient_code"]

    mismatch = authenticated_client.post(
        "/api/v1/patients",
        json={
            "patient_code": code,
            "full_name": "Different Person",
            "age": 41,
            "gender": "Female",
            "contact": "9000099003",
        },
    )
    assert mismatch.status_code == 400, mismatch.text


def test_search_patients_by_canonical_patient_code(authenticated_client):
    """The registration search supports the permanent patient-code key."""
    created = authenticated_client.post(
        "/api/v1/patients",
        json={
            "full_name": "Canonical Code Search Patient",
            "age": 29,
            "gender": "Other",
            "contact": "9000099911",
        },
    )
    assert created.status_code == 201, created.text
    patient_code = created.json()["patient_code"]

    response = authenticated_client.get(
        f"/api/v1/patients?query={patient_code}"
    )
    assert response.status_code == 200, response.text
    assert any(item["patient_code"] == patient_code for item in response.json())


def test_search_patients_treats_regex_symbols_as_literal(authenticated_client):
    """Search input containing regex metacharacters must not become a regex program."""
    created = authenticated_client.post(
        "/api/v1/patients",
        json={
            "full_name": "Patient (A+B) Search",
            "age": 31,
            "gender": "Other",
            "contact": "9000099922",
        },
    )
    assert created.status_code == 201, created.text

    response = authenticated_client.get(
        "/api/v1/patients?query=%28A%2BB%29"
    )
    assert response.status_code == 200, response.text
    assert any(item["full_name"] == "Patient (A+B) Search" for item in response.json())
