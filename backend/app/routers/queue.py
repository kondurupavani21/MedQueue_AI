"""Authenticated queue management and limited patient queue tracking router."""

import logging
from typing import List, Optional, Set

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.schemas.queue import (
    QueueItemCreate,
    QueueItemResponse,
    QueueOverridePayload,
    QueueConfigPayload,
    QueueSeveritySummary,
    PatientQueueTrackingResponse,
)
from app.schemas.auth import UserResponse
from app.routers.auth import get_current_user
from app.database.mongodb import get_queue_entries_col, get_audit_events_col
from app.services.queue_engine import (
    enqueue_encounter,
    get_active_queue_list,
    call_patient,
    transition_queue_status,
    apply_doctor_override,
    get_queue_config,
    set_queue_config,
    get_queue_severity_summary,
    reconcile_encounter_sync,
    get_today_queue_filter,
    utc_iso_now,
)

logger = logging.getLogger("medqueue.routers.queue")
router = APIRouter(prefix="/queue", tags=["Queue Management Engine"])

ALL_STAFF_ROLES: Set[str] = {"Doctor", "Receptionist", "Admin"}
CLINICAL_ROLES: Set[str] = {"Doctor", "Admin"}
PATIENT_TRACKING_STATUSES = {"WAITING", "CALLED", "IN_CONSULTATION", "COMPLETED"}


def _require_roles(user: UserResponse, allowed_roles: Set[str]) -> UserResponse:
    if user.role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this queue operation.",
        )
    return user


def _staff_actor(user: UserResponse) -> str:
    """Human-readable attribution for operational display fields only."""
    return f"{user.full_name} ({user.role})"


@router.get(
    "/patient-tracking/{patient_id}",
    response_model=PatientQueueTrackingResponse,
    summary="Get a minimal patient-specific queue status",
)
def patient_queue_tracking(patient_id: str) -> PatientQueueTrackingResponse:
    """Return only the caller-supplied patient's queue tracking fields.

    Patient ID is a lookup identifier, not strong identity verification.
    Apply edge/API-gateway rate limiting before exposing this endpoint publicly.
    """
    normalized_patient_id = patient_id.strip()
    if not normalized_patient_id or len(normalized_patient_id) > 100:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Queue information is currently unavailable.",
        )

    try:
        queue_col = get_queue_entries_col()
        entry = queue_col.find_one(
            {
                **get_today_queue_filter(),
                "patient_code": normalized_patient_id,
                "queue_status": {"$in": list(PATIENT_TRACKING_STATUSES)},
            },
            sort=[("arrival_time", -1)],
        )
        if not entry:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Queue information is currently unavailable.",
            )

        queue_status = entry.get("queue_status", "WAITING")
        patients_ahead = 0
        current_position = None

        if queue_status == "WAITING":
            active_queue = get_active_queue_list()
            target = next(
                (item for item in active_queue if item.entry_id == entry.get("entry_id")),
                None,
            )
            if target is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Queue information is currently unavailable.",
                )

            # Count only WAITING entries ranked ahead. Called and in-consultation
            # entries are not presented as patients still waiting ahead.
            patients_ahead = sum(
                1
                for item in active_queue
                if item.queue_status == "WAITING"
                and item.current_position < target.current_position
            )
            current_position = patients_ahead + 1

        # Do not record the supplied patient ID in the access log.
        get_audit_events_col().insert_one(
            {
                "audit_id": f"AUD-PT-{entry['entry_id']}-{utc_iso_now()}",
                "action": "PATIENT_QUEUE_TRACKING_VIEW",
                "resource_type": "queue_entry",
                "resource_id": entry["entry_id"],
                "user_id": "PATIENT_ID_LOOKUP",
                "timestamp": utc_iso_now(),
                "details": "Minimal patient queue tracking data was requested.",
            }
        )

        return PatientQueueTrackingResponse(
            token_number=int(entry["token_number"]),
            queue_status=queue_status,
            current_position=current_position,
            patients_ahead=patients_ahead,
            department=entry.get("department", "General Medicine"),
            assigned_room=entry.get("assigned_room"),
        )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Patient queue tracking lookup failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Queue information is temporarily unavailable.",
        )


@router.get("", response_model=List[QueueItemResponse], summary="Get active queue list with dynamic policy scheduling")
def list_queue(
    policy: Optional[str] = Query(default=None, pattern="^(FCFS|CONVENTIONAL_PRIORITY|DYNAMIC_HYBRID)$"),
    current_user: UserResponse = Depends(get_current_user),
) -> List[QueueItemResponse]:
    _require_roles(current_user, ALL_STAFF_ROLES)
    return get_active_queue_list(policy_override=policy)


@router.post("", response_model=QueueItemResponse, status_code=status.HTTP_201_CREATED, summary="Enqueue an existing patient encounter")
def enqueue_patient(payload: QueueItemCreate, current_user: UserResponse = Depends(get_current_user)) -> QueueItemResponse:
    _require_roles(current_user, ALL_STAFF_ROLES)
    try:
        return enqueue_encounter(payload)
    except ValueError as val_err:
        raise HTTPException(status_code=404, detail=str(val_err))
    except Exception:
        logger.exception("Unable to enqueue encounter")
        raise HTTPException(status_code=500, detail="Unable to enqueue patient.")


