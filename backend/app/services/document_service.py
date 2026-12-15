"""Service managing medical document uploads, OCR execution, patient matching, and staff verification."""
import os
import uuid
import hashlib
import time
import copy
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple
from app.core.config import settings
from app.database.mongodb import (
    get_medical_documents_col,
    get_medical_history_col,
    get_audit_events_col,
    get_patients_col,
    get_encounters_col,
    get_document_extractions_col,
)
from app.schemas.medical_document import (
    DocumentResponse,
    DocumentVerifyPayload,
    ExtractedFieldItem,
    ExtractedLabItem,
    ExtractedMedicationItem,
)
from app.services.ocr_service import extract_clinical_text, parse_clinical_entities

UPLOAD_BASE = Path(__file__).resolve().parent.parent.parent / settings.UPLOAD_DIR


def utc_iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()




def _sync_document_extraction(document: Dict[str, Any], updated_at: Optional[str] = None) -> None:
    """Upsert the normalized OCR projection using the document as the source of truth."""
    get_document_extractions_col().update_one(
        {"document_id": document["document_id"]},
        {"$set": {
            "document_id": document["document_id"],
            "patient_code": document["patient_code"],
            "encounter_id": document.get("encounter_id"),
            "extracted_text": document.get("extracted_text", ""),
            "extracted_fields": document.get("extracted_fields", []),
            "extracted_labs": document.get("extracted_labs", []),
            "extracted_medications": document.get("extracted_medications", []),
            "ocr_engine": document.get("ocr_engine"),
            "ocr_processing_status": document.get("ocr_processing_status"),
            "ocr_duration_ms": document.get("ocr_duration_ms"),
            "parsing_duration_ms": document.get("parsing_duration_ms"),
            "total_processing_duration_ms": document.get("total_processing_duration_ms"),
            "verification_status": document.get("verification_status", "PENDING_REVIEW"),
            "field_corrections": document.get("field_corrections", {}),
            "updated_at": updated_at or document.get("updated_at") or document.get("upload_timestamp"),
        }},
        upsert=True,
    )


def _detect_mime_type(file_bytes: bytes, filename: str) -> str:
    """Identify mime-type using magic bytes inspection and file extension."""
    if file_bytes.startswith(b"%PDF-"):
        return "application/pdf"
    elif file_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    elif file_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    elif file_bytes.startswith(b"RIFF") and file_bytes[8:12] == b"WEBP":
        return "image/webp"
    elif file_bytes.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff"
    elif file_bytes.startswith(b"BM"):
        return "image/bmp"
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".txt":
        return "text/plain"
    elif ext == ".pdf":
        return "application/pdf"
    elif ext in [".jpg", ".jpeg"]:
        return "image/jpeg"
    elif ext == ".png":
        return "image/png"
    elif ext == ".webp":
        return "image/webp"
    elif ext in {".tif", ".tiff"}:
        return "image/tiff"
    elif ext == ".bmp":
        return "image/bmp"
    return "application/octet-stream"


