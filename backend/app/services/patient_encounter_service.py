"""Domain Service for Patient Master Records and Clinical Encounters.

Implements verified identity matching, explicit physiological missingness tracking,
and synchronous emergency escalation screening against MongoDB collections.
"""
import uuid
import hashlib
import json
import re
from bson import Regex
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any, Tuple
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.database.mongodb import (
    get_mongodb,
    get_patients_col,
    get_encounters_col,
    get_queue_entries_col,
    get_audit_events_col,
    get_medical_documents_col,
)
from app.schemas.patient_encounter import (
    PatientCreate,
    PatientUpdate,
    PatientResponse,
    EncounterCreate,
    EncounterResponse,
    ConsultationRecordCreate,
    utc_iso_now,
)
from app.services.emergency_screening import run_emergency_screening


def _clean_phone(phone: str) -> str:
    """Normalize phone number by stripping formatting characters."""
    return "".join(ch for ch in str(phone) if ch.isalnum() or ch == "+")


def generate_next_patient_code() -> str:
    """Allocate a unique P-prefixed patient ID using an atomic MongoDB counter.

    The counter is advanced atomically, so concurrent API workers cannot
    allocate the same identifier. Existing patient IDs are scanned when
    advancing the counter to support installations with legacy records.
    """
    patients = get_patients_col()
    highest_existing = 1000

    for record in patients.find(
        {"patient_code": {"$regex": r"^P[0-9]+$"}},
        {"patient_code": 1},
    ):
        code = str(record.get("patient_code", ""))
        suffix = code[1:]
        if suffix.isdigit():
            highest_existing = max(highest_existing, int(suffix))

    counters = get_mongodb()["patient_code_counters"]
    counter_id = "PATIENT_CODE"
    now_iso = utc_iso_now()

    # $max safely seeds/advances the counter to include any pre-existing IDs.
    # Concurrent first-time upserts can race on the built-in unique _id index;
    # the losing worker catches DuplicateKeyError and continues to the atomic
    # increment below.
    try:
        counters.update_one(
            {"_id": counter_id},
            {
                "$max": {"sequence": highest_existing},
                "$setOnInsert": {"created_at": now_iso},
            },
            upsert=True,
        )
    except DuplicateKeyError:
        pass

    allocated = counters.find_one_and_update(
        {"_id": counter_id},
        {
            "$inc": {"sequence": 1},
            "$set": {"updated_at": now_iso},
        },
        return_document=ReturnDocument.AFTER,
    )
    if not allocated or not isinstance(allocated.get("sequence"), int):
        raise RuntimeError("Patient ID counter could not allocate a new identifier.")

    return f"P{allocated['sequence']}"


