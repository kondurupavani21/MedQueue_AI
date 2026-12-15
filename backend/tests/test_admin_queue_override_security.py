"""Admin authorization regression test for clinical queue priority overrides."""

import uuid


def test_admin_can_override_clinical_priority(authenticated_client, admin_client):
    """An Admin user with clinical permissions can submit a valid priority override."""
    doctor_client = authenticated_client

    phone = f"9{uuid.uuid4().int % 1_000_000_000:09d}"
    patient_response = doctor_client.post(
        "/api/v1/patients",
        json={
            "full_name": "Admin Override Authorization Test",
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
            "chief_complaint": "Synthetic Admin priority override authorization test",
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

    override_response = admin_client.post(
        f"/api/v1/queue/{entry_id}/override",
        json={
            "new_priority": 2,
            "override_reason": "Synthetic Admin authorization test reason",
            "clinical_rationale": "Synthetic test only; verifies role authorization.",
        },
    )

    assert override_response.status_code == 200, override_response.text
    response_data = override_response.json()
    assert response_data["entry_id"] == entry_id
    assert response_data["is_overridden"] is True