def _check_patient_identity_match(
    extracted_fields: List[ExtractedFieldItem],
    patient: Dict[str, Any],
) -> Tuple[str, Optional[str], Optional[str]]:
    """Conservative identity check; external hospital IDs are not MedQueue IDs."""
    registered_name = " ".join((patient.get("full_name") or "").casefold().split())
    registered_code = str(patient.get("patient_code") or "").strip().casefold()
    detected_name = None
    detected_external_id = None

    for field in extracted_fields:
        if field.field_name == "patient_name":
            detected_name = field.extracted_value.strip()
        elif field.field_name == "external_patient_id":
            detected_external_id = field.extracted_value.strip()

    # Only an exact MedQueue patient-code match is authoritative as an ID match.
    if detected_external_id and registered_code and detected_external_id.casefold() == registered_code:
        return "MATCHED", "Exact MedQueue patient identifier match.", detected_name

    # A foreign hospital MRN/UHID is expected to differ from the MedQueue code.
    # Do not call it a mismatch; require clinician confirmation.
    if detected_external_id and registered_code:
        if not detected_name:
            return "UNCERTAIN", "External hospital identifier differs from MedQueue patient code; clinician identity confirmation required.", None
        normalized_detected = " ".join(detected_name.casefold().split())
        if registered_name and normalized_detected == registered_name:
            return "UNCERTAIN", "Patient name matches, but the external hospital identifier is not a MedQueue patient code; clinician confirmation required.", detected_name
        return "UNCERTAIN", "External hospital identifier differs from MedQueue patient code; compare the document identity and confirm clinically.", detected_name

    if not detected_name:
        return "UNCERTAIN", "No patient identifier/name detected. Clinician must confirm identity.", None

    normalized_detected = " ".join(detected_name.casefold().split())
    if registered_name and normalized_detected == registered_name:
        return "MATCHED", "Exact patient name match; document remains subject to clinician verification.", detected_name

    reg_tokens = {token for token in registered_name.split() if len(token) > 1}
    det_tokens = {token for token in normalized_detected.split() if len(token) > 1}
    if reg_tokens.intersection(det_tokens):
        return "UNCERTAIN", "Only partial name overlap found; manual patient identity confirmation is required.", detected_name

    return "MISMATCH", f"Document patient name '{detected_name}' does not match the selected patient.", detected_name