def register_or_match_patient(payload: PatientCreate) -> Tuple[PatientResponse, bool]:
    """Create a new patient, or return an explicitly selected existing patient.

    A shared phone number is not a reliable patient identifier. Automatic
    phone-only matching is intentionally disabled. Existing profiles may be
    reused only when the caller supplies the selected canonical patient_code
    and the submitted name/contact agree with that profile.

    registration_request_id makes retries safe after an uncertain network or
    downstream failure.
    """
    col = get_patients_col()
    clean_contact = _clean_phone(payload.contact)
    normalized_name = " ".join(payload.full_name.casefold().split())

    def response_for(existing: Dict[str, Any]) -> PatientResponse:
        code = existing["patient_code"]
        enc_count = get_encounters_col().count_documents({"patient_code": code})
        has_docs = get_medical_documents_col().count_documents({"patient_code": code}) > 0
        return PatientResponse(
            patient_code=code,
            full_name=existing["full_name"],
            age=existing["age"],
            gender=existing.get("gender", "Other"),
            contact=existing["contact"],
            emergency_contact=existing.get("emergency_contact"),
            blood_group=existing.get("blood_group"),
            address=existing.get("address"),
            preferred_language=existing.get("preferred_language", "English"),
            accessibility_needs=existing.get("accessibility_needs"),
            identity_verification_status=existing.get("identity_verification_status", "VERIFIED"),
            created_at=existing.get("created_at", utc_iso_now()),
            updated_at=existing.get("updated_at", utc_iso_now()),
            total_encounters=enc_count,
            has_historical_documents=has_docs,
        )

    # A retried registration request returns the exact patient created by its
    # first attempt. Reject accidental reuse of the key with different data.
    request_id = (payload.registration_request_id or "").strip() or None
    if request_id:
        prior_request = col.find_one({"registration_request_id": request_id})
        if prior_request:
            prior_name = " ".join(str(prior_request.get("full_name", "")).casefold().split())
            if (
                prior_name != normalized_name
                or prior_request.get("contact") != clean_contact
                or prior_request.get("age") != payload.age
                or prior_request.get("gender", "Other") != payload.gender
            ):
                raise ValueError(
                    "This registration request ID was already used for different patient details."
                )
            # Repair the audit trail if the original request failed after insert.
            get_audit_events_col().update_one(
                {"action": "PATIENT_REGISTERED", "resource_id": prior_request["patient_code"]},
                {"$setOnInsert": {
                    "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
                    "action": "PATIENT_REGISTERED",
                    "resource_type": "patient",
                    "resource_id": prior_request["patient_code"],
                    "timestamp": prior_request.get("created_at", utc_iso_now()),
                    "details": f"Patient registration recovered for {prior_request['patient_code']}",
                }},
                upsert=True,
            )
            return response_for(prior_request), False

    # Reuse is allowed only by explicit canonical ID selection. A phone number
    # may be shared by family members and must never merge them automatically.
    if payload.patient_code:
        explicit_code = payload.patient_code.strip().upper()
        existing = col.find_one({"patient_code": explicit_code})
        if not existing:
            raise ValueError(f"Selected patient '{explicit_code}' does not exist.")
        existing_name = " ".join(str(existing.get("full_name", "")).casefold().split())
        if existing_name != normalized_name or existing.get("contact") != clean_contact:
            raise ValueError(
                "The selected patient ID does not match the submitted name and contact. "
                "Re-select the correct patient record or register a new patient."
            )
        return response_for(existing), False

    assigned_code = generate_next_patient_code().strip().upper()
    if not __import__("re").fullmatch(r"P[0-9]+", assigned_code):
        raise ValueError("The backend generated an invalid patient identifier.")
    now_iso = utc_iso_now()

    doc = {
        "patient_code": assigned_code,
        "full_name": payload.full_name.strip(),
        "age": payload.age,
        "gender": payload.gender,
        "contact": clean_contact,
        "emergency_contact": payload.emergency_contact,
        "blood_group": payload.blood_group,
        "address": payload.address,
        "preferred_language": payload.preferred_language,
        "accessibility_needs": payload.accessibility_needs,
        "identity_verification_status": payload.identity_verification_status,
        "registration_request_id": request_id,
        "created_at": now_iso,
        "updated_at": now_iso,
    }

    try:
        col.insert_one(doc)
    except DuplicateKeyError:
        # A concurrent retry with the same request ID won the insert.
        if request_id:
            prior_request = col.find_one({"registration_request_id": request_id})
            if prior_request:
                prior_name = " ".join(str(prior_request.get("full_name", "")).casefold().split())
                if (
                    prior_name == normalized_name
                    and prior_request.get("contact") == clean_contact
                    and prior_request.get("age") == payload.age
                    and prior_request.get("gender", "Other") == payload.gender
                ):
                    return response_for(prior_request), False
        raise

    get_audit_events_col().update_one(
        {"action": "PATIENT_REGISTERED", "resource_id": assigned_code},
        {"$setOnInsert": {
            "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
            "action": "PATIENT_REGISTERED",
            "resource_type": "patient",
            "resource_id": assigned_code,
            "timestamp": now_iso,
            "details": f"Registered new patient {payload.full_name} ({assigned_code})",
        }},
        upsert=True,
    )
    return response_for(doc), True


