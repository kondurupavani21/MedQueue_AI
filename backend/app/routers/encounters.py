"""Clinical Encounters and Vitals Intake Router with role-based access control."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.routers.auth import get_current_user
from app.schemas.auth import UserResponse
from app.schemas.patient_encounter import (
    EncounterCreate,
    EncounterResponse,
    ConsultationRecordCreate,
)
from app.services.patient_encounter_service import (
    create_encounter,
    get_encounter_by_id,
    record_consultation,
)

logger = logging.getLogger("medqueue.routers.encounters")

router = APIRouter(prefix="/encounters", tags=["Encounters & Clinical Intake"])

CLINICAL_ROLES = {"Doctor", "Admin"}
INTAKE_ROLES = {"Doctor", "Receptionist", "Admin"}


def _require_role(current_user: UserResponse, allowed_roles: set[str]) -> None:
    """Reject users whose authenticated role is not allowed for this operation."""
    if current_user.role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account role is not permitted to perform this operation.",
        )


@router.post(
    "",
    response_model=EncounterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create clinical encounter with synchronous emergency screening",
    description=(
        "Doctors and administrators may create routine encounters. Receptionists "
        "may submit an encounter only with a staff urgent-review/emergency concern. "
        "Clinical emergency screening runs independently."
    ),
)
def create_clinical_encounter(
    payload: EncounterCreate,
    current_user: UserResponse = Depends(get_current_user),
) -> EncounterResponse:
    """Create an encounter; receptionist submissions must include a staff concern."""
    _require_role(current_user, INTAKE_ROLES)

    if current_user.role == "Receptionist" and payload.staff_escalation is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Receptionists may create an encounter only when submitting "
                "a staff urgent-review or possible-emergency concern."
            ),
        )

    try:
        return create_encounter(
            payload=payload,
            actor_id=current_user.user_id,
            actor_role=current_user.role,
        )
    except ValueError as val_err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(val_err),
        ) from val_err
    except Exception:
        logger.exception(
            "Unable to create encounter (requested by user_id=%s)",
            current_user.user_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create clinical encounter.",
        )


@router.get(
    "/{encounter_id}",
    response_model=EncounterResponse,
    summary="Get encounter details",
    description="Fetch complete clinical encounter details. Doctor/Admin access only.",
)
def get_encounter(
    encounter_id: str,
    current_user: UserResponse = Depends(get_current_user),
) -> EncounterResponse:
    """Retrieve encounter details by encounter_id for authorized clinical staff."""
    _require_role(current_user, CLINICAL_ROLES)

    encounter = get_encounter_by_id(encounter_id)
    if not encounter:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Encounter '{encounter_id}' not found.",
        )
    return encounter


@router.post(
    "/{encounter_id}/consultation",
    response_model=EncounterResponse,
    summary="Save consultation documentation and complete encounter",
    description=(
        "Persists clinician-entered diagnosis, prescription, notes, and follow-up "
        "date, then completes the linked queue entry. Doctor/Admin access only."
    ),
)
def submit_consultation(
    encounter_id: str,
    payload: ConsultationRecordCreate,
    current_user: UserResponse = Depends(get_current_user),
) -> EncounterResponse:
    """Save consultation using the authenticated clinician as the audit actor."""
    _require_role(current_user, CLINICAL_ROLES)

    # Do not trust the doctor_name supplied by the browser. Persist the
    # authenticated account's name and stable user_id instead.
    trusted_payload = payload.model_copy(
        update={"doctor_name": current_user.full_name}
    )

    try:
        return record_consultation(
            encounter_id=encounter_id,
            payload=trusted_payload,
            actor_id=current_user.user_id,
            actor_role=current_user.role,
        )
    except ValueError as val_err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(val_err),
        ) from val_err
    except RuntimeError as runtime_err:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(runtime_err),
        ) from runtime_err
    except Exception:
        logger.exception(
            "Unable to save consultation for encounter_id=%s (user_id=%s)",
            encounter_id,
            current_user.user_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save consultation.",
        )