def save_and_process_document(
    patient_code: str,
    file_bytes: bytes,
    filename: str,
    document_type: str = "PRESCRIPTION",
    encounter_id: Optional[str] = None,
    source_facility: Optional[str] = None,
    source_doctor: Optional[str] = None,
) -> DocumentResponse:
    """Save raw document securely, execute OCR/extraction, check identity matching, and record audit event."""
    # 1. Ensure patient exists and, when supplied, encounter belongs to that patient.
    patient = get_patients_col().find_one({"patient_code": patient_code})
    if not patient:
        raise ValueError(f"Patient with code '{patient_code}' not found.")

    if encounter_id:
        encounter = get_encounters_col().find_one({"encounter_id": encounter_id})
        if not encounter:
            raise ValueError(f"Encounter with ID '{encounter_id}' not found.")
        if encounter.get("patient_code") != patient_code:
            raise ValueError("Encounter does not belong to the selected patient.")

    # 2. File size validation
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(file_bytes) > max_bytes:
        raise ValueError(f"File exceeds maximum allowed upload size of {settings.MAX_UPLOAD_SIZE_MB} MB.")

    # 3. MIME type inspection
    mime_type = _detect_mime_type(file_bytes, filename)
    allowed_mimes = {
        "application/pdf", "image/png", "image/jpeg", "image/webp",
        "image/tiff", "image/bmp", "text/plain",
    }
    if mime_type not in allowed_mimes:
        raise ValueError(f"Unsupported file format '{mime_type}'. Supported formats: PDF, PNG, JPEG, TXT.")

    # 4. Safe server-side storage filename
    patient_dir = UPLOAD_BASE / patient_code
    patient_dir.mkdir(parents=True, exist_ok=True)

    file_ext = os.path.splitext(filename)[1].lower() or ".bin"
    file_hash = hashlib.sha256(file_bytes).hexdigest()[:12]
    clean_storage_filename = f"{uuid.uuid4().hex[:8]}_{file_hash}{file_ext}"
    file_path = str(patient_dir / clean_storage_filename)

    with open(file_path, "wb") as f:
        f.write(file_bytes)

    # 5. Execute OCR / Direct Text Extraction with stage-level timing.
    processing_started = time.perf_counter()
    ocr_started = time.perf_counter()
    raw_text, ocr_engine, meta = extract_clinical_text(file_path, filename)
    ocr_duration_ms = round((time.perf_counter() - ocr_started) * 1000, 2)

    parsing_started = time.perf_counter()
    extracted_fields, extracted_labs, extracted_meds = parse_clinical_entities(raw_text)
    parsing_duration_ms = round((time.perf_counter() - parsing_started) * 1000, 2)
    total_processing_duration_ms = round(
        (time.perf_counter() - processing_started) * 1000, 2
    )

    # 6. Patient Identity Matching Check
    id_status, id_details, det_name = _check_patient_identity_match(extracted_fields, patient)

    # 7. Document metadata extraction
    doc_date = None
    fac_name = source_facility
    doc_name = source_doctor
    has_uncertain = any(f.is_uncertain for f in extracted_fields) or any(m.is_uncertain for m in extracted_meds)

    for field in extracted_fields:
        if field.field_name == "document_date" and not doc_date:
            doc_date = field.extracted_value
        elif field.field_name == "facility_name" and not fac_name:
            fac_name = field.extracted_value
        elif field.field_name == "doctor_name" and not doc_name:
            doc_name = field.extracted_value

    # If identity is uncertain or mismatched, require manual verification
    initial_verif_status = "NEEDS_REVIEW" if id_status in ["UNCERTAIN", "MISMATCH"] else "PENDING_REVIEW"

    doc_id = f"DOC-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    now_iso = utc_iso_now()

    doc_record = {
        "document_id": doc_id,
        "patient_code": patient_code,
        "encounter_id": encounter_id,
        "filename": filename,
        "stored_file_path": file_path,
        "file_type": file_ext,
        "mime_type": mime_type,
        "file_size": len(file_bytes),
        "document_category": document_type.upper(),
        "document_type": document_type.upper(),
        "document_date": doc_date,
        "source_facility": fac_name,
        "source_doctor": doc_name,
        "upload_timestamp": now_iso,
        "ocr_engine": ocr_engine,
        "ocr_processing_status": meta.get("extraction_status", "FAILED"),
        "ocr_duration_ms": ocr_duration_ms,
        "parsing_duration_ms": parsing_duration_ms,
        "total_processing_duration_ms": total_processing_duration_ms,
        "ocr_metadata": meta,
        "identity_match_status": id_status,
        "identity_match_details": id_details,
        "detected_patient_name": det_name,
        "has_uncertain_fields": has_uncertain or meta.get("extraction_status") != "EXTRACTED",
        "error_message": meta.get("extraction_error"),
        "extracted_text": raw_text,
        "extracted_fields": [f.model_dump() for f in extracted_fields],
        "extracted_labs": [l.model_dump() for l in extracted_labs],
        "extracted_medications": [m.model_dump() for m in extracted_meds],
        "verification_status": initial_verif_status,
        "reviewer_id": None,
        "reviewed_at": None,
        "reviewer_notes": None,
    }

    get_medical_documents_col().insert_one(doc_record)

    # Also persist to dedicated document_extractions collection
    _sync_document_extraction(doc_record, updated_at=now_iso)

    # Audit event logging
    get_audit_events_col().insert_one({
        "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
        "action": "DOCUMENT_UPLOADED",
        "resource_type": "medical_document",
        "resource_id": doc_id,
        "timestamp": now_iso,
        "details": f"Uploaded document '{filename}' for patient {patient_code}, category={document_type}, match={id_status}",
    })

    return DocumentResponse(
        document_id=doc_id,
        patient_code=patient_code,
        encounter_id=encounter_id,
        filename=filename,
        file_type=file_ext,
        mime_type=mime_type,
        file_size=len(file_bytes),
        document_category=document_type.upper(),
        document_type=document_type.upper(),
        document_date=doc_date,
        source_facility=fac_name,
        source_doctor=doc_name,
        upload_timestamp=now_iso,
        ocr_engine=ocr_engine,
        ocr_processing_status=meta.get("extraction_status", "FAILED"),
        ocr_duration_ms=ocr_duration_ms,
        parsing_duration_ms=parsing_duration_ms,
        total_processing_duration_ms=total_processing_duration_ms,
        identity_match_status=id_status,
        identity_match_details=id_details,
        detected_patient_name=det_name,
        has_uncertain_fields=has_uncertain or meta.get("extraction_status") != "EXTRACTED",
        error_message=meta.get("extraction_error"),
        extracted_text=raw_text,
        extracted_fields=extracted_fields,
        extracted_labs=extracted_labs,
        extracted_medications=extracted_meds,
        verification_status=initial_verif_status,
    )


