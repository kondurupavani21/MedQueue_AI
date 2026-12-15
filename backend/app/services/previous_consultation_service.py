"""Service managing patient-reported and extracted previous consultations."""
import uuid
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from app.database.mongodb import (
    get_previous_consultations_col,
    get_patients_col,
    get_audit_events_col,
    get_encounters_col,
)
from app.schemas.previous_consultation import (
    PreviousConsultationCreate,
    PreviousConsultationUpdate,
    PreviousConsultationResponse,
    utc_iso_now,
)


def create_previous_consultation(
    payload: PreviousConsultationCreate,
    entered_by: Optional[str] = None,
) -> PreviousConsultationResponse:
    """Record an external previous consultation for a patient."""
    patient = get_patients_col().find_one({"patient_code": payload.patient_code})
    if not patient:
        raise ValueError(f"Patient with code '{payload.patient_code}' not found.")

    if payload.encounter_id:
        encounter = get_encounters_col().find_one({"encounter_id": payload.encounter_id})
        if not encounter:
            raise ValueError(f"Encounter '{payload.encounter_id}' not found.")
        encounter_patient = encounter.get("patient_code") or encounter.get("patient_id")
        if encounter_patient != payload.patient_code:
            raise ValueError("The supplied encounter does not belong to this patient.")

    cid = f"PCON-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    now_iso = utc_iso_now()

    doc = {
        "consultation_id": cid,
        "patient_code": payload.patient_code,
        "encounter_id": payload.encounter_id,
        "facility_name": payload.facility_name,
        "doctor_name": payload.doctor_name,
        "consultation_date": payload.consultation_date,
        "previous_symptoms": payload.previous_symptoms or [],
        "previous_diagnosis": payload.previous_diagnosis,
        "previous_investigations": payload.previous_investigations or [],
        "treatment_prescribed": payload.treatment_prescribed,
        "medicines_taken": payload.medicines_taken or [],
        "duration_of_treatment": payload.duration_of_treatment,
        "treatment_response": payload.treatment_response or "UNCHANGED",
        "side_effects_reported": payload.side_effects_reported,
        "source_provenance": payload.source_provenance or "PATIENT_REPORTED",
        "is_verified": False,
        "verified_by": None,
        "verified_at": None,
        "notes": payload.notes,
        "created_at": now_iso,
        "updated_at": now_iso,
    }

    get_previous_consultations_col().insert_one(doc)

    # Log audit event
    get_audit_events_col().insert_one({
        "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
        "action": "PREVIOUS_CONSULTATION_RECORDED",
        "resource_type": "previous_consultation",
        "resource_id": cid,
        "user_id": entered_by,
        "timestamp": now_iso,
        "details": f"Recorded previous consultation at {payload.facility_name or 'external facility'} for {payload.patient_code}",
    })

    return PreviousConsultationResponse(**doc)


def get_patient_previous_consultations(patient_code: str) -> List[PreviousConsultationResponse]:
    """Retrieve all external previous consultations recorded for a patient."""
    col = get_previous_consultations_col()
    cursor = col.find({"patient_code": patient_code}).sort("consultation_date", -1)
    results: List[PreviousConsultationResponse] = []
    for doc in cursor:
        results.append(PreviousConsultationResponse(
            consultation_id=doc["consultation_id"],
            patient_code=doc["patient_code"],
            encounter_id=doc.get("encounter_id"),
            facility_name=doc.get("facility_name"),
            doctor_name=doc.get("doctor_name"),
            consultation_date=doc.get("consultation_date"),
            previous_symptoms=doc.get("previous_symptoms", []),
            previous_diagnosis=doc.get("previous_diagnosis"),
            previous_investigations=doc.get("previous_investigations", []),
            treatment_prescribed=doc.get("treatment_prescribed"),
            medicines_taken=doc.get("medicines_taken", []),
            duration_of_treatment=doc.get("duration_of_treatment"),
            treatment_response=doc.get("treatment_response", "UNCHANGED"),
            side_effects_reported=doc.get("side_effects_reported"),
            source_provenance=doc.get("source_provenance", "PATIENT_REPORTED"),
            is_verified=doc.get("is_verified", False),
            verified_by=doc.get("verified_by"),
            verified_at=doc.get("verified_at"),
            notes=doc.get("notes"),
            created_at=doc.get("created_at", utc_iso_now()),
            updated_at=doc.get("updated_at", utc_iso_now()),
        ))
    return results


