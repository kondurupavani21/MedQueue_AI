"""Receptionist authorization tests for queue consultation lifecycle endpoints."""

import uuid


def test_receptionist_cannot_start_or_complete_consultation(
    authenticated_client,
    receptionist_client,
):
    """Receptionists may call patients but cannot perform clinical lifecycle actions."""
    doctor_client = authenticated_client

    phone = f"9{uuid.uuid4().int % 1_000_000_000:09d}"
    patient_response = doctor_client.post(
        "/api/v1/patients",
        json={
            "full_name": "Receptionist Consultation Lifecycle Test",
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
            "chief_complaint": "Synthetic consultation lifecycle authorization test",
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

    call_response = doctor_client.post(f"/api/v1/queue/{entry_id}/call")
    assert call_response.status_code == 200, call_response.text

    receptionist_start = receptionist_client.post(
        f"/api/v1/queue/{entry_id}/start"
    )
    assert receptionist_start.status_code == 403, receptionist_start.text

    # Move the entry into consultation using the authorized Doctor account,
    # then verify the Receptionist cannot complete the clinical workflow.
    doctor_start = doctor_client.post(f"/api/v1/queue/{entry_id}/start")
    assert doctor_start.status_code == 200, doctor_start.text
    assert doctor_start.json()["queue_status"] == "IN_CONSULTATION"

    receptionist_complete = receptionist_client.post(
        f"/api/v1/queue/{entry_id}/complete"
    )
    assert receptionist_complete.status_code == 403, receptionist_complete.text

    # Both denied requests must leave the clinical lifecycle state unchanged.
    queue_response = doctor_client.get("/api/v1/queue")
    assert queue_response.status_code == 200, queue_response.text
    stored_entry = next(
        item for item in queue_response.json()
        if item["entry_id"] == entry_id
    )
    assert stored_entry["queue_status"] == "IN_CONSULTATION"