def get_patient_documents(patient_code: str) -> List[DocumentResponse]:
    """Retrieve all uploaded documents for a patient."""
    col = get_medical_documents_col()
    cursor = col.find({"patient_code": patient_code}).sort("upload_timestamp", -1)
    results: List[DocumentResponse] = []
    for doc in cursor:
        results.append(_to_document_response(doc))
    return results


def get_document_by_id(document_id: str) -> Optional[DocumentResponse]:
    """Retrieve document details by document_id."""
    col = get_medical_documents_col()
    doc = col.find_one({"document_id": document_id})
    if not doc:
        return None
    return _to_document_response(doc)


def get_document_content_preview(document_id: str) -> Dict[str, Any]:
    """Return sanitized extracted text, lab values, and structured fields for doctor inspection."""
    doc = get_medical_documents_col().find_one({"document_id": document_id})
    if not doc:
        raise ValueError(f"Document with ID '{document_id}' not found.")

    return {
        "document_id": doc["document_id"],
        "filename": doc.get("filename", "unknown"),
        "document_category": doc.get("document_category", "PRESCRIPTION"),
        "document_date": doc.get("document_date"),
        "source_facility": doc.get("source_facility"),
        "ocr_engine": doc.get("ocr_engine"),
        "identity_match_status": doc.get("identity_match_status", "UNCERTAIN"),
        "verification_status": doc.get("verification_status", "PENDING_REVIEW"),
        "extracted_text": doc.get("extracted_text", ""),
        "extracted_fields": doc.get("extracted_fields", []),
        "extracted_labs": doc.get("extracted_labs", []),
        "extracted_medications": doc.get("extracted_medications", []),
    }