def get_previous_consultation_by_id(consultation_id: str) -> Optional[PreviousConsultationResponse]:
    """Retrieve previous consultation by ID."""
    col = get_previous_consultations_col()
    doc = col.find_one({"consultation_id": consultation_id})
    if not doc:
        return None
    return PreviousConsultationResponse(
        consultation_id=doc["consultation_id"],
        patient_code=doc["patient_code"],
        encounter_id=doc.get("encounter_id"),
        facility_name=doc.get("facility_name"),
        doctor_name=doc.get("doctor_name"),
        consultation_date=doc.get("consultation_date"),
        previous_symptoms=doc.get("previous_symptoms", []),
        previous_diagnosis=doc.get("previous_diagnosis"),
        previous_investigations=doc.get("previous_investigations", []),
        treatment_prescribed=doc.get("treatment_prescribed"),
        medicines_taken=doc.get("medicines_taken", []),
        duration_of_treatment=doc.get("duration_of_treatment"),
        treatment_response=doc.get("treatment_response", "UNCHANGED"),
        side_effects_reported=doc.get("side_effects_reported"),
        source_provenance=doc.get("source_provenance", "PATIENT_REPORTED"),
        is_verified=doc.get("is_verified", False),
        verified_by=doc.get("verified_by"),
        verified_at=doc.get("verified_at"),
        notes=doc.get("notes"),
        created_at=doc.get("created_at", utc_iso_now()),
        updated_at=doc.get("updated_at", utc_iso_now()),
    )


def update_previous_consultation(
    consultation_id: str,
    payload: PreviousConsultationUpdate,
    verifier_id: Optional[str] = None,
) -> PreviousConsultationResponse:
    """Update fields or verify an existing previous consultation record."""
    col = get_previous_consultations_col()
    doc = col.find_one({"consultation_id": consultation_id})
    if not doc:
        raise ValueError(f"Previous consultation '{consultation_id}' not found.")

    now_iso = utc_iso_now()
    updates: Dict[str, Any] = {"updated_at": now_iso}
    submitted = payload.model_dump(exclude_unset=True)
    verification_requested = submitted.pop("is_verified", None)
    submitted.pop("verification_notes", None)

    clinical_fields = {
        "facility_name", "doctor_name", "consultation_date", "previous_symptoms",
        "previous_diagnosis", "previous_investigations", "treatment_prescribed",
        "medicines_taken", "duration_of_treatment", "treatment_response",
        "response_to_treatment", "side_effects_reported", "notes",
    }
    clinical_content_changed = any(
        key in clinical_fields and doc.get(key) != value
        for key, value in submitted.items()
    )
    updates.update(submitted)

    if clinical_content_changed:
        # Any edit to verified clinical content invalidates the previous review.
        updates.update({
            "is_verified": False,
            "verified_by": None,
            "verified_at": None,
            "source_provenance": "PATIENT_REPORTED",
        })

    if verification_requested is True:
        if not verifier_id:
            raise ValueError("Authenticated clinician identity is required for verification.")
        updates.update({
            "is_verified": True,
            "verified_by": verifier_id,
            "verified_at": now_iso,
            "source_provenance": "CLINICIAN_VERIFIED",
        })
    elif verification_requested is False:
        updates.update({
            "is_verified": False,
            "verified_by": None,
            "verified_at": None,
            "source_provenance": "PATIENT_REPORTED",
        })

    col.update_one({"consultation_id": consultation_id}, {"$set": updates})

    # Log audit event
    get_audit_events_col().insert_one({
        "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
        "action": "PREVIOUS_CONSULTATION_UPDATED",
        "resource_type": "previous_consultation",
        "resource_id": consultation_id,
        "timestamp": now_iso,
        "details": f"Updated previous consultation {consultation_id} by {verifier_id or 'staff'}",
    })

    return get_previous_consultation_by_id(consultation_id)


def delete_previous_consultation(
    consultation_id: str,
    deleted_by: Optional[str] = None,
) -> bool:
    """Delete an external previous consultation record and write an audit event."""
    col = get_previous_consultations_col()
    existing = col.find_one({"consultation_id": consultation_id})
    if not existing:
        return False

    res = col.delete_one({"consultation_id": consultation_id})
    if res.deleted_count:
        now_iso = utc_iso_now()
        get_audit_events_col().insert_one({
            "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
            "action": "PREVIOUS_CONSULTATION_DELETED",
            "user_id": deleted_by,
            "resource_type": "previous_consultation",
            "resource_id": consultation_id,
            "timestamp": now_iso,
            "details": (
                f"Deleted previous consultation {consultation_id} "
                f"for patient {existing.get('patient_code')}"
            ),
        })
    return res.deleted_count > 0
