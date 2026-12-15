"""Integration tests for Queue Management Engine, Scheduling Policies, and Doctor Overrides."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

import pytest

from app.services.auth_service import seed_default_accounts


@pytest.fixture(autouse=True)
def setup_accounts():
    """Ensure the default staff accounts exist for the authentication fixtures."""
    seed_default_accounts()


def create_patient_and_encounter(client, name: str, priority_hint: int = 3, is_emergency: bool = False) -> tuple:
    """Create a test patient and encounter using an authenticated staff client."""
    phone = f"9{uuid.uuid4().int % 1000000000:09d}"
    p_resp = client.post(
        "/api/v1/patients",
        json={
            "full_name": name,
            "age": 40,
            "gender": "Female",
            "contact": phone,
        },
    )
    assert p_resp.status_code == 201, p_resp.text
    p_code = p_resp.json()["patient_code"]

    vitals = {
        "temperature": 98.6,
        "heart_rate": 75,
        "systolic_bp": 120,
        "diastolic_bp": 80,
        "spo2": 85.0 if is_emergency else 98.0,
    }

    e_resp = client.post(
        "/api/v1/encounters",
        json={
            "patient_code": p_code,
            "chief_complaint": "Acute emergency check" if is_emergency else "General checkup",
            "vitals": vitals,
        },
    )
    assert e_resp.status_code == 201, e_resp.text
    e_id = e_resp.json()["encounter_id"]
    return p_code, e_id


def test_enqueue_and_token_generation(authenticated_client):
    """Verify enqueuing generates sequential tokens and initial WAITING status."""
    client = authenticated_client
    p_code, e_id = create_patient_and_encounter(client, "Test Patient One", priority_hint=3)

    resp = client.post(
        "/api/v1/queue",
        json={"patient_code": p_code, "encounter_id": e_id, "initial_priority": 3},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["token_number"] >= 1
    assert data["queue_status"] == "WAITING"
    assert data["patient_code"] == p_code


def test_daily_tokens_are_sequential_for_new_queue_entries(authenticated_client):
    """New queue entries receive consecutive token numbers for the same day."""
    client = authenticated_client

    patient_one, encounter_one = create_patient_and_encounter(
        client, "Sequential Token Patient One"
    )
    first_resp = client.post(
        "/api/v1/queue",
        json={
            "patient_code": patient_one,
            "encounter_id": encounter_one,
            "initial_priority": 3,
        },
    )
    assert first_resp.status_code == 201, first_resp.text

    patient_two, encounter_two = create_patient_and_encounter(
        client, "Sequential Token Patient Two"
    )
    second_resp = client.post(
        "/api/v1/queue",
        json={
            "patient_code": patient_two,
            "encounter_id": encounter_two,
            "initial_priority": 3,
        },
    )
    assert second_resp.status_code == 201, second_resp.text

    first = first_resp.json()
    second = second_resp.json()

    assert second["token_number"] == first["token_number"] + 1

    today_prefix = datetime.now().strftime("%Y%m%d")
    assert first["entry_id"].startswith(f"Q-{today_prefix}-")
    assert second["entry_id"].startswith(f"Q-{today_prefix}-")
    assert first["entry_id"] != second["entry_id"]


def test_enqueue_rejects_encounter_belonging_to_another_patient(authenticated_client):
    """An encounter must belong to the patient code supplied for queue entry creation."""
    client = authenticated_client
    patient_a_code, _patient_a_encounter = create_patient_and_encounter(
        client, "Queue Ownership Patient A"
    )
    patient_b_code, patient_b_encounter = create_patient_and_encounter(
        client, "Queue Ownership Patient B"
    )

    before_resp = client.get("/api/v1/queue")
    assert before_resp.status_code == 200, before_resp.text
    before_entry_ids = {item["entry_id"] for item in before_resp.json()}

    resp = client.post(
        "/api/v1/queue",
        json={
            "patient_code": patient_a_code,
            "encounter_id": patient_b_encounter,
            "initial_priority": 3,
        },
    )

    # The router currently maps service ValueError to HTTP 404.
    assert resp.status_code == 404, resp.text
    assert "does not belong" in resp.json()["detail"].lower()

    after_resp = client.get("/api/v1/queue")
    assert after_resp.status_code == 200, after_resp.text
    after_entries = after_resp.json()
    after_entry_ids = {item["entry_id"] for item in after_entries}

    # No queue entry was created by the invalid patient/encounter pairing.
    assert after_entry_ids == before_entry_ids
    assert not any(
        item["patient_code"] == patient_a_code
        and item["encounter_id"] == patient_b_encounter
        for item in after_entries
    )
    assert patient_a_code != patient_b_code


def test_queue_policies_ordering(authenticated_client):
    """Compare FCFS, Conventional Priority, and Dynamic Hybrid queue ordering."""
    client = authenticated_client

    # Create Low Urgency patient (Level 5) first.
    p1, e1 = create_patient_and_encounter(client, "Low Urgency Patient", priority_hint=5)
    r1 = client.post(
        "/api/v1/queue",
        json={"patient_code": p1, "encounter_id": e1, "initial_priority": 5},
    )
    assert r1.status_code == 201, r1.text

    # Create Urgent patient (Level 2) second.
    p2, e2 = create_patient_and_encounter(client, "Urgent Patient", priority_hint=2)
    r2 = client.post(
        "/api/v1/queue",
        json={"patient_code": p2, "encounter_id": e2, "initial_priority": 2},
    )
    assert r2.status_code == 201, r2.text

    # Under Conventional Priority, Level 2 must precede Level 5.
    conv_resp = client.get("/api/v1/queue?policy=CONVENTIONAL_PRIORITY")
    assert conv_resp.status_code == 200, conv_resp.text
    conv_queue = conv_resp.json()
    level2_pos = next(q["current_position"] for q in conv_queue if q["patient_code"] == p2)
    level5_pos = next(q["current_position"] for q in conv_queue if q["patient_code"] == p1)
    assert level2_pos < level5_pos

    # Under FCFS, arrival order dictates service (Level 5 arrived first).
    fcfs_resp = client.get("/api/v1/queue?policy=FCFS")
    assert fcfs_resp.status_code == 200, fcfs_resp.text
    fcfs_queue = fcfs_resp.json()
    p1_fcfs_pos = next(q["current_position"] for q in fcfs_queue if q["patient_code"] == p1)
    p2_fcfs_pos = next(q["current_position"] for q in fcfs_queue if q["patient_code"] == p2)
    assert p1_fcfs_pos < p2_fcfs_pos


def test_emergency_bypass_across_all_policies(authenticated_client):
    """Verify clinical emergency case always jumps to position 1 across all policies."""
    client = authenticated_client
    p_stable, e_stable = create_patient_and_encounter(client, "Stable Patient", priority_hint=3)
    stable_resp = client.post(
        "/api/v1/queue",
        json={"patient_code": p_stable, "encounter_id": e_stable, "initial_priority": 3},
    )
    assert stable_resp.status_code == 201, stable_resp.text

    p_emerg, e_emerg = create_patient_and_encounter(
        client, "Critical Emergency Patient", is_emergency=True
    )
    emergency_resp = client.post(
        "/api/v1/queue",
        json={"patient_code": p_emerg, "encounter_id": e_emerg, "initial_priority": 1},
    )
    assert emergency_resp.status_code == 201, emergency_resp.text

    for policy in ["FCFS", "CONVENTIONAL_PRIORITY", "DYNAMIC_HYBRID"]:
        q_resp = client.get(f"/api/v1/queue?policy={policy}")
        assert q_resp.status_code == 200, q_resp.text
        q = q_resp.json()
        emerg_item = next(item for item in q if item["patient_code"] == p_emerg)
        assert emerg_item["is_emergency"] is True
        assert emerg_item["current_position"] == 1


def test_doctor_override_and_consultation_lifecycle(authenticated_client):
    """Test doctor override of priority and consultation state progression."""
    client = authenticated_client
    p_code, e_id = create_patient_and_encounter(client, "Patient for Override", priority_hint=4)
    enq_resp = client.post(
        "/api/v1/queue",
        json={"patient_code": p_code, "encounter_id": e_id, "initial_priority": 4},
    )
    assert enq_resp.status_code == 201, enq_resp.text
    entry_id = enq_resp.json()["entry_id"]

    # 1. Doctor overrides priority from Level 4 to Level 2.
    override_resp = client.post(
        f"/api/v1/queue/{entry_id}/override",
        json={
            "new_priority": 2,
            "override_reason": "Patient exhibiting clinical signs of chest pain and acute distress.",
            "clinical_rationale": "Elevated risk profile upon physical observation.",
        },
    )
    assert override_resp.status_code == 200, override_resp.text
    ov_data = override_resp.json()
    assert ov_data["clinician_approved_priority"] == 2
    assert ov_data["is_overridden"] is True

    # Capture the original encounter clinical data.
    encounter_before = client.get(f"/api/v1/encounters/{e_id}")
    assert encounter_before.status_code == 200, encounter_before.text

    # 2. Call patient.
    call_resp = client.post(f"/api/v1/queue/{entry_id}/call?room_number=Room-2")
    assert call_resp.status_code == 200, call_resp.text
    assert call_resp.json()["queue_status"] == "CALLED"
    assert call_resp.json()["assigned_room"] == "Room-2"

    # 3. Start consultation.
    start_resp = client.post(f"/api/v1/queue/{entry_id}/start")
    assert start_resp.status_code == 200, start_resp.text
    assert start_resp.json()["queue_status"] == "IN_CONSULTATION"

    # 4. Complete consultation.
    comp_resp = client.post(f"/api/v1/queue/{entry_id}/complete")
    assert comp_resp.status_code == 200, comp_resp.text
    assert comp_resp.json()["queue_status"] == "COMPLETED"


def test_dynamic_hybrid_wait_aging_increases_rank_score():
    """Longer waiting raises hybrid score; emergency remains a separate top rule."""
    from app.services.queue_engine import compute_rank_score

    cfg = {"starvation_threshold_minutes": 45, "priority_weight": 1.0, "wait_weight": 0.5}
    now = datetime.now(timezone.utc)

    def doc_for_wait(minutes, acuity=5):
        return {
            "arrival_time": (now - timedelta(minutes=minutes)).isoformat(),
            "clinician_approved_priority": acuity,
            "is_emergency": False,
        }

    short_wait = compute_rank_score(doc_for_wait(10), "DYNAMIC_HYBRID", cfg)
    long_wait = compute_rank_score(doc_for_wait(120), "DYNAMIC_HYBRID", cfg)
    capped_wait = compute_rank_score(doc_for_wait(1000), "DYNAMIC_HYBRID", cfg)
    assert long_wait > short_wait
    assert capped_wait >= long_wait
    assert capped_wait <= 20.0 + 300.0 + 1.0


def test_emergency_score_exceeds_non_emergency_aging_score():
    from app.services.queue_engine import compute_rank_score

    cfg = {"starvation_threshold_minutes": 45, "priority_weight": 1.0, "wait_weight": 0.5}
    recent = datetime.now(timezone.utc).isoformat()
    emergency = {
        "arrival_time": recent,
        "clinician_approved_priority": 5,
        "is_emergency": True,
    }
    non_emergency = {
        "arrival_time": recent,
        "clinician_approved_priority": 5,
        "is_emergency": False,
    }
    assert compute_rank_score(emergency, "DYNAMIC_HYBRID", cfg) > compute_rank_score(
        non_emergency, "DYNAMIC_HYBRID", cfg
    )



def test_priority_override_does_not_remove_emergency_bypass(authenticated_client):
    """A clinician priority override must not clear the independent emergency flag."""
    client = authenticated_client

    stable_code, stable_encounter = create_patient_and_encounter(
        client, "Stable Patient Before Emergency Override"
    )
    stable_resp = client.post(
        "/api/v1/queue",
        json={
            "patient_code": stable_code,
            "encounter_id": stable_encounter,
            "initial_priority": 3,
        },
    )
    assert stable_resp.status_code == 201, stable_resp.text

    emergency_code, emergency_encounter = create_patient_and_encounter(
        client, "Emergency Patient With Priority Override", is_emergency=True
    )
    emergency_resp = client.post(
        "/api/v1/queue",
        json={
            "patient_code": emergency_code,
            "encounter_id": emergency_encounter,
            "initial_priority": 1,
        },
    )
    assert emergency_resp.status_code == 201, emergency_resp.text
    entry_id = emergency_resp.json()["entry_id"]

    override_resp = client.post(
        f"/api/v1/queue/{entry_id}/override",
        json={
            "new_priority": 5,
            "override_reason": "Reassess ordinary queue priority for regression testing.",
            "clinical_rationale": "Emergency classification must remain independently preserved.",
        },
    )
    assert override_resp.status_code == 200, override_resp.text
    assert override_resp.json()["is_emergency"] is True
    assert override_resp.json()["clinician_approved_priority"] == 5

    for policy in ["FCFS", "CONVENTIONAL_PRIORITY", "DYNAMIC_HYBRID"]:
        queue_resp = client.get(f"/api/v1/queue?policy={policy}")
        assert queue_resp.status_code == 200, queue_resp.text
        queue_items = queue_resp.json()
        emergency_item = next(
            item for item in queue_items if item["entry_id"] == entry_id
        )
        assert emergency_item["is_emergency"] is True
        assert emergency_item["current_position"] == 1

def test_concurrent_daily_token_allocation_is_unique_and_sequential():
    """Concurrent allocations must not issue duplicate daily token numbers."""
    from app.database.mongodb import get_queue_entries_col
    from app.services.queue_engine import _allocate_daily_token_number

    today = datetime.now().strftime("%Y%m%d")
    queue_col = get_queue_entries_col()
    allocation_count = 20

    with ThreadPoolExecutor(max_workers=10) as executor:
        allocated = list(
            executor.map(
                lambda _index: _allocate_daily_token_number(today, queue_col),
                range(allocation_count),
            )
        )

    # Every concurrent request must receive a distinct token, with no gaps
    # among these allocations when the daily counter starts empty.
    assert len(allocated) == allocation_count
    assert len(set(allocated)) == allocation_count
    assert sorted(allocated) == list(range(1, allocation_count + 1))


def test_stale_queue_transition_is_rejected_after_concurrent_status_change(
    authenticated_client, monkeypatch
):
    """A transition must not overwrite a status changed by another request."""
    from app.database.mongodb import get_queue_entries_col
    import app.services.queue_engine as queue_engine

    client = authenticated_client
    patient_code, encounter_id = create_patient_and_encounter(
        client, "Concurrent Queue Transition Patient"
    )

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

    real_collection = get_queue_entries_col()
    original_update_one = real_collection.update_one
    injected_change = {"done": False}

    class ConcurrentChangeCollection:
        def find_one(self, *args, **kwargs):
            return real_collection.find_one(*args, **kwargs)

        def update_one(self, filter_doc, update_doc, *args, **kwargs):
            if not injected_change["done"]:
                injected_change["done"] = True
                # Simulate a competing request winning the status transition.
                original_update_one(
                    {"entry_id": entry_id, "queue_status": "WAITING"},
                    {"$set": {"queue_status": "CANCELLED"}},
                )
            return original_update_one(filter_doc, update_doc, *args, **kwargs)

    monkeypatch.setattr(
        queue_engine, "get_queue_entries_col", lambda: ConcurrentChangeCollection()
    )

    with pytest.raises(ValueError, match="changed or disappeared"):
        queue_engine.transition_queue_status(
            entry_id=entry_id,
            new_status="CALLED",
            actor_id="test-doctor",
        )

    stored = real_collection.find_one({"entry_id": entry_id})
    assert stored is not None
    assert stored["queue_status"] == "CANCELLED"


def test_patient_can_be_intentionally_recalled_sequentially(authenticated_client):
    """A later explicit request may re-announce a patient already marked CALLED."""
    from app.database.mongodb import get_announcement_events_col

    client = authenticated_client
    patient_code, encounter_id = create_patient_and_encounter(
        client, "Sequential Patient Recall"
    )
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

    first_call = client.post(f"/api/v1/queue/{entry_id}/call?room_number=Room-1")
    assert first_call.status_code == 200, first_call.text
    first_called_at = first_call.json().get("called_at")

    second_call = client.post(f"/api/v1/queue/{entry_id}/call?room_number=Room-2")
    assert second_call.status_code == 200, second_call.text
    assert second_call.json()["queue_status"] == "CALLED"
    assert second_call.json()["assigned_room"] == "Room-2"

    events = list(get_announcement_events_col().find(
        {"patient_code": patient_code, "status": "ANNOUNCED"}
    ))
    assert len(events) == 2


def test_stale_concurrent_patient_call_is_rejected_without_duplicate_announcement(
    authenticated_client, monkeypatch
):
    """A competing call that wins first prevents a stale request from announcing."""
    from app.database.mongodb import (
        get_announcement_events_col,
        get_queue_entries_col,
    )
    import app.services.queue_engine as queue_engine

    client = authenticated_client
    patient_code, encounter_id = create_patient_and_encounter(
        client, "Concurrent Patient Call"
    )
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

    real_collection = get_queue_entries_col()
    original_update_one = real_collection.update_one
    injected_change = {"done": False}

    class CompetingCallCollection:
        def find_one(self, *args, **kwargs):
            return real_collection.find_one(*args, **kwargs)

        def update_one(self, filter_doc, update_doc, *args, **kwargs):
            if not injected_change["done"]:
                injected_change["done"] = True
                original_update_one(
                    {"entry_id": entry_id, "queue_status": "WAITING"},
                    {"$set": {
                        "queue_status": "CALLED",
                        "called_at": "competing-request-call-time",
                        "called_by": "another-doctor",
                    }},
                )
            return original_update_one(filter_doc, update_doc, *args, **kwargs)

    announcements_before = get_announcement_events_col().count_documents(
        {"patient_code": patient_code}
    )
    monkeypatch.setattr(
        queue_engine, "get_queue_entries_col", lambda: CompetingCallCollection()
    )

    with pytest.raises(ValueError, match="changed by another request"):
        queue_engine.call_patient(
            entry_id=entry_id,
            room_number="Room-Stale",
            doctor_name="test-doctor",
        )

    stored = real_collection.find_one({"entry_id": entry_id})
    assert stored["queue_status"] == "CALLED"
    assert stored["called_by"] == "another-doctor"
    assert get_announcement_events_col().count_documents(
        {"patient_code": patient_code}
    ) == announcements_before


# -----------------------------------------------------------------------------
# Recoverable queue-to-encounter synchronization regression tests
# -----------------------------------------------------------------------------

"""Regression tests for recoverable queue-to-encounter status synchronization."""

from app.database.mongodb import get_encounters_col, get_queue_entries_col


def _create_waiting_queue_entry(client, name="Encounter Sync Test Patient"):
    """Create a patient, encounter, and queue entry using authenticated APIs."""
    import uuid

    phone = f"9{uuid.uuid4().int % 1000000000:09d}"
    patient_resp = client.post(
        "/api/v1/patients",
        json={
            "full_name": name,
            "age": 40,
            "gender": "Female",
            "contact": phone,
        },
    )
    assert patient_resp.status_code == 201, patient_resp.text
    patient_code = patient_resp.json()["patient_code"]

    encounter_resp = client.post(
        "/api/v1/encounters",
        json={
            "patient_code": patient_code,
            "chief_complaint": "Queue synchronization regression test",
            "vitals": {
                "temperature": 98.6,
                "heart_rate": 75,
                "systolic_bp": 120,
                "diastolic_bp": 80,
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

    call_resp = client.post(
        f"/api/v1/queue/{enqueue_resp.json()['entry_id']}/call"
    )
    assert call_resp.status_code == 200, call_resp.text

    return patient_code, encounter_id, enqueue_resp.json()["entry_id"]


def test_successful_start_synchronizes_queue_and_encounter(authenticated_client):
    """Starting consultation must update both records to their matching states."""
    client = authenticated_client
    _patient_code, encounter_id, entry_id = _create_waiting_queue_entry(
        client, "Successful Encounter Sync Patient"
    )

    start_resp = client.post(f"/api/v1/queue/{entry_id}/start")
    assert start_resp.status_code == 200, start_resp.text

    queue_entry = get_queue_entries_col().find_one({"entry_id": entry_id})
    encounter = get_encounters_col().find_one({"encounter_id": encounter_id})

    assert queue_entry["queue_status"] == "IN_CONSULTATION"
    assert encounter["status"] == "WITH_DOCTOR"
    assert encounter["last_queue_entry_id"] == entry_id
    assert queue_entry.get("encounter_sync", {}).get("state", "SYNCED") == "SYNCED"


def test_encounter_write_failure_leaves_pending_sync_marker(
    authenticated_client, monkeypatch
):
    """A failed second write must leave a durable marker for later recovery."""
    import app.services.queue_engine as queue_engine

    client = authenticated_client
    _patient_code, encounter_id, entry_id = _create_waiting_queue_entry(
        client, "Failed Encounter Sync Patient"
    )

    real_encounters_col = get_encounters_col()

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

    start_resp = client.post(f"/api/v1/queue/{entry_id}/start")
    assert start_resp.status_code >= 500, start_resp.text

    queue_entry = get_queue_entries_col().find_one({"entry_id": entry_id})
    encounter = real_encounters_col.find_one({"encounter_id": encounter_id})

    # The queue write happened, but the linked encounter write was injected
    # to fail. The queue must explicitly retain a durable recovery marker.
    assert queue_entry["queue_status"] == "IN_CONSULTATION"
    assert encounter["status"] != "WITH_DOCTOR"

    sync_record = queue_entry.get("encounter_sync")
    assert sync_record is not None
    assert sync_record["state"] == "PENDING"
    assert sync_record["encounter_id"] == encounter_id
    assert sync_record["target_status"] == "WITH_DOCTOR"


# -----------------------------------------------------------------------------
# Pending encounter synchronization reconciliation tests
# -----------------------------------------------------------------------------

def test_reconciliation_recovers_pending_encounter_sync(authenticated_client, monkeypatch):
    """Doctor/Admin can safely retry a failed encounter lifecycle write."""
    import app.services.queue_engine as queue_engine
    from app.database.mongodb import get_audit_events_col

    client = authenticated_client
    _patient_code, encounter_id, entry_id = _create_waiting_queue_entry(
        client, "Reconciliation Recovery Patient"
    )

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

    start_resp = client.post(f"/api/v1/queue/{entry_id}/start")
    assert start_resp.status_code == 500, start_resp.text

    pending_entry = get_queue_entries_col().find_one({"entry_id": entry_id})
    assert pending_entry["encounter_sync"]["state"] == "PENDING"
    assert pending_entry["encounter_sync"]["expected_previous_status"] == "WAITING"

    # Restore the real collection and invoke the authenticated reconciliation API.
    monkeypatch.setattr(queue_engine, "get_encounters_col", real_get_encounters_col)
    reconcile_resp = client.post(f"/api/v1/queue/{entry_id}/reconcile")
    assert reconcile_resp.status_code == 200, reconcile_resp.text
    assert reconcile_resp.json()["state"] == "SYNCED"

    synced_entry = get_queue_entries_col().find_one({"entry_id": entry_id})
    encounter = get_encounters_col().find_one({"encounter_id": encounter_id})
    assert synced_entry["encounter_sync"]["state"] == "SYNCED"
    assert encounter["status"] == "WITH_DOCTOR"
    assert encounter["last_queue_entry_id"] == entry_id

    audit = get_audit_events_col().find_one({
        "action": "QUEUE_ENCOUNTER_SYNC_RECONCILED",
        "resource_id": entry_id,
    })
    assert audit is not None


def test_reconciliation_refuses_independently_changed_encounter(authenticated_client, monkeypatch):
    """A pending retry must not overwrite a newer independent encounter status."""
    import app.services.queue_engine as queue_engine

    client = authenticated_client
    _patient_code, encounter_id, entry_id = _create_waiting_queue_entry(
        client, "Reconciliation Conflict Patient"
    )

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
    start_resp = client.post(f"/api/v1/queue/{entry_id}/start")
    assert start_resp.status_code == 500, start_resp.text

    monkeypatch.setattr(queue_engine, "get_encounters_col", real_get_encounters_col)
    real_encounters_col.update_one(
        {"encounter_id": encounter_id},
        {"$set": {"status": "CANCELLED"}},
    )

    reconcile_resp = client.post(f"/api/v1/queue/{entry_id}/reconcile")
    assert reconcile_resp.status_code == 409, reconcile_resp.text
    assert "changed independently" in reconcile_resp.json()["detail"]

    queue_entry = get_queue_entries_col().find_one({"entry_id": entry_id})
    encounter = real_encounters_col.find_one({"encounter_id": encounter_id})
    assert queue_entry["encounter_sync"]["state"] == "PENDING"
    assert encounter["status"] == "CANCELLED"
    assert "reconcile_lease_id" not in queue_entry["encounter_sync"]


def test_receptionist_cannot_reconcile_pending_encounter_sync(
    authenticated_client, receptionist_client, monkeypatch
):
    """Only Doctor/Admin can execute the reconciliation operation."""
    import app.services.queue_engine as queue_engine

    _patient_code, _encounter_id, entry_id = _create_waiting_queue_entry(
        authenticated_client, "Receptionist Reconciliation Permission Patient"
    )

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
    start_resp = authenticated_client.post(f"/api/v1/queue/{entry_id}/start")
    assert start_resp.status_code == 500, start_resp.text

    denied = receptionist_client.post(f"/api/v1/queue/{entry_id}/reconcile")
    assert denied.status_code == 403, denied.text