def reprocess_document(
    document_id: str,
    ocr_mode: str = "AUTO",
) -> DocumentResponse:
    """Re-run OCR on an unverified document without altering verified records."""

    col = get_medical_documents_col()

    # 1. Retrieve the document.
    doc = col.find_one({"document_id": document_id})

    if not doc:
        raise ValueError(
            f"Document with ID '{document_id}' not found."
        )

    # 2. Check verification status BEFORE accessing the stored file.
    verification_status = str(
        doc.get("verification_status")
        or doc.get("status")
        or ""
    ).strip().upper()

    if verification_status in {"VERIFIED", "APPROVED"}:
        raise ValueError(
            f"Verified document '{document_id}' cannot be reprocessed. "
            "Create a new document version to preserve the verified audit trail."
        )

    # 3. Validate requested OCR mode.
    normalized_mode = str(ocr_mode or "AUTO").strip().upper()

    if normalized_mode not in {"AUTO", "FORCE_OCR", "FORCE_TEXT"}:
        raise ValueError(
            "ocr_mode must be AUTO, FORCE_OCR, or FORCE_TEXT."
        )

    # 4. Validate stored file availability.
    file_path = doc.get("stored_file_path")

    if not file_path or not os.path.isfile(file_path):
        raise ValueError(
            f"Stored document file content missing for '{document_id}'."
        )

    # 5. Execute the selected extraction mode and record stage timings.
    processing_started = time.perf_counter()
    ocr_started = time.perf_counter()
    raw_text, ocr_engine, meta = extract_clinical_text(
        file_path,
        doc.get("filename", "document"),
        mode=normalized_mode,
    )
    ocr_duration_ms = round((time.perf_counter() - ocr_started) * 1000, 2)

    parsing_started = time.perf_counter()
    extracted_fields, extracted_labs, extracted_meds = (
        parse_clinical_entities(raw_text)
    )
    parsing_duration_ms = round((time.perf_counter() - parsing_started) * 1000, 2)
    total_processing_duration_ms = round(
        (time.perf_counter() - processing_started) * 1000, 2
    )

    # 7. Recheck patient identity.
    patient = get_patients_col().find_one(
        {"patient_code": doc["patient_code"]}
    )

    if not patient:
        raise ValueError(
            f"Patient '{doc['patient_code']}' associated with "
            f"document '{document_id}' no longer exists."
        )

    id_status, id_details, detected_name = (
        _check_patient_identity_match(extracted_fields, patient)
    )

    now_iso = utc_iso_now()

    # 8. Prepare fresh, unverified OCR candidates.
    update_fields = {
        "extracted_text": raw_text,
        "ocr_engine": ocr_engine,
        "ocr_processing_status": meta.get(
            "extraction_status", "FAILED"
        ),
        "ocr_duration_ms": ocr_duration_ms,
        "parsing_duration_ms": parsing_duration_ms,
        "total_processing_duration_ms": total_processing_duration_ms,
        "ocr_metadata": meta,
        "identity_match_status": id_status,
        "identity_match_details": id_details,
        "detected_patient_name": detected_name,
        "extracted_fields": [
            field.model_dump() for field in extracted_fields
        ],
        "extracted_labs": [
            lab.model_dump() for lab in extracted_labs
        ],
        "extracted_medications": [
            medication.model_dump()
            for medication in extracted_meds
        ],
        "has_uncertain_fields": (
            any(field.is_uncertain for field in extracted_fields)
            or any(medication.is_uncertain for medication in extracted_meds)
            or meta.get("extraction_status") != "EXTRACTED"
        ),
        "error_message": meta.get("extraction_error"),
        "updated_at": now_iso,
        "verification_status": (
            "NEEDS_REVIEW"
            if id_status in {"UNCERTAIN", "MISMATCH"}
            else "PENDING_REVIEW"
        ),
        "reviewer_id": None,
        "reviewed_at": None,
        "reviewer_notes": None,
        "identity_confirmed_by": None,
        "identity_confirmed_at": None,
        "field_corrections": {},
        "medication_corrections": {},
        "lab_corrections": {},
        "ocr_requested_mode": normalized_mode,
    }

    # 9. Persist the new extraction.
    col.update_one(
        {"document_id": document_id},
        {"$set": update_fields},
    )

    updated = col.find_one({"document_id": document_id})

    if not updated:
        raise RuntimeError(
            f"Document '{document_id}' could not be retrieved after reprocessing."
        )

    # 10. Synchronize normalized extraction projection.
    _sync_document_extraction(
        updated,
        updated_at=now_iso,
    )

    return _to_document_response(updated)