@router.get("/summary", response_model=QueueSeveritySummary, summary="Queue acuity counts and operational summary")
def queue_summary(current_user: UserResponse = Depends(get_current_user)) -> QueueSeveritySummary:
    _require_roles(current_user, ALL_STAFF_ROLES)
    return get_queue_severity_summary()


@router.post("/call-next", response_model=QueueItemResponse, summary="Call next highest-ranked patient")
def call_next(room_number: str = Query(default="OPD Room 1"), current_user: UserResponse = Depends(get_current_user)) -> QueueItemResponse:
    _require_roles(current_user, ALL_STAFF_ROLES)
    try:
        return call_patient(
            room_number=room_number,
            doctor_name=_staff_actor(current_user),
            actor_id=current_user.user_id,
            actor_role=current_user.role,
        )
    except ValueError as val_err:
        message = str(val_err)
        code = 409 if ("Routine OPD call blocked" in message or "No routine OPD patients are currently callable" in message) else 404
        raise HTTPException(status_code=code, detail=message)
    except Exception:
        logger.exception("Unable to call next queue patient")
        raise HTTPException(status_code=500, detail="Unable to call the next patient.")


@router.post("/{entry_id}/call", response_model=QueueItemResponse, summary="Call specific patient by entry ID")
def call_selected_patient(entry_id: str, room_number: str = Query(default="OPD Room 1"), current_user: UserResponse = Depends(get_current_user)) -> QueueItemResponse:
    _require_roles(current_user, ALL_STAFF_ROLES)
    try:
        return call_patient(
            entry_id=entry_id,
            room_number=room_number,
            doctor_name=_staff_actor(current_user),
            actor_id=current_user.user_id,
            actor_role=current_user.role,
        )
    except ValueError as val_err:
        message = str(val_err)
        code = 409 if "Routine OPD call blocked" in message else 404
        raise HTTPException(status_code=code, detail=message)
    except Exception:
        logger.exception("Unable to call selected queue patient")
        raise HTTPException(status_code=500, detail="Unable to call the selected patient.")


@router.post("/{entry_id}/start", response_model=QueueItemResponse, summary="Start doctor consultation")
def start_consultation(entry_id: str, current_user: UserResponse = Depends(get_current_user)) -> QueueItemResponse:
    _require_roles(current_user, CLINICAL_ROLES)
    try:
        return transition_queue_status(
            entry_id,
            "IN_CONSULTATION",
            current_user.user_id,
            actor_role=current_user.role,
        )
    except ValueError as val_err:
        message = str(val_err)
        code = 409 if "Routine OPD call blocked" in message else 400
        raise HTTPException(status_code=code, detail=message)
    except Exception:
        logger.exception("Unable to start consultation for queue entry %s", entry_id)
        raise HTTPException(status_code=500, detail="Unable to start the consultation.")


@router.post("/{entry_id}/complete", response_model=QueueItemResponse, summary="Complete consultation")
def complete_consultation(entry_id: str, current_user: UserResponse = Depends(get_current_user)) -> QueueItemResponse:
    _require_roles(current_user, CLINICAL_ROLES)
    try:
        return transition_queue_status(
            entry_id,
            "COMPLETED",
            current_user.user_id,
            actor_role=current_user.role,
        )
    except ValueError as val_err:
        raise HTTPException(status_code=400, detail=str(val_err))
    except Exception:
        logger.exception("Unable to complete consultation for queue entry %s", entry_id)
        raise HTTPException(status_code=500, detail="Unable to complete the consultation.")


@router.post("/{entry_id}/reconcile", summary="Reconcile a pending queue-to-encounter synchronization")
def reconcile_queue_encounter(entry_id: str, current_user: UserResponse = Depends(get_current_user)):
    """Only Doctor/Admin may retry a pending lifecycle synchronization."""
    _require_roles(current_user, CLINICAL_ROLES)
    try:
        return reconcile_encounter_sync(
            entry_id=entry_id,
            actor_id=current_user.user_id,
            actor_role=current_user.role,
        )
    except ValueError as val_err:
        raise HTTPException(status_code=409, detail=str(val_err))
    except Exception:
        logger.exception("Unable to reconcile encounter synchronization for %s", entry_id)
        raise HTTPException(status_code=500, detail="Unable to reconcile encounter synchronization.")


@router.post("/{entry_id}/override", response_model=QueueItemResponse, summary="Doctor manual priority override")
def override_priority(entry_id: str, payload: QueueOverridePayload, current_user: UserResponse = Depends(get_current_user)) -> QueueItemResponse:
    _require_roles(current_user, CLINICAL_ROLES)
    try:
        return apply_doctor_override(
            entry_id=entry_id,
            payload=payload,
            doctor_id=current_user.user_id,
            actor_role=current_user.role,
        )
    except ValueError as val_err:
        raise HTTPException(status_code=404, detail=str(val_err))
    except Exception:
        logger.exception("Unable to override priority for queue entry %s", entry_id)
        raise HTTPException(status_code=500, detail="Unable to override queue priority.")


@router.get("/config", summary="Get queue policy configuration")
def get_config(current_user: UserResponse = Depends(get_current_user)):
    _require_roles(current_user, ALL_STAFF_ROLES)
    cfg = get_queue_config()
    cfg.pop("_id", None)
    return cfg


@router.post("/config", summary="Update queue policy configuration")
def update_config(payload: QueueConfigPayload, current_user: UserResponse = Depends(get_current_user)):
    _require_roles(current_user, {"Admin"})
    cfg = set_queue_config(payload)
    cfg.pop("_id", None)
    return cfg
