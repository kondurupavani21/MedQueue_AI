"""Admin authorization regression test for consultation submission."""

import uuid


def test_admin_can_submit_consultation(admin_client):
    """Admin can complete the authenticated clinical consultation workflow."""
    phone = f"9{uuid.uuid4().int % 1_000_000_000:09d}"

    patient_response = admin_client.post(
        "/api/v1/patients",
        json={
            "full_name": "Admin Consultation Authorization Test",
            "age": 40,
            "gender": "Female",
            "contact": phone,
        },
    )
    assert patient_response.status_code == 201, patient_response.text
    patient_code = patient_response.json()["patient_code"]

    encounter_response = admin_client.post(
        "/api/v1/encounters",
        json={
            "patient_code": patient_code,
            "chief_complaint": "Synthetic Admin consultation authorization test",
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

    enqueue_response = admin_client.post(
        "/api/v1/queue",
        json={
            "patient_code": patient_code,
            "encounter_id": encounter_id,
            "initial_priority": 3,
        },
    )
    assert enqueue_response.status_code == 201, enqueue_response.text
    entry_id = enqueue_response.json()["entry_id"]

    call_response = admin_client.post(f"/api/v1/queue/{entry_id}/call")
    assert call_response.status_code == 200, call_response.text

    start_response = admin_client.post(f"/api/v1/queue/{entry_id}/start")
    assert start_response.status_code == 200, start_response.text

    consultation_response = admin_client.post(
        f"/api/v1/encounters/{encounter_id}/consultation",
        json={
            "queue_entry_id": entry_id,
            "doctor_name": "Spoofed Doctor Name",
            "diagnosis": "Synthetic Admin authorization test diagnosis",
            "prescription": [],
            "doctor_notes": "Synthetic test only; verifies Admin authorization.",
        },
    )

    assert consultation_response.status_code == 200, consultation_response.text
    result = consultation_response.json()
    assert result["encounter_id"] == encounter_id
    assert result["status"] == "COMPLETED"