def verify_medical_document(
    document_id: str,
    payload: DocumentVerifyPayload,
    reviewer_id: str,
) -> DocumentResponse:
    """
    Clinician verification checkpoint.

    Validates every correction before writing to medical_history or changing
    the document verification status. Original OCR values are preserved.
    Clinician corrections are stored separately for auditability.
    """

    doc_col = get_medical_documents_col()
    doc = doc_col.find_one({"document_id": document_id})

    if not doc:
        raise ValueError(
            f"Document with ID '{document_id}' not found."
        )

    if payload.verification_status not in {"VERIFIED", "REJECTED"}:
        raise ValueError(
            "verification_status must be VERIFIED or REJECTED."
        )

    identity_status = doc.get(
        "identity_match_status",
        "UNCERTAIN",
    )

    if (
        payload.verification_status == "VERIFIED"
        and identity_status in {"UNCERTAIN", "MISMATCH"}
        and not payload.confirm_patient_identity
    ):
        raise ValueError(
            "Explicit clinician confirmation of patient identity "
            "is required before verifying this document."
        )

    patient_code = doc["patient_code"]
    now_iso = utc_iso_now()

    # --------------------------------------------------------
    # 1. Prepare independent copies of extracted candidates.
    # --------------------------------------------------------

    extracted_fields = copy.deepcopy(
        doc.get("extracted_fields", [])
    )

    extracted_medications = copy.deepcopy(
        doc.get("extracted_medications", [])
    )

    extracted_labs = copy.deepcopy(
        doc.get("extracted_labs", [])
    )

    field_corrections = dict(
        getattr(payload, "field_corrections", None) or {}
    )

    medication_corrections = dict(
        getattr(payload, "medication_corrections", None) or {}
    )

    lab_corrections = dict(
        getattr(payload, "lab_corrections", None) or {}
    )

    is_verifying = payload.verification_status == "VERIFIED"

    # --------------------------------------------------------
    # 2. Validate field corrections BEFORE any database writes.
    # --------------------------------------------------------

    valid_field_keys = set()

    for index, field in enumerate(extracted_fields):
        field_name = str(
            field.get("field_name", "")
        ).strip()

        if not field_name:
            continue

        valid_field_keys.add(field_name)
        valid_field_keys.add(f"{field_name}:{index}")

    unknown_fields = (
        set(field_corrections.keys()) - valid_field_keys
    )

    if unknown_fields:
        raise ValueError(
            "Corrections reference unknown extracted fields: "
            + ", ".join(sorted(unknown_fields))
        )

    for index, field in enumerate(extracted_fields):
        field_name = str(
            field.get("field_name", "")
        ).strip()

        correction_key = f"{field_name}:{index}"

        if correction_key in field_corrections:
            correction = field_corrections[correction_key]
        elif field_name in field_corrections:
            correction = field_corrections[field_name]
        else:
            continue

        cleaned = str(correction or "").strip()

        if is_verifying and not cleaned:
            raise ValueError(
                f"Correction for '{field_name}' cannot be blank."
            )

        if cleaned:
            field["corrected_value"] = cleaned
            field["status"] = (
                "VERIFIED" if is_verifying else "REJECTED"
            )

    # --------------------------------------------------------
    # 3. Validate medication correction indexes and values.
    # --------------------------------------------------------

    corrected_medication_names = {}

    for key, correction in medication_corrections.items():

        try:
            index = int(key)
        except (TypeError, ValueError):
            raise ValueError(
                f"Invalid medication correction index: '{key}'."
            )

        if index < 0 or index >= len(extracted_medications):
            raise ValueError(
                f"Medication correction index '{key}' is out of range."
            )

        cleaned = str(correction or "").strip()

        if is_verifying and not cleaned:
            raise ValueError(
                f"Medication correction at index '{key}' cannot be blank."
            )

        if cleaned:
            corrected_medication_names[index] = cleaned

            extracted_medications[index][
                "corrected_medicine_name"
            ] = cleaned

            extracted_medications[index]["status"] = (
                "VERIFIED" if is_verifying else "REJECTED"
            )

    # --------------------------------------------------------
    # 4. Validate lab correction indexes and values.
    # --------------------------------------------------------

    allowed_lab_fields = {
        "result_value",
        "unit",
        "reference_range",
        "flag",
        "test_name",
    }

    for key, correction in lab_corrections.items():

        try:
            index = int(key)
        except (TypeError, ValueError):
            raise ValueError(
                f"Invalid lab correction index: '{key}'."
            )

        if index < 0 or index >= len(extracted_labs):
            raise ValueError(
                f"Lab correction index '{key}' is out of range."
            )

        if not isinstance(correction, dict):
            raise ValueError(
                f"Lab correction at index '{key}' must be an object."
            )

        unknown_lab_fields = (
            set(correction.keys()) - allowed_lab_fields
        )

        if unknown_lab_fields:
            raise ValueError(
                "Unknown lab correction fields: "
                + ", ".join(sorted(unknown_lab_fields))
            )

        for field_name, value in correction.items():

            cleaned = str(value or "").strip()

            if is_verifying and not cleaned:
                raise ValueError(
                    f"Lab correction '{field_name}' at index "
                    f"'{key}' cannot be blank."
                )

            if cleaned:
                extracted_labs[index][
                    f"corrected_{field_name}"
                ] = cleaned

        extracted_labs[index]["status"] = (
            "VERIFIED" if is_verifying else "REJECTED"
        )

    # --------------------------------------------------------
    # 5. Prepare corrected medication list for history.
    # --------------------------------------------------------

    verified_medications = list(
        payload.verified_medications or []
    )

    for index, corrected_name in corrected_medication_names.items():
        if index < len(verified_medications):
            verified_medications[index] = corrected_name

    # --------------------------------------------------------
    # 6. All validation is complete.
    # Only now may clinical history be written.
    # --------------------------------------------------------

    if is_verifying:

        hist_col = get_medical_history_col()

        # Verified conditions.
        for condition in (payload.verified_conditions or []):

            if not hist_col.find_one({
                "patient_code": patient_code,
                "condition_name": condition,
                "source_document_id": document_id,
            }):
                hist_col.insert_one({
                    "history_id": (
                        f"HIST-{uuid.uuid4().hex[:8].upper()}"
                    ),
                    "patient_code": patient_code,
                    "condition_name": condition,
                    "record_type": "CONDITION",
                    "diagnosed_date": doc.get("document_date"),
                    "status": "ACTIVE",
                    "source_type": "VERIFIED_OCR_DOCUMENT",
                    "source_document_id": document_id,
                    "verification_status": "VERIFIED",
                    "verifier_id": reviewer_id,
                    "verified_at": now_iso,
                })

        # Verified medications, including clinician corrections.
        for medication in verified_medications:

            if not hist_col.find_one({
                "patient_code": patient_code,
                "medication_name": medication,
                "source_document_id": document_id,
            }):
                hist_col.insert_one({
                    "history_id": (
                        f"HIST-{uuid.uuid4().hex[:8].upper()}"
                    ),
                    "patient_code": patient_code,
                    "medication_name": medication,
                    "record_type": "MEDICATION",
                    "status": "ACTIVE",
                    "source_type": "VERIFIED_OCR_DOCUMENT",
                    "source_document_id": document_id,
                    "verification_status": "VERIFIED",
                    "verifier_id": reviewer_id,
                    "verified_at": now_iso,
                })

        # Verified allergies.
        for allergy in (payload.verified_allergies or []):

            if not hist_col.find_one({
                "patient_code": patient_code,
                "allergen": allergy,
                "source_document_id": document_id,
            }):
                hist_col.insert_one({
                    "history_id": (
                        f"HIST-{uuid.uuid4().hex[:8].upper()}"
                    ),
                    "patient_code": patient_code,
                    "allergen": allergy,
                    "record_type": "ALLERGY",
                    "status": "ACTIVE",
                    "source_type": "VERIFIED_OCR_DOCUMENT",
                    "source_document_id": document_id,
                    "verification_status": "VERIFIED",
                    "verifier_id": reviewer_id,
                    "verified_at": now_iso,
                })

    # --------------------------------------------------------
    # 7. Update the source document.
    # Original OCR values remain unchanged.
    # --------------------------------------------------------

    update_data = {
        "verification_status": payload.verification_status,
        "reviewer_id": reviewer_id,
        "reviewed_at": now_iso,
        "reviewer_notes": payload.reviewer_notes,
        "extracted_fields": extracted_fields,
        "extracted_medications": extracted_medications,
        "extracted_labs": extracted_labs,
    }

    if (
        payload.confirm_patient_identity
        and is_verifying
    ):
        update_data["identity_match_status"] = "MATCHED"
        update_data["identity_confirmed_by"] = reviewer_id
        update_data["identity_confirmed_at"] = now_iso

    if field_corrections:
        update_data["field_corrections"] = field_corrections
        update_data["field_corrections_recorded_by"] = reviewer_id
        update_data["field_corrections_recorded_at"] = now_iso

    if medication_corrections:
        update_data["medication_corrections"] = (
            medication_corrections
        )

    if lab_corrections:
        update_data["lab_corrections"] = lab_corrections

    doc_col.update_one(
        {"document_id": document_id},
        {"$set": update_data},
    )

    updated_doc = doc_col.find_one(
        {"document_id": document_id}
    )

    if not updated_doc:
        raise RuntimeError(
            f"Document '{document_id}' could not be retrieved after verification."
        )

    # --------------------------------------------------------
    # 8. Synchronize extraction projection.
    # --------------------------------------------------------

    _sync_document_extraction(
        updated_doc,
        updated_at=now_iso,
    )

    # --------------------------------------------------------
    # 9. Audit event.
    # --------------------------------------------------------

    get_audit_events_col().insert_one({
        "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
        "action": (
            "DOCUMENT_VERIFIED"
            if is_verifying
            else "DOCUMENT_REJECTED"
        ),
        "user_id": reviewer_id,
        "resource_type": "medical_document",
        "resource_id": document_id,
        "timestamp": now_iso,
        "details": (
            f"Document {document_id} marked as "
            f"{payload.verification_status} by {reviewer_id}"
        ),
    })

    return get_document_by_id(document_id)



