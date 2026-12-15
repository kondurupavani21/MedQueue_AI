"""Focused regression tests for recoverable consultation completion."""

import uuid

import pytest

from app.database.mongodb import (
    get_audit_events_col,
    get_encounters_col,
    get_queue_entries_col,
)


def _create_consultation_ready_visit(client, name="Consultation Recovery Patient"):
    """Create a patient, encounter, queue entry, call it, and start consultation."""
    phone = f"9{uuid.uuid4().int % 1000000000:09d}"
    patient_resp = client.post(
        "/api/v1/patients",
        json={
            "full_name": name,
            "age": 42,
            "gender": "Other",
            "contact": phone,
        },
    )
    assert patient_resp.status_code == 201, patient_resp.text
    patient_code = patient_resp.json()["patient_code"]

    encounter_resp = client.post(
        "/api/v1/encounters",
        json={
            "patient_code": patient_code,
            "department": "General Medicine",
            "chief_complaint": "Consultation recovery test",
            "vitals": {
                "temperature": 98.4,
                "heart_rate": 76,
                "respiratory_rate": 16,
                "systolic_bp": 118,
                "diastolic_bp": 78,
                "spo2": 98.0,
            },
        },
    )
    assert encounter_resp.status_code == 201, encounter_resp.text
    encounter_id = encounter_resp.json()["encounter_id"]

    enqueue_resp = client.post(
        "/api/v1/queue",
        json={
            "patient_code": patient_code,
            "encounter_id": encounter_id,
            "initial_priority": 3,
        },
    )
    assert enqueue_resp.status_code == 201, enqueue_resp.text
    entry_id = enqueue_resp.json()["entry_id"]

    call_resp = client.post(f"/api/v1/queue/{entry_id}/call")
    assert call_resp.status_code == 200, call_resp.text

    start_resp = client.post(f"/api/v1/queue/{entry_id}/start")
    assert start_resp.status_code == 200, start_resp.text

    return patient_code, encounter_id, entry_id


def _consultation_payload(entry_id):
    return {
        "queue_entry_id": entry_id,
        "doctor_name": "Browser-Supplied Spoofed Name",
        "diagnosis": "Acute upper respiratory tract infection",
        "prescription": [
            {
                "medicine": "Example medicine",
                "dosage": "As clinically prescribed",
                "frequency": "As directed",
                "duration": "As directed",
                "instructions": "Test data only",
            }
        ],
        "doctor_notes": "Consultation recovery integration test.",
        "follow_up_date": "2026-12-20",
    }


def _submit(client, encounter_id, entry_id):
    return client.post(
        f"/api/v1/encounters/{encounter_id}/consultation",
        json=_consultation_payload(entry_id),
    )


def test_consultation_success_completes_exact_queue_and_encounter(authenticated_client):
    """Successful submission persists documentation and completes linked records."""
    client = authenticated_client
    _patient_code, encounter_id, entry_id = _create_consultation_ready_visit(
        client, "Successful Consultation Patient"
    )

    response = _submit(client, encounter_id, entry_id)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "COMPLETED"

    queue_entry = get_queue_entries_col().find_one({"entry_id": entry_id})
    encounter = get_encounters_col().find_one({"encounter_id": encounter_id})
    audit = get_audit_events_col().find_one(
        {"audit_id": f"AUD-CONSULT-{entry_id}"}
    )

    assert queue_entry["queue_status"] == "COMPLETED"
    assert encounter["status"] == "COMPLETED"
    assert encounter["consultation_completion"]["state"] == "COMPLETED"
    assert encounter["consultation"]["queue_entry_id"] == entry_id
    assert encounter["consultation"]["diagnosis"] == _consultation_payload(entry_id)["diagnosis"]
    assert encounter["consultation"]["doctor_name"] != "Browser-Supplied Spoofed Name"
    assert audit is not None
    assert audit["user_id"] == "USR-DOC-001"


