"""Receptionist authorization regression tests for clinical queue operations."""

import uuid


def test_receptionist_cannot_override_clinical_priority(
    authenticated_client,
    receptionist_client,
):
    """A valid priority override request must be denied to Receptionist users."""
    doctor_client = authenticated_client

    phone = f"9{uuid.uuid4().int % 1_000_000_000:09d}"
    patient_response = doctor_client.post(
        "/api/v1/patients",
        json={
            "full_name": "Receptionist Override Authorization Test",
            "age": 40,
            "gender": "Female",
            "contact": phone,
        },
    )
    assert patient_response.status_code == 201, patient_response.text
    patient_code = patient_response.json()["patient_code"]

    encounter_response = doctor_client.post(
        "/api/v1/encounters",
        json={
            "patient_code": patient_code,
            "chief_complaint": "Synthetic priority override authorization test",
            "vitals": {
                "temperature": 98.6,
                "heart_rate": 75,
                "respiratory_rate": 16,
                "systolic_bp": 120,
                "diastolic_bp": 80,
                "spo2": 98.0,
            },
        },
    )
    assert encounter_response.status_code == 201, encounter_response.text
    encounter_id = encounter_response.json()["encounter_id"]

    enqueue_response = doctor_client.post(
        "/api/v1/queue",
        json={
            "patient_code": patient_code,
            "encounter_id": encounter_id,
            "initial_priority": 3,
        },
    )
    assert enqueue_response.status_code == 201, enqueue_response.text
    entry_id = enqueue_response.json()["entry_id"]

    override_response = receptionist_client.post(
        f"/api/v1/queue/{entry_id}/override",
        json={
            "new_priority": 1,
            "override_reason": "Synthetic authorization test reason",
            "clinical_rationale": "This request must be rejected for receptionist role.",
        },
    )

    assert override_response.status_code == 403, override_response.text