def _to_document_response(doc: Dict[str, Any]) -> DocumentResponse:
    """Helper converting MongoDB document dict to Pydantic DocumentResponse."""
    return DocumentResponse(
        document_id=doc["document_id"],
        patient_code=doc["patient_code"],
        encounter_id=doc.get("encounter_id"),
        filename=doc.get("filename", "unknown"),
        file_type=doc.get("file_type", ""),
        mime_type=doc.get("mime_type"),
        file_size=doc.get("file_size"),
        document_category=doc.get("document_category", doc.get("document_type", "PRESCRIPTION")),
        document_type=doc.get("document_type", "PRESCRIPTION"),
        document_date=doc.get("document_date"),
        source_facility=doc.get("source_facility"),
        source_doctor=doc.get("source_doctor"),
        upload_timestamp=doc.get("upload_timestamp", utc_iso_now()),
        ocr_engine=doc.get("ocr_engine", "OCR"),
        ocr_processing_status=doc.get("ocr_processing_status", "COMPLETED"),
        ocr_duration_ms=doc.get("ocr_duration_ms"),
        parsing_duration_ms=doc.get("parsing_duration_ms"),
        total_processing_duration_ms=doc.get("total_processing_duration_ms"),
        identity_match_status=doc.get("identity_match_status", "MATCHED"),
        identity_match_details=doc.get("identity_match_details"),
        detected_patient_name=doc.get("detected_patient_name"),
        has_uncertain_fields=doc.get("has_uncertain_fields", False),
        error_message=doc.get("error_message"),
        extracted_text=doc.get("extracted_text", ""),
        extracted_fields=[ExtractedFieldItem(**f) for f in doc.get("extracted_fields", [])],
        extracted_labs=[ExtractedLabItem(**l) for l in doc.get("extracted_labs", [])],
        extracted_medications=[ExtractedMedicationItem(**m) for m in doc.get("extracted_medications", [])],
        verification_status=doc.get("verification_status", "PENDING_REVIEW"),
        reviewer_id=doc.get("reviewer_id"),
        reviewed_at=doc.get("reviewed_at"),
        reviewer_notes=doc.get("reviewer_notes"),
    )