def test_first_consultation_write_failure_leaves_no_partial_documentation(
    authenticated_client, monkeypatch
):
    """If the initial documentation write fails, no partial consultation is stored."""
    import app.services.patient_encounter_service as service

    client = authenticated_client
    _patient_code, encounter_id, entry_id = _create_consultation_ready_visit(
        client, "First Consultation Write Failure"
    )
    real_get_encounters_col = service.get_encounters_col
    real_collection = real_get_encounters_col()

    class FailingFirstWriteCollection:
        def find_one(self, *args, **kwargs):
            return real_collection.find_one(*args, **kwargs)

        def update_one(self, *args, **kwargs):
            raise RuntimeError("Injected first consultation write failure")

    monkeypatch.setattr(
        service, "get_encounters_col", lambda: FailingFirstWriteCollection()
    )
    failed = _submit(client, encounter_id, entry_id)
    assert failed.status_code == 503, failed.text

    encounter = real_collection.find_one({"encounter_id": encounter_id})
    queue_entry = get_queue_entries_col().find_one({"entry_id": entry_id})
    assert "consultation" not in encounter
    assert "consultation_completion" not in encounter
    assert queue_entry["queue_status"] == "IN_CONSULTATION"

    monkeypatch.setattr(service, "get_encounters_col", real_get_encounters_col)
    retried = _submit(client, encounter_id, entry_id)
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "COMPLETED"


def test_second_consultation_write_failure_resumes_pending_submission(
    authenticated_client, monkeypatch
):
    """If queue completion fails, an identical retry resumes the pending submission."""
    import app.services.patient_encounter_service as service

    client = authenticated_client
    _patient_code, encounter_id, entry_id = _create_consultation_ready_visit(
        client, "Second Consultation Write Failure"
    )
    real_get_queue_col = service.get_queue_entries_col
    real_queue_col = real_get_queue_col()

    class FailingQueueUpdateCollection:
        def find_one(self, *args, **kwargs):
            return real_queue_col.find_one(*args, **kwargs)

        def update_one(self, *args, **kwargs):
            raise RuntimeError("Injected queue completion failure")

    monkeypatch.setattr(
        service, "get_queue_entries_col", lambda: FailingQueueUpdateCollection()
    )
    failed = _submit(client, encounter_id, entry_id)
    assert failed.status_code == 503, failed.text

    encounter = get_encounters_col().find_one({"encounter_id": encounter_id})
    queue_entry = real_queue_col.find_one({"entry_id": entry_id})
    assert encounter["consultation_completion"]["state"] == "PENDING"
    assert encounter["consultation"]["queue_entry_id"] == entry_id
    assert queue_entry["queue_status"] == "IN_CONSULTATION"

    monkeypatch.setattr(service, "get_queue_entries_col", real_get_queue_col)
    retried = _submit(client, encounter_id, entry_id)
    assert retried.status_code == 200, retried.text
    assert get_encounters_col().find_one(
        {"encounter_id": encounter_id}
    )["consultation_completion"]["state"] == "COMPLETED"
    assert real_queue_col.find_one({"entry_id": entry_id})["queue_status"] == "COMPLETED"


def test_third_consultation_write_failure_resumes_encounter_finalization(
    authenticated_client, monkeypatch
):
    """If final encounter finalization fails, retry completes only the pending final step."""
    import app.services.patient_encounter_service as service

    client = authenticated_client
    _patient_code, encounter_id, entry_id = _create_consultation_ready_visit(
        client, "Third Consultation Write Failure"
    )
    real_get_encounters_col = service.get_encounters_col
    real_collection = real_get_encounters_col()
    original_update_one = real_collection.update_one
    calls = {"count": 0}

    class FailFinalizationOnceCollection:
        def find_one(self, *args, **kwargs):
            return real_collection.find_one(*args, **kwargs)

        def update_one(self, *args, **kwargs):
            calls["count"] += 1
            if calls["count"] == 2:
                raise RuntimeError("Injected finalization failure")
            return original_update_one(*args, **kwargs)

    monkeypatch.setattr(
        service, "get_encounters_col", lambda: FailFinalizationOnceCollection()
    )
    failed = _submit(client, encounter_id, entry_id)
    assert failed.status_code == 503, failed.text

    pending_encounter = real_collection.find_one({"encounter_id": encounter_id})
    completed_queue = get_queue_entries_col().find_one({"entry_id": entry_id})
    assert pending_encounter["consultation_completion"]["state"] == "PENDING"
    assert pending_encounter["status"] == "WITH_DOCTOR"
    assert completed_queue["queue_status"] == "COMPLETED"

    monkeypatch.setattr(service, "get_encounters_col", real_get_encounters_col)
    retried = _submit(client, encounter_id, entry_id)
    assert retried.status_code == 200, retried.text
    final_encounter = real_collection.find_one({"encounter_id": encounter_id})
    assert final_encounter["consultation_completion"]["state"] == "COMPLETED"
    assert final_encounter["status"] == "COMPLETED"


