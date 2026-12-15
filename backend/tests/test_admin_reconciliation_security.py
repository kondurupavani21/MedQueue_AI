"""Admin authorization regression test for queue/encounter reconciliation."""

import app.services.queue_engine as queue_engine
from app.database.mongodb import get_encounters_col, get_queue_entries_col


def _create_admin_waiting_entry(admin_client):
    """Create a synthetic patient, encounter, and called queue entry as Admin."""
    import uuid

    phone = f"9{uuid.uuid4().int % 1_000_000_000:09d}"
    patient_response = admin_client.post(
        "/api/v1/patients",
        json={
            "full_name": "Admin Reconciliation Authorization Test",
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
            "chief_complaint": "Synthetic reconciliation authorization test",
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
    return encounter_id, entry_id


def test_admin_can_reconcile_pending_encounter_sync(admin_client, monkeypatch):
    """Admin can reconcile a pending queue-to-encounter synchronization."""
    encounter_id, entry_id = _create_admin_waiting_entry(admin_client)

    real_get_encounters_col = queue_engine.get_encounters_col
    real_encounters_col = real_get_encounters_col()

    class FailingEncounterUpdateCollection:
        def find_one(self, *args, **kwargs):
            return real_encounters_col.find_one(*args, **kwargs)

        def update_one(self, *args, **kwargs):
            raise RuntimeError("Injected encounter database write failure")

    monkeypatch.setattr(
        queue_engine,
        "get_encounters_col",
        lambda: FailingEncounterUpdateCollection(),
    )

    start_response = admin_client.post(f"/api/v1/queue/{entry_id}/start")
    assert start_response.status_code == 500, start_response.text

    pending_entry = get_queue_entries_col().find_one({"entry_id": entry_id})
    assert pending_entry["encounter_sync"]["state"] == "PENDING"

    monkeypatch.setattr(queue_engine, "get_encounters_col", real_get_encounters_col)

    reconcile_response = admin_client.post(
        f"/api/v1/queue/{entry_id}/reconcile"
    )
    assert reconcile_response.status_code == 200, reconcile_response.text
    assert reconcile_response.json()["state"] == "SYNCED"

    synced_entry = get_queue_entries_col().find_one({"entry_id": entry_id})
    encounter = get_encounters_col().find_one({"encounter_id": encounter_id})
    assert synced_entry["encounter_sync"]["state"] == "SYNCED"
    assert encounter["status"] == "WITH_DOCTOR"
    assert encounter["last_queue_entry_id"] == entry_id
