
"""P4 regressions for clinician verification, correction, and OCR reprocessing safety."""

import copy

import pytest

from app.schemas.medical_document import DocumentVerifyPayload
from app.services import document_service


# ============================================================
# Fake MongoDB Collection
# ============================================================

class FakeCollection:
    """Lightweight MongoDB collection substitute for unit tests."""

    def __init__(self, document=None):
        self.document = copy.deepcopy(document)
        self.inserted = []
        self.updated = None

    def find_one(self, query):
        if self.document is None:
            return None

        for key, value in query.items():
            if self.document.get(key) != value:
                return None

        return copy.deepcopy(self.document)

    def update_one(self, query, update, upsert=False):
        self.updated = copy.deepcopy(update)

        if self.document is None:
            if not upsert:
                return None

            self.document = dict(query)

        self.document.update(
            copy.deepcopy(update.get("$set", {}))
        )

        return None

    def insert_one(self, record):
        self.inserted.append(copy.deepcopy(record))
        return None


# ============================================================
# Test Document Factory
# ============================================================

def make_document(status="PENDING_REVIEW"):
    """Create a synthetic medical document for P4 tests."""

    return {
        "document_id": "DOC-P4-001",
        "patient_code": "P1001",
        "filename": "record.txt",
        "document_date": "2026-10-01",
        "identity_match_status": "MATCHED",
        "verification_status": status,

        "extracted_fields": [
            {
                "field_name": "condition",
                "extracted_value": "Hypertension",
                "status": "UNVERIFIED",
            }
        ],

        "extracted_medications": [
            {
                "medicine_name": "Metformin",
                "dosage": "500mg",
                "status": "UNVERIFIED",
            }
        ],

        "extracted_labs": [
            {
                "test_name": "HbA1c",
                "result_value": "8.4",
                "unit": "%",
                "reference_range": "4.0 - 5.6",
                "status": "UNVERIFIED",
            }
        ],
    }


# ============================================================
# Dependency Patching
# ============================================================

def patch_verification_dependencies(
    monkeypatch,
    doc_col,
    history_col,
):
    """Replace database dependencies with fake collections."""

    monkeypatch.setattr(
        document_service,
        "get_medical_documents_col",
        lambda: doc_col,
    )

    monkeypatch.setattr(
        document_service,
        "get_medical_history_col",
        lambda: history_col,
    )

    monkeypatch.setattr(
        document_service,
        "get_document_extractions_col",
        lambda: FakeCollection({}),
    )

    monkeypatch.setattr(
        document_service,
        "get_audit_events_col",
        lambda: FakeCollection(),
    )

    monkeypatch.setattr(
        document_service,
        "get_document_by_id",
        lambda document_id: {
            "document_id": document_id,
            "verification_status": (
                doc_col.document["verification_status"]
            ),
        },
    )


# ============================================================
# TEST 1: Invalid Field Correction
# ============================================================

def test_invalid_field_correction_is_rejected_before_history_writes(
    monkeypatch,
):
    doc_col = FakeCollection(make_document())
    history_col = FakeCollection()

    patch_verification_dependencies(
        monkeypatch,
        doc_col,
        history_col,
    )

    payload = DocumentVerifyPayload(
        verification_status="VERIFIED",
        verified_conditions=["Hypertension"],
        field_corrections={
            "not_a_real_field": "incorrect"
        },
    )

    with pytest.raises(
        ValueError,
        match="unknown extracted fields",
    ):
        document_service.verify_medical_document(
            "DOC-P4-001",
            payload,
            reviewer_id="Doctor Test",
        )

    # Invalid correction must not create history records.
    assert history_col.inserted == []

    # Document must remain unverified.
    assert (
        doc_col.document["verification_status"]
        == "PENDING_REVIEW"
    )


# ============================================================
# TEST 2: Corrected Medication and Lab Values
# ============================================================

def test_corrected_medication_name_is_persisted_to_history_and_document(
    monkeypatch,
):
    doc_col = FakeCollection(make_document())
    history_col = FakeCollection()

    patch_verification_dependencies(
        monkeypatch,
        doc_col,
        history_col,
    )

    payload = DocumentVerifyPayload(
        verification_status="VERIFIED",
        verified_conditions=["Hypertension"],
        verified_medications=["Metformin XR"],

        medication_corrections={
            "0": "Metformin XR"
        },

        lab_corrections={
            "0": {
                "result_value": "8.1",
                "unit": "%",
            }
        },
    )

    result = document_service.verify_medical_document(
        "DOC-P4-001",
        payload,
        reviewer_id="Doctor Test",
    )

    assert result["verification_status"] == "VERIFIED"

    # Preserve the original OCR medication candidate.
    assert (
        doc_col.document["extracted_medications"][0]["medicine_name"]
        == "Metformin"
    )

    # Store the clinician-corrected medication separately.
    assert (
        doc_col.document["extracted_medications"][0][
            "corrected_medicine_name"
        ]
        == "Metformin XR"
    )

    medication_rows = [
        row
        for row in history_col.inserted
        if row.get("record_type") == "MEDICATION"
    ]

    assert len(medication_rows) == 1

    assert (
        medication_rows[0]["medication_name"]
        == "Metformin XR"
    )

    # Preserve the original OCR lab result.
    assert (
        doc_col.document["extracted_labs"][0]["result_value"]
        == "8.4"
    )

    # Store the corrected lab result separately.
    assert (
        doc_col.document["extracted_labs"][0][
            "corrected_result_value"
        ]
        == "8.1"
    )

    assert (
        doc_col.document["extracted_labs"][0]["status"]
        == "VERIFIED"
    )


# ============================================================
# TEST 3: Verified Document Cannot Be Reprocessed
# ============================================================

def test_verified_document_cannot_be_reprocessed(monkeypatch):
    doc_col = FakeCollection(
        make_document(status="VERIFIED")
    )

    monkeypatch.setattr(
        document_service,
        "get_medical_documents_col",
        lambda: doc_col,
    )

    def should_not_run(*args, **kwargs):
        raise AssertionError(
            "OCR must not run for an already verified document."
        )

    monkeypatch.setattr(
        document_service,
        "extract_clinical_text",
        should_not_run,
    )

    with pytest.raises(
        ValueError,
        match="cannot be reprocessed",
    ):
        document_service.reprocess_document(
            "DOC-P4-001",
            "AUTO",
        )


# ============================================================
# TEST 4: Receptionist Cannot Read Clinical Document Content
# ============================================================

def test_receptionist_cannot_read_clinical_document_content(
    receptionist_client,
):
    response = receptionist_client.get(
        "/api/v1/documents/DOC-NOT-FOUND/content"
    )

    assert response.status_code == 403


# ============================================================
# TEST 5: Invalid Lab Correction
# ============================================================

def test_invalid_lab_correction_is_rejected_before_history_writes(
    monkeypatch,
):
    doc_col = FakeCollection(make_document())
    history_col = FakeCollection()

    patch_verification_dependencies(
        monkeypatch,
        doc_col,
        history_col,
    )

    payload = DocumentVerifyPayload(
        verification_status="VERIFIED",
        verified_conditions=["Hypertension"],

        lab_corrections={
            "99": {
                "result_value": "8.1"
            }
        },
    )

    with pytest.raises(
        ValueError,
        match="out of range",
    ):
        document_service.verify_medical_document(
            "DOC-P4-001",
            payload,
            reviewer_id="Doctor Test",
        )

    # Invalid lab correction must not create history records.
    assert history_col.inserted == []

    # Document must remain pending review.
    assert (
        doc_col.document["verification_status"]
        == "PENDING_REVIEW"
    )