def test_completed_retry_repairs_missing_consultation_audit(
    authenticated_client, monkeypatch
):
    """An identical retry must repair an audit write lost after durable completion."""
    import app.services.patient_encounter_service as service

    client = authenticated_client
    _patient_code, encounter_id, entry_id = _create_consultation_ready_visit(
        client, "Consultation Audit Recovery"
    )
    real_get_audits_col = service.get_audit_events_col
    real_audits_col = real_get_audits_col()

    class FailingAuditCollection:
        def update_one(self, *args, **kwargs):
            raise RuntimeError("Injected consultation audit write failure")

    monkeypatch.setattr(
        service, "get_audit_events_col", lambda: FailingAuditCollection()
    )
    failed = _submit(client, encounter_id, entry_id)
    assert failed.status_code == 503, failed.text

    encounter = get_encounters_col().find_one({"encounter_id": encounter_id})
    queue_entry = get_queue_entries_col().find_one({"entry_id": entry_id})
    assert encounter["status"] == "COMPLETED"
    assert queue_entry["queue_status"] == "COMPLETED"
    assert real_audits_col.find_one({"audit_id": f"AUD-CONSULT-{entry_id}"}) is None

    monkeypatch.setattr(service, "get_audit_events_col", real_get_audits_col)
    retried = _submit(client, encounter_id, entry_id)
    assert retried.status_code == 200, retried.text

    audit = real_audits_col.find_one({"audit_id": f"AUD-CONSULT-{entry_id}"})
    assert audit is not None
    assert audit["user_id"] == "USR-DOC-001"
    assert audit["user_role"] == "Doctor"


def test_finalization_does_not_overwrite_independent_encounter_status(
    authenticated_client, monkeypatch
):
    """Finalization must refuse to overwrite a concurrent independent status change."""
    import app.services.patient_encounter_service as service

    client = authenticated_client
    _patient_code, encounter_id, entry_id = _create_consultation_ready_visit(
        client, "Consultation Status Conflict"
    )
    real_get_encounters_col = service.get_encounters_col
    real_collection = real_get_encounters_col()
    original_update_one = real_collection.update_one
    calls = {"count": 0}

    class ConcurrentStatusChangeCollection:
        def find_one(self, *args, **kwargs):
            return real_collection.find_one(*args, **kwargs)

        def update_one(self, filter_doc, update_doc, *args, **kwargs):
            calls["count"] += 1
            if calls["count"] == 2:
                original_update_one(
                    {"encounter_id": encounter_id, "status": "WITH_DOCTOR"},
                    {"$set": {"status": "CANCELLED"}},
                )
            return original_update_one(filter_doc, update_doc, *args, **kwargs)

    monkeypatch.setattr(
        service, "get_encounters_col", lambda: ConcurrentStatusChangeCollection()
    )
    response = _submit(client, encounter_id, entry_id)

    assert response.status_code == 503, response.text
    encounter = real_collection.find_one({"encounter_id": encounter_id})
    queue_entry = get_queue_entries_col().find_one({"entry_id": entry_id})
    assert encounter["status"] == "CANCELLED"
    assert encounter["consultation_completion"]["state"] == "PENDING"
    assert queue_entry["queue_status"] == "COMPLETED"


def test_consultation_audit_records_authenticated_user_role(authenticated_client):
    """Consultation audit must retain authenticated actor ID and role."""
    client = authenticated_client
    _patient_code, encounter_id, entry_id = _create_consultation_ready_visit(
        client, "Consultation Audit Actor"
    )

    response = _submit(client, encounter_id, entry_id)
    assert response.status_code == 200, response.text

    audit = get_audit_events_col().find_one(
        {"audit_id": f"AUD-CONSULT-{entry_id}"}
    )
    assert audit is not None
    assert audit["user_id"] == "USR-DOC-001"
    assert audit["user_role"] == "Doctor"
