
"""Patient master profile and registration router (MongoDB-backed)."""

import logging
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.routers.auth import require_doctor, require_role
from app.schemas.auth import UserResponse
from app.schemas.patient_encounter import (
    EncounterResponse,
    PatientCreate,
    PatientResponse,
)
from app.services.patient_encounter_service import (
    get_encounters_by_patient,
    get_patient_by_code,
    register_or_match_patient,
    search_patients,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/patients", tags=["Patients"])

# Receptionists can perform patient administration, while Doctors can also
# access these routes. Admin is permitted by the shared require_role helper.
require_patient_staff = require_role(["Doctor", "Receptionist"])


@router.post(
    "",
    response_model=PatientResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new patient or return an existing matched profile",
    description=(
        "Registers a new patient or matches an existing profile using the "
        "explicit patient code supplied for returning-patient registration. "
        "A phone number alone is not used to merge patient identities. "
        "Requires an authenticated Doctor, Receptionist, or Admin."
    ),
)
def register_patient(
    payload: PatientCreate,
    current_user: UserResponse = Depends(require_patient_staff),
) -> PatientResponse:
    """Register a new patient or retrieve an explicitly matched profile."""
    try:
        patient, _is_new = register_or_match_patient(payload)
        return patient
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception:
        logger.exception("Patient registration failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process patient registration.",
        )


@router.get(
    "",
    response_model=List[PatientResponse],
    summary="Search patient directory",
    description=(
        "Search patient records by name, phone contact, or patient ID code. "
        "Requires an authenticated Doctor, Receptionist, or Admin."
    ),
)
def list_patients(
    query: Optional[str] = Query(
        default=None,
        description="Search term for name, contact, or patient ID",
    ),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: UserResponse = Depends(require_patient_staff),
) -> List[PatientResponse]:
    """Search and paginate patient master records."""
    return search_patients(query=query, skip=skip, limit=limit)


@router.get(
    "/{patient_id}",
    response_model=PatientResponse,
    summary="Get patient profile by code",
    description=(
        "Fetch a patient's demographic and encounter metadata. "
        "Requires an authenticated Doctor, Receptionist, or Admin."
    ),
)
def get_patient(
    patient_id: str,
    current_user: UserResponse = Depends(require_patient_staff),
) -> PatientResponse:
    """Fetch a patient profile by patient code."""
    patient = get_patient_by_code(patient_id)
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{patient_id}' not found.",
        )
    return patient


@router.get(
    "/{patient_id}/encounters",
    response_model=List[EncounterResponse],
    summary="Get all historical encounters for a patient",
    description=(
        "Fetches the clinical visit history and intake vitals for a patient. "
        "Requires an authenticated Doctor or Admin."
    ),
)
def list_patient_encounters(
    patient_id: str,
    current_user: UserResponse = Depends(require_doctor),
) -> List[EncounterResponse]:
    """Retrieve historical encounters for a patient; Doctor/Admin only."""
    patient = get_patient_by_code(patient_id)
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{patient_id}' not found.",
        )
    return get_encounters_by_patient(patient_id)
