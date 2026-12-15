"""Persistent MongoDB Queue Engine with 3 Configurable Prioritization Policies.

Supports:
- Policy A: FCFS (First Come, First Served) with emergency bypass
- Policy B: Conventional Priority Queue (Level 1 to 5 with FIFO tie-breaking)
- Policy C: Proposed Dynamic Hybrid Queue (Priority + Waiting-Time Aging Safeguards + Clinician Overrides)
"""
import uuid
from bson import Regex
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from datetime import datetime, timezone, timedelta
from typing import List, Optional, Dict, Any
from app.database.mongodb import (
    get_queue_entries_col,
    get_doctor_overrides_col,
    get_audit_events_col,
    get_announcement_events_col,
    get_encounters_col,
    get_patients_col,
    get_mongodb,
)
from app.schemas.queue import (
    QueueItemCreate,
    QueueItemResponse,
    QueueOverridePayload,
    QueueConfigPayload,
    QueueSeveritySummary,
)


def utc_iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _emergency_metadata(encounter: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Return canonical emergency fields from an encounter without inferring clinical facts."""
    encounter = encounter or {}
    nested = encounter.get("emergency_screening") or encounter.get("emergency_assessment") or {}
    is_emergency = bool(
        encounter.get("is_emergency", nested.get("is_emergency", False))
        or str(encounter.get("escalation_level", nested.get("escalation_level", ""))).upper()
        == "IMMEDIATE_ESCALATION"
    )
    reasons = encounter.get("escalation_reasons", nested.get("escalation_reasons", [])) or []
    if not isinstance(reasons, list):
        reasons = [str(reasons)]
    return {
        "is_emergency": is_emergency,
        "escalation_level": encounter.get("escalation_level", nested.get("escalation_level")),
        "escalation_reasons": [str(reason) for reason in reasons],
        "action_required": encounter.get("action_required", nested.get("action_required")),
    }



def _resolved_emergency_metadata(
    queue_entry: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Resolve emergency metadata from the queue entry and its exact encounter.

    The queue snapshot is retained as a safety source, but the linked
    encounter is always checked for a later emergency escalation.

    Emergency status is combined using logical OR so that an existing
    emergency flag is never silently cleared by stale or incomplete data.
    """
    queue_metadata = _emergency_metadata(queue_entry)

    encounter_id = queue_entry.get("encounter_id")
    if not encounter_id:
        return queue_metadata

    encounter = get_encounters_col().find_one(
        {"encounter_id": encounter_id}
    )
    encounter_metadata = _emergency_metadata(encounter)

    return {
        "is_emergency": (
            queue_metadata["is_emergency"]
            or encounter_metadata["is_emergency"]
        ),
        "escalation_level": (
            "IMMEDIATE_ESCALATION"
            if (
                queue_metadata["is_emergency"]
                or encounter_metadata["is_emergency"]
            )
            else (
                encounter_metadata["escalation_level"]
                or queue_metadata["escalation_level"]
            )
        ),
        "escalation_reasons": list(
            dict.fromkeys(
                queue_metadata["escalation_reasons"]
                + encounter_metadata["escalation_reasons"]
            )
        ),
        "action_required": (
            encounter_metadata["action_required"]
            or queue_metadata["action_required"]
        ),
    }



def _queue_entry_is_emergency(queue_entry: Dict[str, Any]) -> bool:
    """Fail closed for routine OPD calls when the queue row or its encounter marks escalation."""
    return _resolved_emergency_metadata(queue_entry)["is_emergency"]


def _raise_if_emergency_routine_call(queue_entry: Dict[str, Any]) -> None:
    if _queue_entry_is_emergency(queue_entry):
        raise ValueError(
            "Routine OPD call blocked: this encounter requires immediate emergency escalation. "
            "Follow the hospital emergency handover pathway; do not call it into routine OPD consultation."
        )


def get_today_prefix() -> str:
    return datetime.now().strftime("%Y%m%d")

def get_today_queue_filter() -> Dict[str, Any]:
    """
    Return the MongoDB filter for queue entries belonging
    to the current operational day.

    Historical entries remain stored and accessible.
    """
    today = get_today_prefix()

    return {
        "entry_id": Regex(f"^Q-{today}-")
    }
def get_queue_config() -> Dict[str, Any]:
    """Retrieve global queue configuration singleton."""
    col = get_mongodb()["queue_config"]
    cfg = col.find_one({"config_id": "GLOBAL_QUEUE_CONFIG"})
    if not cfg:
        default_cfg = {
            "config_id": "GLOBAL_QUEUE_CONFIG",
            "active_policy": "DYNAMIC_HYBRID",
            "starvation_threshold_minutes": 45,
            "priority_weight": 1.0,
            "wait_weight": 0.5,
            "updated_at": utc_iso_now(),
        }
        col.insert_one(default_cfg)
        return default_cfg
    return cfg


def set_queue_config(payload: QueueConfigPayload) -> Dict[str, Any]:
    """Update active queue scheduling policy and starvation thresholds."""
    col = get_mongodb()["queue_config"]
    col.update_one(
        {"config_id": "GLOBAL_QUEUE_CONFIG"},
        {"$set": {
            "active_policy": payload.active_policy,
            "starvation_threshold_minutes": payload.starvation_threshold_minutes,
            "priority_weight": payload.priority_weight,
            "wait_weight": payload.wait_weight,
            "updated_at": utc_iso_now(),
        }},
        upsert=True,
    )
    return get_queue_config()


def calculate_waiting_time_mins(arrival_iso: str) -> int:
    """Calculate elapsed waiting time in minutes from ISO arrival timestamp."""
    try:
        arr = datetime.fromisoformat(arrival_iso)
        now = datetime.now(timezone.utc)
        if arr.tzinfo is None:
            arr = arr.replace(tzinfo=timezone.utc)
        diff = (now - arr).total_seconds() / 60.0
        return max(0, int(diff))
    except Exception:
        return 0


def compute_rank_score(doc: Dict[str, Any], policy: str, cfg: Dict[str, Any]) -> float:
    """Compute mathematical rank score based on active policy. Higher score = earlier service."""
    waiting_mins = calculate_waiting_time_mins(doc.get("arrival_time", utc_iso_now()))
    priority = int(doc.get("clinician_approved_priority", 3))  # 1 to 5
    is_emergency = doc.get("is_emergency", False)

    # Emergency cases immediately jump to maximum rank across all policies
    if is_emergency:
        return 10000.0 - waiting_mins * 0.1

    if policy == "FCFS":
        # First Come First Served: score proportional to waiting time (earlier arrival = higher score)
        return float(waiting_mins)

    elif policy == "CONVENTIONAL_PRIORITY":
        # Strict priority tiers: Level 1 (Score 5000), Level 2 (4000), ..., Level 5 (1000) + arrival minutes
        tier_score = (6 - priority) * 1000.0
        return tier_score + (waiting_mins * 0.1)

    else:  # DYNAMIC_HYBRID (Policy C)
        # 1. Base Priority Term (Level 1=100 pts, Level 5=20 pts)
        priority_term = (6 - priority) * 20.0 * cfg.get("priority_weight", 1.0)

        # 2. Waiting-time aging safeguard. Aging begins after the configured
        # threshold and grows monotonically, capped to avoid unbounded scores.
        # This is a scheduling heuristic, not a clinical urgency determination.
        threshold = max(10, int(cfg.get("starvation_threshold_minutes", 45)))
        wait_weight = max(0.0, float(cfg.get("wait_weight", 0.5)))
        overdue_minutes = max(0, waiting_mins - threshold)
        aging_boost = min(300.0, overdue_minutes * 3.0 * wait_weight)

        # 3. Clinician override boost (does not supersede emergency screening).
        override_bonus = 15.0 if doc.get("is_overridden") else 0.0

        return priority_term + aging_boost + override_bonus


def _allocate_daily_token_number(today: str, queue_col) -> int:
    """Atomically allocate a daily token, preserving existing tokens on rollout.

    A per-day counter document uses MongoDB's built-in unique _id index.
    If two workers create the first counter simultaneously, the losing insert
    retries as an atomic increment.
    """
    counters_col = get_mongodb()["queue_token_counters"]
    counter_id = f"QUEUE_TOKEN_{today}"

    counter = counters_col.find_one({"_id": counter_id})
    if counter:
        updated = counters_col.find_one_and_update(
            {"_id": counter_id},
            {"$inc": {"sequence": 1}},
            return_document=ReturnDocument.AFTER,
        )
        if not updated:
            raise RuntimeError("Daily queue token counter could not be updated.")
        return int(updated["sequence"])

    # Migration-safe initialization: continue after the highest token already
    # issued today rather than restarting at 001 after deployment.
    latest_entry = queue_col.find_one(
        get_today_queue_filter(),
        sort=[("token_number", -1)],
    )
    next_number = int(latest_entry.get("token_number", 0)) + 1 if latest_entry else 1

    try:
        counters_col.insert_one(
            {
                "_id": counter_id,
                "sequence": next_number,
                "created_at": utc_iso_now(),
                "updated_at": utc_iso_now(),
            }
        )
        return next_number
    except DuplicateKeyError:
        # Another worker initialized this day's counter first.
        updated = counters_col.find_one_and_update(
            {"_id": counter_id},
            {"$inc": {"sequence": 1}},
            return_document=ReturnDocument.AFTER,
        )
        if not updated:
            raise RuntimeError("Daily queue token counter could not be retrieved.")
        return int(updated["sequence"])


def enqueue_encounter(payload: QueueItemCreate) -> QueueItemResponse:
    """Idempotently enqueue a specific encounter and allocate one daily token."""
    col = get_queue_entries_col()
    patient = get_patients_col().find_one({"patient_code": payload.patient_code})
    if not patient:
        raise ValueError(f"Patient with code '{payload.patient_code}' not found.")

    encounter = get_encounters_col().find_one({"encounter_id": payload.encounter_id})
    if not encounter:
        raise ValueError(f"Encounter '{payload.encounter_id}' not found.")

    if encounter.get("patient_code") != payload.patient_code:
        raise ValueError(
            f"Encounter '{payload.encounter_id}' does not belong to "
            f"patient '{payload.patient_code}'."
        )

    def response_for(existing: Dict[str, Any]) -> QueueItemResponse:
        cfg = get_queue_config()
        return QueueItemResponse(
            entry_id=existing["entry_id"],
            token_number=existing["token_number"],
            patient_code=existing["patient_code"],
            patient_name=existing["patient_name"],
            encounter_id=existing["encounter_id"],
            department=existing["department"],
            arrival_time=existing["arrival_time"],
            waiting_time_minutes=calculate_waiting_time_mins(existing["arrival_time"]),
            current_position=1,
            recommended_priority=existing.get("recommended_priority", 3),
            clinician_approved_priority=existing.get("clinician_approved_priority", 3),
            queue_status=existing["queue_status"],
            assigned_room=existing.get("assigned_room"),
            is_emergency=_emergency_metadata(existing)["is_emergency"],
            escalation_level=_emergency_metadata(existing)["escalation_level"],
            escalation_reasons=_emergency_metadata(existing)["escalation_reasons"],
            action_required=_emergency_metadata(existing)["action_required"],
            is_overridden=existing.get("is_overridden", False),
            override_reason=existing.get("override_reason"),
            active_policy=cfg.get("active_policy", "DYNAMIC_HYBRID"),
            rank_score=0.0,
        )

    # Idempotency is per encounter, not per patient. Separate visits for the
    # same patient must never be linked to an older encounter's queue entry.
    existing = col.find_one({"encounter_id": payload.encounter_id})
    if existing:
        return response_for(existing)

    today = get_today_prefix()
    today_filter = get_today_queue_filter()
    daily_count = col.count_documents(today_filter)
    token_num = _allocate_daily_token_number(today, col)
    entry_id = f"Q-{today}-{token_num:03d}"
    now_iso = utc_iso_now()

    emergency = _emergency_metadata(encounter)
    is_emergency = emergency["is_emergency"]
    initial_priority = 1 if is_emergency else payload.initial_priority

    queue_doc = {
        "entry_id": entry_id,
        "token_number": token_num,
        "patient_code": payload.patient_code,
        "patient_name": patient["full_name"],
        "encounter_id": payload.encounter_id,
        "department": payload.department,
        "arrival_time": now_iso,
        "recommended_priority": initial_priority,
        "clinician_approved_priority": initial_priority,
        "queue_status": "WAITING",
        "assigned_room": None,
        "is_emergency": is_emergency,
        "escalation_level": emergency["escalation_level"],
        "escalation_reasons": emergency["escalation_reasons"],
        "action_required": emergency["action_required"],
        "emergency_metadata_captured": True,
        "is_overridden": False,
        "override_reason": None,
        "created_at": now_iso,
    }

    try:
        col.insert_one(queue_doc)
    except DuplicateKeyError:
        existing = col.find_one({"encounter_id": payload.encounter_id})
        if existing:
            return response_for(existing)
        raise

    get_audit_events_col().update_one(
        {"action": "QUEUE_ENQUEUED", "resource_id": entry_id},
        {"$setOnInsert": {
            "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
            "action": "QUEUE_ENQUEUED",
            "resource_type": "queue_entry",
            "resource_id": entry_id,
            "timestamp": now_iso,
            "details": f"Token {token_num} issued for {patient['full_name']} (Priority {initial_priority})",
        }},
        upsert=True,
    )

    cfg = get_queue_config()
    return QueueItemResponse(
        entry_id=entry_id,
        token_number=token_num,
        patient_code=payload.patient_code,
        patient_name=patient["full_name"],
        encounter_id=payload.encounter_id,
        department=payload.department,
        arrival_time=now_iso,
        waiting_time_minutes=0,
        current_position=daily_count + 1,
        recommended_priority=initial_priority,
        clinician_approved_priority=initial_priority,
        queue_status="WAITING",
        is_emergency=is_emergency,
        escalation_level=emergency["escalation_level"],
        escalation_reasons=emergency["escalation_reasons"],
        action_required=emergency["action_required"],
        is_overridden=False,
        active_policy=cfg.get("active_policy", "DYNAMIC_HYBRID"),
        rank_score=0.0,
    )


def get_active_queue_list(
    policy_override: Optional[str] = None
) -> List[QueueItemResponse]:
    """
    Retrieve and sort only today's active queue entries.

    Historical queue entries are preserved in MongoDB but
    excluded from the current operational queue.
    """
    col = get_queue_entries_col()
    cfg = get_queue_config()
    policy = policy_override or cfg.get(
        "active_policy", "DYNAMIC_HYBRID"
    )

    active_statuses = [
        "WAITING",
        "CALLED",
        "IN_CONSULTATION",
    ]

    query = {
        **get_today_queue_filter(),
        "queue_status": {"$in": active_statuses},
    }

    raw_list = list(col.find(query))

    scored_items = []

    for doc in raw_list:
        score = compute_rank_score(doc, policy, cfg)
        scored_items.append((score, doc))

    # Highest scheduling score appears first.
    scored_items.sort(
        key=lambda item: item[0],
        reverse=True
    )

    results: List[QueueItemResponse] = []

    for idx, (score, doc) in enumerate(
        scored_items, start=1
    ):
        waiting_mins = calculate_waiting_time_mins(
            doc.get("arrival_time", utc_iso_now())
        )

        results.append(
            QueueItemResponse(
                entry_id=doc["entry_id"],
                token_number=doc["token_number"],
                patient_code=doc["patient_code"],
                patient_name=doc.get(
                    "patient_name", "Unknown"
                ),
                encounter_id=doc["encounter_id"],
                department=doc.get(
                    "department", "General Medicine"
                ),
                arrival_time=doc.get(
                    "arrival_time", utc_iso_now()
                ),
                waiting_time_minutes=waiting_mins,
                current_position=idx,
                recommended_priority=doc.get(
                    "recommended_priority", 3
                ),
                clinician_approved_priority=doc.get(
                    "clinician_approved_priority", 3
                ),
                queue_status=doc.get(
                    "queue_status", "WAITING"
                ),
                assigned_room=doc.get("assigned_room"),
                is_emergency=_resolved_emergency_metadata(doc)["is_emergency"],
                escalation_level=_resolved_emergency_metadata(doc)["escalation_level"],
                escalation_reasons=_resolved_emergency_metadata(doc)["escalation_reasons"],
                action_required=_resolved_emergency_metadata(doc)["action_required"],
                is_overridden=doc.get(
                    "is_overridden", False
                ),
                override_reason=doc.get(
                    "override_reason"
                ),
                active_policy=policy,
                rank_score=round(score, 2),
            )
        )

    return results



def call_patient(
    entry_id: Optional[str] = None,
    room_number: str = "OPD Room 1",
    doctor_name: str = "Dr. On Duty",
    actor_id: Optional[str] = None,
    actor_role: Optional[str] = None,
) -> QueueItemResponse:
    """Call a waiting patient or intentionally re-announce an already-called patient.

    Compare-and-set protects both first calls and intentional re-calls:
    concurrent requests based on the same observed state cannot both succeed.
    A later, separate request can re-call a patient because it observes the
    updated called_at value.
    """
    col = get_queue_entries_col()

    if entry_id:
        today_filter = get_today_queue_filter()
        identifier_query = {
            **today_filter,
            "$or": [{"entry_id": entry_id}, {"patient_code": entry_id}],
        }

        target = col.find_one({
            **identifier_query,
            "queue_status": "WAITING",
        })
        if not target:
            # Preserve intentional re-calling for a later, separate request.
            target = col.find_one({
                **identifier_query,
                "queue_status": "CALLED",
            })

        if not target:
            historical = col.find_one({
                "$or": [{"entry_id": entry_id}, {"patient_code": entry_id}]
            })
            if historical:
                if not str(historical.get("entry_id", "")).startswith(
                    f"Q-{get_today_prefix()}-"
                ):
                    raise ValueError(
                        f"Queue entry '{entry_id}' is historical and cannot be called "
                        "from today's operational queue."
                    )
                raise ValueError(
                    f"Queue entry '{entry_id}' is in "
                    f"'{historical.get('queue_status')}' status."
                )
            raise ValueError(f"Queue entry '{entry_id}' not found.")
    else:
        # Pick the top-ranked waiting patient. The conditional update below
        # handles another request winning the call between selection and update.
        queue = get_active_queue_list()
        waiting_candidates = [
            q for q in queue
            if q.queue_status == "WAITING" and not q.is_emergency
        ]
        if not waiting_candidates:
            raise ValueError(
                "No routine OPD patients are currently callable. Emergency cases, if present, "
                "must follow the separate emergency escalation pathway."
            )
        target_entry_id = waiting_candidates[0].entry_id
        target = col.find_one({"entry_id": target_entry_id})
        if not target:
            raise ValueError(
                f"Queue entry '{target_entry_id}' disappeared before it could be called."
            )
        # Call-next is strictly for WAITING patients. Re-calls require an
        # explicit entry_id so a race cannot turn call-next into a re-announcement.
        if target.get("queue_status") != "WAITING":
            raise ValueError(
                f"Queue entry '{target_entry_id}' is no longer waiting."
            )

    # Emergency encounters must never enter the ordinary OPD announcement flow.
    # This check applies to both explicit calls and call-next selections.
    _raise_if_emergency_routine_call(target)

    expected_status = target.get("queue_status", "WAITING")
    if expected_status not in {"WAITING", "CALLED"}:
        raise ValueError(
            f"Queue entry '{target['entry_id']}' is in '{expected_status}' status."
        )

    # For an intentional re-call, compare the prior called_at value as well as
    # status. This lets a later re-call succeed while rejecting simultaneous
    # requests that both observed the same previous call.
    call_update_query = {
        **get_today_queue_filter(),
        "entry_id": target["entry_id"],
        "queue_status": expected_status,
    }
    if expected_status == "CALLED":
        if "called_at" in target:
            call_update_query["called_at"] = target["called_at"]
        else:
            call_update_query["called_at"] = {"$exists": False}

    now_iso = utc_iso_now()
    call_result = col.update_one(
        call_update_query,
        {"$set": {
            "queue_status": "CALLED",
            "assigned_room": room_number,
            "called_at": now_iso,
            "called_by": doctor_name,
        }},
    )

    if call_result.matched_count != 1:
        raise ValueError(
            f"Queue entry '{target['entry_id']}' was changed by another request "
            "before this call could be completed. Refresh the queue and retry "
            "if another announcement is still needed."
        )

    # Announcements and audit events are created only after this request wins
    # the atomic state update, preventing duplicate events from concurrent calls.
    get_announcement_events_col().insert_one({
        "event_id": f"ANN-{uuid.uuid4().hex[:8].upper()}",
        "token_number": target["token_number"],
        "patient_code": target["patient_code"],
        "patient_name": target.get("patient_name", "Patient"),
        "room_number": room_number,
        "timestamp": now_iso,
        "status": "ANNOUNCED",
    })

    call_audit = {
        "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
        "action": "PATIENT_CALLED",
        "resource_type": "queue_entry",
        "resource_id": target["entry_id"],
        "timestamp": now_iso,
        "details": f"Called Token {target['token_number']} to {room_number}",
    }
    # Audit identity is the authenticated account, never the display name.
    # Direct service callers that do not supply an actor retain a valid event
    # without fabricating an identity.
    if actor_id:
        call_audit["user_id"] = actor_id
    if actor_role:
        call_audit["user_role"] = actor_role
    get_audit_events_col().insert_one(call_audit)

    updated = col.find_one({"entry_id": target["entry_id"]})
    if not updated:
        raise RuntimeError(
            f"Queue entry '{target['entry_id']}' could not be retrieved after calling."
        )

    cfg = get_queue_config()
    return QueueItemResponse(
        entry_id=updated["entry_id"],
        token_number=updated["token_number"],
        patient_code=updated["patient_code"],
        patient_name=updated["patient_name"],
        encounter_id=updated["encounter_id"],
        department=updated["department"],
        arrival_time=updated["arrival_time"],
        waiting_time_minutes=calculate_waiting_time_mins(updated["arrival_time"]),
        current_position=1,
        recommended_priority=updated.get("recommended_priority", 3),
        clinician_approved_priority=updated.get("clinician_approved_priority", 3),
        queue_status=updated["queue_status"],
        assigned_room=updated.get("assigned_room"),
        is_emergency=_resolved_emergency_metadata(updated)["is_emergency"],
        escalation_level=_resolved_emergency_metadata(updated)["escalation_level"],
        escalation_reasons=_resolved_emergency_metadata(updated)["escalation_reasons"],
        action_required=_resolved_emergency_metadata(updated)["action_required"],
        is_overridden=updated.get("is_overridden", False),
        override_reason=updated.get("override_reason"),
        active_policy=cfg.get("active_policy", "DYNAMIC_HYBRID"),
        rank_score=0.0,
    )



def transition_queue_status(
    entry_id: str,
    new_status: str,
    actor_id: str,
    actor_role: Optional[str] = None,
) -> QueueItemResponse:
    """
    Transition a current-day queue entry and synchronize its exact encounter.

    Historical queue entries cannot be modified through this workflow.
    Encounter clinical data and emergency escalation details are preserved.
    """
    col = get_queue_entries_col()
    encounters_col = get_encounters_col()

    target_query = {
        **get_today_queue_filter(),
        "entry_id": entry_id,
    }

    target = col.find_one(target_query)

    if not target:
        historical = col.find_one({"entry_id": entry_id})

        if historical:
            raise ValueError(
                f"Queue entry '{entry_id}' is historical. "
                "Historical entries cannot be changed through today's queue workflow."
            )

        raise ValueError(f"Queue entry '{entry_id}' not found.")

    valid_transitions = {
        "WAITING": ["CALLED", "CANCELLED"],
        "CALLED": ["IN_CONSULTATION", "WAITING", "CANCELLED"],
        "IN_CONSULTATION": ["COMPLETED", "CANCELLED"],
    }

    current = target.get("queue_status", "WAITING")

    # A legacy or manually altered CALLED emergency entry must not enter routine OPD.
    if new_status == "IN_CONSULTATION":
        _raise_if_emergency_routine_call(target)

    if new_status not in valid_transitions.get(current, []):
        raise ValueError(
            f"Invalid transition from '{current}' to '{new_status}'."
        )

    encounter_id = target.get("encounter_id")
    patient_code = target.get("patient_code")

    # Only consultation start and completion change encounter lifecycle.
    encounter_status = {
        "IN_CONSULTATION": "WITH_DOCTOR",
        "COMPLETED": "COMPLETED",
    }.get(new_status)

    encounter = None

    if encounter_status:
        if not encounter_id or not patient_code:
            raise ValueError(
                "Queue entry is missing its encounter_id or patient_code. "
                "Cannot safely synchronize encounter status."
            )

        encounter_query = {
            "encounter_id": encounter_id,
            "patient_code": patient_code,
        }

        encounter = encounters_col.find_one(encounter_query)

        if not encounter:
            raise ValueError(
                f"Encounter '{encounter_id}' for patient "
                f"'{patient_code}' was not found. "
                "Queue transition was not performed."
            )

    now_iso = utc_iso_now()

    # When this transition also changes the encounter lifecycle, write a
    # durable PENDING marker in the same atomic queue update. If the following
    # encounter write fails, the queue record tells us exactly what must be
    # reconciled instead of silently losing the synchronization intent.
    update_fields = {
        "queue_status": new_status,
        "updated_at": now_iso,
    }

    if new_status == "IN_CONSULTATION":
        update_fields["consultation_started_at"] = now_iso

    elif new_status == "COMPLETED":
        update_fields["completed_at"] = now_iso

    if encounter_status:
        update_fields["encounter_sync"] = {
            "state": "PENDING",
            "encounter_id": encounter_id,
            "target_status": encounter_status,
            # Recovery is allowed only if the encounter still has the exact
            # lifecycle state observed before this queue transition.
            "expected_previous_status": encounter.get("status", "WAITING"),
            "expected_previous_last_queue_entry_id": encounter.get("last_queue_entry_id"),
            "requested_by": actor_id,
            "requested_by_role": actor_role,
            "created_at": now_iso,
            "last_attempt_at": now_iso,
            "attempt_count": 1,
        }

    # Compare-and-set: only update if the status is still the value we
    # validated above. This prevents a stale request from overwriting a
    # transition completed concurrently by another staff member.
    transition_query = {
        **target_query,
        "queue_status": current,
    }
    queue_result = col.update_one(
        transition_query,
        {"$set": update_fields},
    )

    if queue_result.matched_count != 1:
        raise ValueError(
            f"Queue entry '{entry_id}' changed or disappeared "
            "before the transition could be completed."
        )

    # Synchronize only the encounter linked to this queue entry.
    # Existing symptoms, vitals, missingness indicators, and emergency
    # escalation information remain untouched.
    if encounter_status:
        encounter_update = {
            "status": encounter_status,
            "updated_at": now_iso,
            "last_queue_entry_id": entry_id,
        }

        if new_status == "IN_CONSULTATION":
            encounter_update["consultation_started_at"] = now_iso

        elif new_status == "COMPLETED":
            encounter_update["completed_at"] = now_iso

        try:
            encounter_result = encounters_col.update_one(
                encounter_query,
                {"$set": encounter_update},
            )

            if encounter_result.matched_count != 1:
                raise RuntimeError(
                    f"Encounter '{encounter_id}' was not updated; "
                    "the queue transition is recorded with a pending "
                    "encounter synchronization marker."
                )
        except Exception as exc:
            # Preserve PENDING and capture the failure for later diagnosis.
            # Do not roll back the queue status: the marker is the durable
            # recovery record for this partially completed workflow.
            col.update_one(
                {
                    **target_query,
                    "encounter_sync.state": "PENDING",
                },
                {"$set": {
                    "encounter_sync.last_error": str(exc)[:1000],
                    "encounter_sync.last_attempt_at": utc_iso_now(),
                }},
            )
            raise RuntimeError(
                f"Queue entry '{entry_id}' moved to '{new_status}', but "
                f"encounter '{encounter_id}' synchronization is pending. "
                "The pending marker has been retained for reconciliation."
            ) from exc

        # Mark synchronization complete only after the encounter write
        # succeeds. If this marker update fails, PENDING remains and a retry
        # can safely repeat the idempotent encounter status update.
        sync_result = col.update_one(
            {
                **target_query,
                "encounter_sync.state": "PENDING",
                "encounter_sync.encounter_id": encounter_id,
            },
            {"$set": {
                "encounter_sync.state": "SYNCED",
                "encounter_sync.synced_at": utc_iso_now(),
                "encounter_sync.last_error": None,
            }},
        )

        if sync_result.matched_count != 1:
            raise RuntimeError(
                f"Encounter '{encounter_id}' was updated, but queue entry "
                f"'{entry_id}' could not be marked as synchronized. "
                "Its synchronization marker should be reconciled."
            )

        get_audit_events_col().insert_one({
            "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
            "action": f"ENCOUNTER_STATUS_{encounter_status}",
            "resource_type": "encounter",
            "resource_id": encounter_id,
            "user_id": actor_id,
            "user_role": actor_role,
            "timestamp": now_iso,
            "details": (
                f"Encounter status changed to {encounter_status} "
                f"through queue entry {entry_id}."
            ),
        })

    # Audit queue transition.
    get_audit_events_col().insert_one({
        "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
        "action": f"QUEUE_STATUS_{new_status}",
        "resource_type": "queue_entry",
        "resource_id": entry_id,
        "user_id": actor_id,
        "user_role": actor_role,
        "timestamp": now_iso,
        "details": (
            f"Transitioned entry {entry_id} "
            f"from {current} to {new_status}."
        ),
    })

    updated = col.find_one(target_query)

    if not updated:
        raise RuntimeError(
            f"Queue entry '{entry_id}' could not be retrieved after updating."
        )

    cfg = get_queue_config()

    return QueueItemResponse(
        entry_id=updated["entry_id"],
        token_number=updated["token_number"],
        patient_code=updated["patient_code"],
        patient_name=updated["patient_name"],
        encounter_id=updated["encounter_id"],
        department=updated["department"],
        arrival_time=updated["arrival_time"],
        waiting_time_minutes=calculate_waiting_time_mins(
            updated["arrival_time"]
        ),
        current_position=1,
        recommended_priority=updated.get("recommended_priority", 3),
        clinician_approved_priority=updated.get(
            "clinician_approved_priority", 3
        ),
        queue_status=updated["queue_status"],
        assigned_room=updated.get("assigned_room"),
        is_emergency=_resolved_emergency_metadata(updated)["is_emergency"],
        escalation_level=_resolved_emergency_metadata(updated)["escalation_level"],
        escalation_reasons=_resolved_emergency_metadata(updated)["escalation_reasons"],
        action_required=_resolved_emergency_metadata(updated)["action_required"],
        is_overridden=updated.get("is_overridden", False),
        override_reason=updated.get("override_reason"),
        active_policy=cfg.get("active_policy", "DYNAMIC_HYBRID"),
        rank_score=0.0,
    )



def reconcile_encounter_sync(entry_id: str, actor_id: str, actor_role: str) -> Dict[str, Any]:
    """Safely retry one pending queue-to-encounter lifecycle synchronization.

    A short atomic lease prevents concurrent reconciliation attempts. The
    encounter is updated only when its status and prior queue linkage still
    match the snapshot captured by the original queue transition.
    """
    col = get_queue_entries_col()
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    lease_until = (now + timedelta(minutes=2)).isoformat()
    lease_id = uuid.uuid4().hex

    lease_query = {
        "entry_id": entry_id,
        "encounter_sync.state": "PENDING",
        "$or": [
            {"encounter_sync.reconcile_lease_until": {"$exists": False}},
            {"encounter_sync.reconcile_lease_until": {"$lte": now_iso}},
        ],
    }
    leased = col.find_one_and_update(
        lease_query,
        {"$set": {
            "encounter_sync.reconcile_lease_id": lease_id,
            "encounter_sync.reconcile_lease_until": lease_until,
            "encounter_sync.last_attempt_at": now_iso,
        }},
        return_document=ReturnDocument.AFTER,
    )

    if not leased:
        existing = col.find_one({"entry_id": entry_id})
        if not existing:
            raise ValueError(f"Queue entry '{entry_id}' not found.")
        existing_sync = existing.get("encounter_sync") or {}
        if existing_sync.get("state") == "SYNCED":
            return {
                "entry_id": entry_id,
                "encounter_id": existing_sync.get("encounter_id"),
                "state": "SYNCED",
                "message": "Encounter synchronization is already complete.",
            }
        if existing_sync.get("state") != "PENDING":
            raise ValueError("This queue entry has no pending encounter synchronization.")
        raise ValueError("Another reconciliation attempt is already in progress. Retry shortly.")

    sync = leased.get("encounter_sync") or {}
    encounter_id = sync.get("encounter_id")
    target_status = sync.get("target_status")
    expected_status = sync.get("expected_previous_status")
    expected_last_entry = sync.get("expected_previous_last_queue_entry_id")
    patient_code = leased.get("patient_code")

    def release_pending(error: str) -> None:
        col.update_one(
            {
                "entry_id": entry_id,
                "encounter_sync.state": "PENDING",
                "encounter_sync.reconcile_lease_id": lease_id,
            },
            {
                "$set": {
                    "encounter_sync.last_error": error[:1000],
                    "encounter_sync.last_attempt_at": utc_iso_now(),
                },
                "$unset": {
                    "encounter_sync.reconcile_lease_id": "",
                    "encounter_sync.reconcile_lease_until": "",
                },
            },
        )

    try:
        expected_queue_status = {
            "WITH_DOCTOR": "IN_CONSULTATION",
            "COMPLETED": "COMPLETED",
        }.get(target_status)

        if not encounter_id or not patient_code or not expected_queue_status:
            raise ValueError("Pending synchronization marker is incomplete or unsupported.")

        if leased.get("queue_status") != expected_queue_status:
            raise ValueError(
                "Queue status no longer matches the pending encounter transition. "
                "Manual review is required."
            )

        if not expected_status:
            raise ValueError(
                "This pending marker predates safe recovery metadata. "
                "Manual review is required; encounter status was not changed."
            )

        encounters = get_encounters_col()
        encounter_query = {
            "encounter_id": encounter_id,
            "patient_code": patient_code,
        }
        encounter = encounters.find_one(encounter_query)
        if not encounter:
            raise ValueError("The linked encounter or patient ownership could not be verified.")

        # Idempotent recovery: the encounter write may have succeeded while
        # finalizing the queue marker failed.
        already_applied = (
            encounter.get("status") == target_status
            and encounter.get("last_queue_entry_id") == entry_id
        )

        if not already_applied:
            if encounter.get("status") != expected_status:
                raise ValueError(
                    "Encounter status changed independently after the queue "
                    "transition. Automatic recovery was refused for safety."
                )

            if encounter.get("last_queue_entry_id") != expected_last_entry:
                raise ValueError(
                    "Encounter queue linkage changed independently. "
                    "Automatic recovery was refused for safety."
                )

            cas_query = {
                **encounter_query,
                "status": expected_status,
                "last_queue_entry_id": expected_last_entry,
            }
            encounter_update = {
                "status": target_status,
                "updated_at": now_iso,
                "last_queue_entry_id": entry_id,
            }
            if target_status == "WITH_DOCTOR":
                encounter_update["consultation_started_at"] = (
                    leased.get("consultation_started_at") or now_iso
                )
            elif target_status == "COMPLETED":
                encounter_update["completed_at"] = (
                    leased.get("completed_at") or now_iso
                )

            result = encounters.update_one(cas_query, {"$set": encounter_update})
            if result.matched_count != 1:
                raise ValueError(
                    "Encounter changed during reconciliation. "
                    "Automatic recovery was refused; manual review is required."
                )

        marked = col.update_one(
            {
                "entry_id": entry_id,
                "encounter_sync.state": "PENDING",
                "encounter_sync.reconcile_lease_id": lease_id,
            },
            {
                "$set": {
                    "encounter_sync.state": "SYNCED",
                    "encounter_sync.synced_at": utc_iso_now(),
                    "encounter_sync.synced_by_user_id": actor_id,
                    "encounter_sync.synced_by_role": actor_role,
                    "encounter_sync.last_error": None,
                },
                "$unset": {
                    "encounter_sync.reconcile_lease_id": "",
                    "encounter_sync.reconcile_lease_until": "",
                },
            },
        )
        if marked.matched_count != 1:
            raise RuntimeError(
                "Encounter was synchronized, but the queue marker could not "
                "be finalized. It remains available for idempotent recovery."
            )

        get_audit_events_col().insert_one({
            "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
            "action": "QUEUE_ENCOUNTER_SYNC_RECONCILED",
            "resource_type": "queue_entry",
            "resource_id": entry_id,
            "user_id": actor_id,
            "user_role": actor_role,
            "timestamp": utc_iso_now(),
            "details": (
                f"Encounter {encounter_id} synchronization reconciled to "
                f"{target_status}; already_applied={already_applied}."
            ),
        })

        return {
            "entry_id": entry_id,
            "encounter_id": encounter_id,
            "state": "SYNCED",
            "target_status": target_status,
            "already_applied": already_applied,
        }

    except Exception as exc:
        release_pending(str(exc))
        raise


def apply_doctor_override(
    entry_id: str,
    payload: QueueOverridePayload,
    doctor_id: str,
    actor_role: Optional[str] = None,
) -> QueueItemResponse:
    """Doctor manual override of patient priority with mandatory clinical rationale."""
    col = get_queue_entries_col()
    entry_query = {
        **get_today_queue_filter(),
        "entry_id": entry_id,
    }
    entry = col.find_one(entry_query)
    if not entry:
        historical = col.find_one({"entry_id": entry_id})
        if historical:
            raise ValueError(
                f"Queue entry '{entry_id}' is historical. "
                "Historical entries cannot be overridden through today's queue workflow."
            )
        raise ValueError(f"Queue entry '{entry_id}' not found.")

    old_priority = entry.get("clinician_approved_priority", 3)
    now_iso = utc_iso_now()

    # Update queue entry
    col.update_one(
        entry_query,
        {"$set": {
            "clinician_approved_priority": payload.new_priority,
            "is_overridden": True,
            "override_reason": payload.override_reason,
            "overridden_by": doctor_id,
            "overridden_at": now_iso,
        }}
    )

    # Persist immutable doctor override record
    override_id = f"OVR-{uuid.uuid4().hex[:8].upper()}"
    get_doctor_overrides_col().insert_one({
        "override_id": override_id,
        "queue_entry_id": entry_id,
        "encounter_id": entry["encounter_id"],
        "patient_code": entry["patient_code"],
        "doctor_id": doctor_id,
        "doctor_role": actor_role,
        "previous_priority": old_priority,
        "new_priority": payload.new_priority,
        "override_reason": payload.override_reason,
        "clinical_rationale": payload.clinical_rationale,
        "timestamp": now_iso,
    })

    # Log audit event
    get_audit_events_col().insert_one({
        "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
        "action": "PRIORITY_OVERRIDDEN",
        "resource_type": "queue_entry",
        "resource_id": entry_id,
        "user_id": doctor_id,
        "user_role": actor_role,
        "timestamp": now_iso,
        "details": f"Priority adjusted from Level {old_priority} to Level {payload.new_priority}. Reason: {payload.override_reason}",
    })

    updated = col.find_one(entry_query)
    cfg = get_queue_config()
    return QueueItemResponse(
        entry_id=updated["entry_id"],
        token_number=updated["token_number"],
        patient_code=updated["patient_code"],
        patient_name=updated["patient_name"],
        encounter_id=updated["encounter_id"],
        department=updated["department"],
        arrival_time=updated["arrival_time"],
        waiting_time_minutes=calculate_waiting_time_mins(updated["arrival_time"]),
        current_position=1,
        recommended_priority=updated.get("recommended_priority", 3),
        clinician_approved_priority=updated.get("clinician_approved_priority", 3),
        queue_status=updated["queue_status"],
        assigned_room=updated.get("assigned_room"),
        is_emergency=_resolved_emergency_metadata(updated)["is_emergency"],
        escalation_level=_resolved_emergency_metadata(updated)["escalation_level"],
        escalation_reasons=_resolved_emergency_metadata(updated)["escalation_reasons"],
        action_required=_resolved_emergency_metadata(updated)["action_required"],
        is_overridden=True,
        override_reason=payload.override_reason,
        active_policy=cfg.get("active_policy", "DYNAMIC_HYBRID"),
        rank_score=0.0,
    )



def get_queue_severity_summary() -> QueueSeveritySummary:
    """
    Calculate today's queue statistics only.

    Completed patients from today are counted separately.
    Historical queue entries are not deleted.
    """
    col = get_queue_entries_col()
    cfg = get_queue_config()

    today_filter = get_today_queue_filter()

    active_statuses = [
        "WAITING",
        "CALLED",
        "IN_CONSULTATION",
    ]

    active_query = {
        **today_filter,
        "queue_status": {"$in": active_statuses},
    }

    items = list(col.find(active_query))

    total_waiting = sum(
        1 for item in items
        if item.get("queue_status") == "WAITING"
    )

    total_in_consult = sum(
    1 for item in items
    if item.get("queue_status") == "IN_CONSULTATION"
)

    completed_query = {
        **today_filter,
        "queue_status": "COMPLETED",
    }

    today_completed = col.count_documents(
        completed_query
    )

    return QueueSeveritySummary(
        total_active=len(items),
        total_waiting=total_waiting,
        total_in_consultation=total_in_consult,
        total_completed_today=today_completed,
        emergency_count=sum(
            1 for item in items if _queue_entry_is_emergency(item)
        ),

        critical_count=sum(
            1 for item in items
            if item.get("clinician_approved_priority") == 1
            or item.get("is_emergency")
        ),

        emergent_count=sum(
            1 for item in items
            if item.get("clinician_approved_priority") == 2
            and not item.get("is_emergency")
        ),

        urgent_count=sum(
            1 for item in items
            if item.get("clinician_approved_priority") == 3
            and not item.get("is_emergency")
        ),

        less_urgent_count=sum(
            1 for item in items
            if item.get("clinician_approved_priority") == 4
        ),

        non_urgent_count=sum(
            1 for item in items
            if item.get("clinician_approved_priority") == 5
        ),

        active_policy=cfg.get(
            "active_policy", "DYNAMIC_HYBRID"
        ),
    )



