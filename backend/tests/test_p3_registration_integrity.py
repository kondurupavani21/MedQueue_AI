"""P3 regression tests for patient and encounter idempotency."""
import pytest


def test_patient_registration_retry_returns_same_patient(authenticated_client):
    payload = {
        "full_name": "P3 Retry Patient",
        "age": 38,
        "gender": "Female",
        "contact": "9000012345",
        "blood_group": "O+",
        "registration_request_id": "p3-patient-retry-0001",
    }

    first = authenticated_client.post("/api/v1/patients", json=payload)
    retry = authenticated_client.post("/api/v1/patients", json=payload)

    assert first.status_code == 201, first.text
    assert retry.status_code == 201, retry.text
    assert first.json()["patient_code"] == retry.json()["patient_code"]


def test_patient_registration_request_id_rejects_different_payload(authenticated_client):
    first = authenticated_client.post(
        "/api/v1/patients",
        json={
            "full_name": "P3 Original Patient",
            "age": 38,
            "gender": "Female",
            "contact": "9000012346",
            "registration_request_id": "p3-patient-conflict-01",
        },
    )
    assert first.status_code == 201, first.text

    conflict = authenticated_client.post(
        "/api/v1/patients",
        json={
            "full_name": "Different Person",
            "age": 29,
            "gender": "Male",
            "contact": "9000012347",
            "registration_request_id": "p3-patient-conflict-01",
        },
    )
    assert conflict.status_code == 400
    assert "already used" in conflict.json()["detail"].lower()


def test_encounter_retry_returns_same_encounter_and_queue_entry(authenticated_client):
    patient = authenticated_client.post(
        "/api/v1/patients",
        json={
            "full_name": "P3 Encounter Retry",
            "age": 44,
            "gender": "Male",
            "contact": "9000012348",
            "registration_request_id": "p3-patient-for-enc-01",
        },
    )
    assert patient.status_code == 201, patient.text
    patient_code = patient.json()["patient_code"]

    encounter_payload = {
        "request_id": "p3-encounter-retry-0001",
        "patient_code": patient_code,
        "visit_type": "NEW",
        "chief_complaint": "Mild cough for two days",
        "symptoms": ["Cough"],
        "vitals": {},
    }
    first_encounter = authenticated_client.post(
        "/api/v1/encounters", json=encounter_payload
    )
    retry_encounter = authenticated_client.post(
        "/api/v1/encounters", json=encounter_payload
    )
    assert first_encounter.status_code == 201, first_encounter.text
    assert retry_encounter.status_code == 201, retry_encounter.text

    encounter_id = first_encounter.json()["encounter_id"]
    assert retry_encounter.json()["encounter_id"] == encounter_id

    queue_payload = {
        "patient_code": patient_code,
        "encounter_id": encounter_id,
        "department": "General Medicine",
        "initial_priority": 3,
    }
    first_queue = authenticated_client.post("/api/v1/queue", json=queue_payload)
    retry_queue = authenticated_client.post("/api/v1/queue", json=queue_payload)
    assert first_queue.status_code == 201, first_queue.text
    assert retry_queue.status_code == 201, retry_queue.text
    assert retry_queue.json()["entry_id"] == first_queue.json()["entry_id"]
    assert retry_queue.json()["token_number"] == first_queue.json()["token_number"]


def test_encounter_cannot_be_enqueued_for_another_patient(authenticated_client):
    p1 = authenticated_client.post(
        "/api/v1/patients",
        json={
            "full_name": "P3 Owner One",
            "age": 31,
            "gender": "Female",
            "contact": "9000012349",
        },
    )
    p2 = authenticated_client.post(
        "/api/v1/patients",
        json={
            "full_name": "P3 Owner Two",
            "age": 32,
            "gender": "Male",
            "contact": "9000012350",
        },
    )
    assert p1.status_code == 201 and p2.status_code == 201

    encounter = authenticated_client.post(
        "/api/v1/encounters",
        json={
            "request_id": "p3-owner-check-enc-01",
            "patient_code": p1.json()["patient_code"],
            "visit_type": "NEW",
            "chief_complaint": "Routine consultation",
            "vitals": {},
        },
    )
    assert encounter.status_code == 201, encounter.text

    response = authenticated_client.post(
        "/api/v1/queue",
        json={
            "patient_code": p2.json()["patient_code"],
            "encounter_id": encounter.json()["encounter_id"],
            "department": "General Medicine",
            "initial_priority": 3,
        },
    )
    assert response.status_code == 404
    assert "does not belong" in response.json()["detail"].lower()