def get_patient_by_code(patient_code: str) -> Optional[PatientResponse]:
    """Retrieve patient record by patient_code."""
    col = get_patients_col()
    doc = col.find_one({"patient_code": patient_code})
    if not doc:
        return None

    enc_count = get_encounters_col().count_documents({"patient_code": patient_code})
    has_docs = get_medical_documents_col().count_documents({"patient_code": patient_code}) > 0

    return PatientResponse(
        patient_code=doc["patient_code"],
        full_name=doc["full_name"],
        age=doc["age"],
        gender=doc.get("gender", "Other"),
        contact=doc["contact"],
        emergency_contact=doc.get("emergency_contact"),
        blood_group=doc.get("blood_group"),
        address=doc.get("address"),
        preferred_language=doc.get("preferred_language", "English"),
        accessibility_needs=doc.get("accessibility_needs"),
        identity_verification_status=doc.get("identity_verification_status", "VERIFIED"),
        created_at=doc.get("created_at", utc_iso_now()),
        updated_at=doc.get("updated_at", utc_iso_now()),
        total_encounters=enc_count,
        has_historical_documents=has_docs,
    )


def search_patients(query: Optional[str] = None, skip: int = 0, limit: int = 50) -> List[PatientResponse]:
    """Search patients by patient_code, name, or phone."""
    col = get_patients_col()
    filter_q: Dict[str, Any] = {}
    if query:
        q = query.strip()
        filter_q = {
            "$or": [
                {"patient_code": Regex(re.escape(q), "i")},
                {"full_name": Regex(re.escape(q), "i")},
                {"contact": Regex(re.escape(q), "i")},
            ]
        }

    cursor = (
        col.find(filter_q)
        .sort([("created_at", -1), ("patient_code", 1)])
        .skip(skip)
        .limit(limit)
    )
    results: List[PatientResponse] = []
    for doc in cursor:
        enc_count = get_encounters_col().count_documents({"patient_code": doc["patient_code"]})
        has_docs = get_medical_documents_col().count_documents({"patient_code": doc["patient_code"]}) > 0
        results.append(PatientResponse(
            patient_code=doc["patient_code"],
            full_name=doc["full_name"],
            age=doc["age"],
            gender=doc.get("gender", "Other"),
            contact=doc["contact"],
            emergency_contact=doc.get("emergency_contact"),
            blood_group=doc.get("blood_group"),
            address=doc.get("address"),
            preferred_language=doc.get("preferred_language", "English"),
            accessibility_needs=doc.get("accessibility_needs"),
            identity_verification_status=doc.get("identity_verification_status", "VERIFIED"),
            created_at=doc.get("created_at", utc_iso_now()),
            updated_at=doc.get("updated_at", utc_iso_now()),
            total_encounters=enc_count,
            has_historical_documents=has_docs,
        ))
    return results



def create_encounter(
    payload: EncounterCreate,
    actor_id: Optional[str] = None,
    actor_role: Optional[str] = None,
) -> EncounterResponse:
    """Create an encounter, run clinical emergency screening, and record staff concerns separately."""

    encounters_col = get_encounters_col()
    request_id = (payload.request_id or "").strip() or None
    request_fingerprint = hashlib.sha256(
        json.dumps(
            payload.model_dump(exclude={"request_id"}),
            sort_keys=True,
            default=str,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    if request_id:
        existing_request = encounters_col.find_one({"request_id": request_id})
        if existing_request:
            if (
                existing_request.get("patient_code") != payload.patient_code
                or existing_request.get("request_fingerprint") != request_fingerprint
            ):
                raise ValueError(
                    "This encounter request ID was already used for a different encounter payload."
                )
            return get_encounter_by_id(existing_request["encounter_id"])

    patient = get_patient_by_code(payload.patient_code)
    if not patient:
        raise ValueError(
            f"Patient with code '{payload.patient_code}' not found."
        )

    staff_escalation_doc = None
    if payload.staff_escalation is not None:
        if not actor_id or not actor_role:
            raise ValueError(
                "Authenticated staff identity is required to submit a staff escalation."
            )
        if actor_role not in {"Doctor", "Receptionist", "Admin"}:
            raise ValueError("This staff role cannot submit an escalation concern.")

        staff_escalation_doc = {
            "concern_type": payload.staff_escalation.concern_type,
            "reason": payload.staff_escalation.reason.strip(),
            "submitted_by_user_id": actor_id,
            "submitted_by_role": actor_role,
            "submitted_at": utc_iso_now(),
            "review_status": "PENDING",
            "reviewed_by_user_id": None,
            "reviewed_at": None,
        }

    vitals_dict = payload.vitals.model_dump(exclude_none=False)

    missingness = {
        "temperature_missing": vitals_dict.get("temperature") is None,
        "heart_rate_missing": vitals_dict.get("heart_rate") is None,
        "respiratory_rate_missing": vitals_dict.get("respiratory_rate") is None,
        "systolic_bp_missing": vitals_dict.get("systolic_bp") is None,
        "diastolic_bp_missing": vitals_dict.get("diastolic_bp") is None,
        "spo2_missing": vitals_dict.get("spo2") is None,
        "blood_sugar_missing": vitals_dict.get("blood_sugar") is None,
        "pain_score_missing": (
            vitals_dict.get("pain_score") is None
            or vitals_dict.get("pain_score") == -1
        ),
        "avpu_missing": payload.avpu is None,
    }

    # Clinical emergency screening remains independent of staff escalation.
    screening = run_emergency_screening(
        vitals=vitals_dict,
        symptoms=payload.symptoms,
        chief_complaint=payload.chief_complaint,
        mental_status=payload.mental_status,
        avpu=payload.avpu,
    )

    now_iso = utc_iso_now()
    enc_id = (
        f"ENC-{datetime.now().strftime('%Y%m%d')}-"
        f"{uuid.uuid4().hex[:6].upper()}"
    )
    encounter_status = (
        "ESCALATED_EMERGENCY"
        if screening.is_emergency
        else "WAITING"
    )

    encounter_doc = {
        "encounter_id": enc_id,
        "request_id": request_id,
        "request_fingerprint": request_fingerprint,
        "patient_code": payload.patient_code,
        "patient_name": patient.full_name,
        "department": payload.department,
        "arrival_time": now_iso,
        "visit_type": payload.visit_type,
        "chief_complaint": payload.chief_complaint,
        "complaint_category": payload.complaint_category or "General",
        "symptom_duration": payload.symptom_duration or "Unknown",
        "symptoms": payload.symptoms,
        "vitals": vitals_dict,
        "missingness_indicators": missingness,
        "measurement_source": payload.measurement_source,
        "mental_status": payload.mental_status,
        "avpu": payload.avpu,
        "is_emergency": screening.is_emergency,
        "escalation_level": screening.escalation_level,
        "escalation_reasons": screening.escalation_reasons,
        "action_required": screening.action_required,
        "status": encounter_status,
        "created_at": now_iso,
        "created_by_user_id": actor_id,
        "created_by_role": actor_role,
        "staff_escalation": staff_escalation_doc,
    }

    try:
        encounters_col.insert_one(encounter_doc)
    except DuplicateKeyError:
        if request_id:
            existing_request = encounters_col.find_one({"request_id": request_id})
            if (
                existing_request
                and existing_request.get("patient_code") == payload.patient_code
                and existing_request.get("request_fingerprint") == request_fingerprint
            ):
                return get_encounter_by_id(existing_request["encounter_id"])
        raise

    audit_event = {
        "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
        "action": "ENCOUNTER_CREATED",
        "resource_type": "encounter",
        "resource_id": enc_id,
        "timestamp": now_iso,
        "user_id": actor_id,
        "user_role": actor_role,
        "details": (
            f"Encounter created for {patient.full_name} "
            f"({payload.patient_code}), clinical_emergency={screening.is_emergency}"
        ),
    }
    get_audit_events_col().update_one(
        {"action": "ENCOUNTER_CREATED", "resource_id": enc_id},
        {"$setOnInsert": audit_event},
        upsert=True,
    )

    if staff_escalation_doc is not None:
        get_audit_events_col().update_one(
            {"action": "STAFF_ESCALATION_RAISED", "resource_id": enc_id},
            {"$setOnInsert": {
                "audit_id": f"AUD-STAFF-ESC-{enc_id}",
                "action": "STAFF_ESCALATION_RAISED",
                "resource_type": "encounter",
                "resource_id": enc_id,
                "user_id": actor_id,
                "user_role": actor_role,
                "timestamp": staff_escalation_doc["submitted_at"],
                "details": (
                    f"Staff concern '{staff_escalation_doc['concern_type']}' "
                    "submitted for clinical review."
                ),
            }},
            upsert=True,
        )

    return EncounterResponse(
        encounter_id=enc_id,
        patient_code=payload.patient_code,
        patient_name=patient.full_name,
        department=payload.department,
        arrival_time=now_iso,
        visit_type=payload.visit_type,
        chief_complaint=payload.chief_complaint,
        complaint_category=encounter_doc["complaint_category"],
        symptom_duration=encounter_doc["symptom_duration"],
        symptoms=payload.symptoms,
        vitals=vitals_dict,
        missingness_indicators=missingness,
        avpu=payload.avpu,
        is_emergency=screening.is_emergency,
        escalation_level=screening.escalation_level,
        escalation_reasons=screening.escalation_reasons,
        action_required=screening.action_required,
        status=encounter_status,
        created_at=now_iso,
        staff_escalation=staff_escalation_doc,
    )


def get_encounter_by_id(
    encounter_id: str,
) -> Optional[EncounterResponse]:
    """Retrieve an encounter, including persisted staff concern and consultation."""
    doc = get_encounters_col().find_one({"encounter_id": encounter_id})
    if not doc:
        return None

    return EncounterResponse(
        encounter_id=doc["encounter_id"],
        patient_code=doc["patient_code"],
        patient_name=doc.get("patient_name", "Unknown"),
        department=doc.get("department", "General Medicine"),
        arrival_time=doc.get("arrival_time", utc_iso_now()),
        visit_type=doc.get("visit_type", "NEW"),
        chief_complaint=doc.get("chief_complaint", ""),
        complaint_category=doc.get("complaint_category", "General"),
        symptom_duration=doc.get("symptom_duration", ""),
        symptoms=doc.get("symptoms", []),
        vitals=doc.get("vitals", {}),
        missingness_indicators=doc.get("missingness_indicators", {}),
        avpu=doc.get("avpu"),
        is_emergency=doc.get("is_emergency", False),
        escalation_level=doc.get("escalation_level", "STANDARD"),
        escalation_reasons=doc.get("escalation_reasons", []),
        action_required=doc.get("action_required", "Standard queue pathway."),
        status=doc.get("status", "WAITING"),
        created_at=doc.get("created_at", utc_iso_now()),
        staff_escalation=doc.get("staff_escalation"),
        consultation=doc.get("consultation"),
    )


def get_encounters_by_patient(
    patient_code: str,
) -> List[EncounterResponse]:
    """Retrieve all historical encounters for a patient, newest first."""
    cursor = (
        get_encounters_col()
        .find({"patient_code": patient_code})
        .sort("arrival_time", -1)
    )

    results: List[EncounterResponse] = []
    for doc in cursor:
        results.append(
            EncounterResponse(
                encounter_id=doc["encounter_id"],
                patient_code=doc["patient_code"],
                patient_name=doc.get("patient_name", "Unknown"),
                department=doc.get("department", "General Medicine"),
                arrival_time=doc.get("arrival_time", utc_iso_now()),
                visit_type=doc.get("visit_type", "NEW"),
                chief_complaint=doc.get("chief_complaint", ""),
                complaint_category=doc.get("complaint_category", "General"),
                symptom_duration=doc.get("symptom_duration", ""),
                symptoms=doc.get("symptoms", []),
                vitals=doc.get("vitals", {}),
                missingness_indicators=doc.get("missingness_indicators", {}),
                avpu=doc.get("avpu"),
                is_emergency=doc.get("is_emergency", False),
                escalation_level=doc.get("escalation_level", "STANDARD"),
                escalation_reasons=doc.get("escalation_reasons", []),
                action_required=doc.get("action_required", "Standard queue pathway."),
                status=doc.get("status", "WAITING"),
                created_at=doc.get("created_at", utc_iso_now()),
                staff_escalation=doc.get("staff_escalation"),
                consultation=doc.get("consultation"),
            )
        )
    return results


def record_consultation(
    encounter_id: str,
    payload: ConsultationRecordCreate,
    actor_id: Optional[str] = None,
    actor_role: Optional[str] = None,
) -> EncounterResponse:
    """
    Persist consultation documentation and complete its linked queue entry.

    The three durable writes are intentionally recoverable without a MongoDB
    transaction: (1) documentation + PENDING marker, (2) queue completion,
    (3) encounter finalization. The initiating actor is retained in the marker
    so a later retry cannot rewrite audit attribution.
    """
    encounters = get_encounters_col()
    queues = get_queue_entries_col()
    audits = get_audit_events_col()

    entry_id = payload.queue_entry_id
    now_iso = utc_iso_now()

    encounter = encounters.find_one({"encounter_id": encounter_id})
    if not encounter:
        raise ValueError(f"Encounter '{encounter_id}' not found.")

    queue = queues.find_one({"entry_id": entry_id})
    if not queue:
        raise ValueError(f"Queue entry '{entry_id}' not found.")

    if queue.get("encounter_id") != encounter_id:
        raise ValueError("Queue entry does not belong to this encounter.")
    if queue.get("patient_code") != encounter.get("patient_code"):
        raise ValueError("Queue and encounter patient identities do not match.")
    if encounter.get("last_queue_entry_id") != entry_id:
        raise ValueError("Queue entry is not the encounter's active consultation.")

    consultation = {
        "queue_entry_id": entry_id,
        "doctor_name": payload.doctor_name,
        "diagnosis": payload.diagnosis,
        "prescription": [
            item.model_dump(exclude_none=True) for item in payload.prescription
        ],
        "doctor_notes": payload.doctor_notes,
        "follow_up_date": payload.follow_up_date,
    }
    compared_fields = tuple(consultation.keys())
    completion = encounter.get("consultation_completion") or {}
    existing = encounter.get("consultation")

    def ensure_audit(completion_record: dict) -> None:
        initiating_actor_id = completion_record.get("initiated_by_user_id")
        initiating_actor_role = completion_record.get("initiated_by_role")
        audits.update_one(
            {"audit_id": f"AUD-CONSULT-{entry_id}"},
            {
                "$setOnInsert": {
                    "audit_id": f"AUD-CONSULT-{entry_id}",
                    "action": "CONSULTATION_COMPLETED",
                    "resource_type": "encounter",
                    "resource_id": encounter_id,
                    "user_id": initiating_actor_id,
                    "user_role": initiating_actor_role,
                    "timestamp": completion_record.get("completed_at") or now_iso,
                    "details": (
                        f"Consultation documentation saved and queue entry "
                        f"{entry_id} completed."
                    ),
                }
            },
            upsert=True,
        )

    def same_documentation(saved: Optional[dict]) -> bool:
        return bool(saved) and all(
            saved.get(key) == consultation.get(key) for key in compared_fields
        )

    # A completed retry must also repair an audit write that failed after the
    # clinical records were committed.
    if completion.get("state") == "COMPLETED":
        if (
            completion.get("queue_entry_id") == entry_id
            and same_documentation(existing)
            and queue.get("queue_status") == "COMPLETED"
            and encounter.get("status") == "COMPLETED"
        ):
            ensure_audit(completion)
            result = get_encounter_by_id(encounter_id)
            if result:
                return result
            raise RuntimeError("Completed encounter could not be retrieved.")
        raise ValueError("A different consultation has already been completed.")

    if completion.get("state") == "PENDING":
        if completion.get("queue_entry_id") != entry_id:
            raise ValueError("Another consultation completion is pending.")
        if not same_documentation(existing):
            raise ValueError(
                "A pending consultation exists with different documentation."
            )
        # Actor attribution is immutable after the first durable write.
        initiating_actor_id = completion.get("initiated_by_user_id")
        initiating_actor_role = completion.get("initiated_by_role")
    else:
        if existing:
            raise ValueError("Consultation documentation already exists.")
        if queue.get("queue_status") != "IN_CONSULTATION":
            raise ValueError("Queue entry must be IN_CONSULTATION before completion.")
        if encounter.get("status") != "WITH_DOCTOR":
            raise ValueError("Encounter must be WITH_DOCTOR before completion.")

        initiating_actor_id = actor_id
        initiating_actor_role = actor_role

        saved = encounters.update_one(
            {
                "encounter_id": encounter_id,
                "patient_code": encounter["patient_code"],
                "status": "WITH_DOCTOR",
                "last_queue_entry_id": entry_id,
                "consultation": {"$exists": False},
                "consultation_completion": {"$exists": False},
            },
            {
                "$set": {
                    "consultation": {**consultation, "recorded_at": now_iso},
                    "consultation_completion": {
                        "state": "PENDING",
                        "queue_entry_id": entry_id,
                        "started_at": now_iso,
                        "initiated_by_user_id": initiating_actor_id,
                        "initiated_by_role": initiating_actor_role,
                    },
                    "updated_at": now_iso,
                }
            },
        )
        if saved.modified_count != 1:
            raise ValueError(
                "Encounter changed during submission. Refresh and review it."
            )

    if queue.get("queue_status") == "IN_CONSULTATION":
        queue_result = queues.update_one(
            {
                "entry_id": entry_id,
                "encounter_id": encounter_id,
                "patient_code": encounter["patient_code"],
                "queue_status": "IN_CONSULTATION",
            },
            {
                "$set": {
                    "queue_status": "COMPLETED",
                    "completed_at": now_iso,
                    "updated_at": now_iso,
                }
            },
        )
        if queue_result.modified_count != 1:
            raise RuntimeError(
                "Consultation is saved as PENDING, but the queue could not "
                "be completed. Retry the same submission to resume safely."
            )
    elif queue.get("queue_status") != "COMPLETED":
        raise ValueError(
            "Pending consultation cannot resume because the queue is in "
            f"'{queue.get('queue_status')}' status."
        )

    # Compare-and-set includes WITH_DOCTOR so a separate status change cannot
    # be overwritten by a delayed consultation retry.
    finalized = encounters.update_one(
        {
            "encounter_id": encounter_id,
            "patient_code": encounter["patient_code"],
            "status": "WITH_DOCTOR",
            "last_queue_entry_id": entry_id,
            "consultation_completion.state": "PENDING",
            "consultation_completion.queue_entry_id": entry_id,
        },
        {
            "$set": {
                "status": "COMPLETED",
                "completed_at": now_iso,
                "consultation_completion.state": "COMPLETED",
                "consultation_completion.completed_at": now_iso,
                "updated_at": now_iso,
            }
        },
    )
    if finalized.modified_count != 1:
        raise RuntimeError(
            "Queue is completed and consultation is saved, but encounter "
            "finalization is pending or the encounter changed independently. "
            "Review the encounter before retrying."
        )

    completed_record = {
        "initiated_by_user_id": initiating_actor_id,
        "initiated_by_role": initiating_actor_role,
        "completed_at": now_iso,
    }
    ensure_audit(completed_record)

    result = get_encounter_by_id(encounter_id)
    if not result:
        raise RuntimeError("Completed encounter could not be retrieved.")
    return result
