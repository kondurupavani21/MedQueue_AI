"""Integration tests for Medical Document Upload, OCR, and Staff Verification."""
import io
import uuid

import pytest

from app.services.auth_service import seed_default_accounts


@pytest.fixture(autouse=True)
def setup_accounts():
    """Ensure seeded accounts exist for testing."""
    seed_default_accounts()


def create_test_patient(client) -> str:
    """Register a test patient using an authenticated staff client."""
    unique_phone = f"9{uuid.uuid4().int % 1000000000:09d}"

    resp = client.post(
        "/api/v1/patients",
        json={
            "full_name": "Suresh Babu",
            "age": 55,
            "gender": "Male",
            "contact": unique_phone,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["patient_code"]


def test_document_upload_and_ocr_extraction(authenticated_client):
    """Test upload, OCR extraction, and staff verification."""
    client = authenticated_client
    patient_code = create_test_patient(client)

    doc_content = (
        "APOLLO CLINIC CONSULTATION NOTE\n"
        "Date: 12-08-2025\n"
        "Patient: Suresh Babu\n"
        "Diagnosis: Hypertension, Type 2 Diabetes\n"
        "Rx: Metformin 500mg, Amlodipine 5mg\n"
        "Allergies: Penicillin\n"
    )

    files = {
        "file": (
            "prescription.txt",
            io.BytesIO(doc_content.encode("utf-8")),
            "text/plain",
        )
    }
    data = {"document_type": "PRESCRIPTION"}

    upload_resp = client.post(
        f"/api/v1/patients/{patient_code}/documents/upload",
        files=files,
        data=data,
    )

    assert upload_resp.status_code == 201, upload_resp.text

    doc_data = upload_resp.json()
    assert doc_data["document_id"].startswith("DOC-")
    assert doc_data["verification_status"] == "PENDING_REVIEW"
    assert len(doc_data["extracted_fields"]) >= 1

    doc_id = doc_data["document_id"]

    # Unverified OCR must not automatically become verified history.
    hist_resp = client.get(f"/api/v1/patients/{patient_code}/history")
    assert hist_resp.status_code == 200, hist_resp.text
    assert len(hist_resp.json()["verified_conditions"]) == 0
    assert hist_resp.json()["has_unverified_documents"] is True

    verify_payload = {
        "verification_status": "VERIFIED",
        "reviewer_notes": "Reviewed and confirmed by attending physician.",
        "verified_conditions": ["Hypertension", "Type 2 Diabetes"],
        "verified_medications": ["Metformin", "Amlodipine"],
        "verified_allergies": ["Penicillin"],
    }

    verify_resp = client.patch(
        f"/api/v1/documents/{doc_id}/verify",
        json=verify_payload,
    )

    assert verify_resp.status_code == 200, verify_resp.text
    assert verify_resp.json()["verification_status"] == "VERIFIED"

    # Confirm verified history was committed.
    updated_hist_resp = client.get(f"/api/v1/patients/{patient_code}/history")
    assert updated_hist_resp.status_code == 200, updated_hist_resp.text

    updated_hist = updated_hist_resp.json()

    assert "Hypertension" in updated_hist["verified_conditions"]
    assert "Type 2 Diabetes" in updated_hist["verified_conditions"]
    assert "Metformin" in updated_hist["active_medications"]
    assert "Penicillin" in updated_hist["known_allergies"]

    # Confirm document provenance.
    provenance_item = updated_hist["history_items"][0]
    assert provenance_item["source_document_id"] == doc_id
    assert provenance_item["verification_status"] == "VERIFIED"


def test_document_rejection_does_not_commit_history(authenticated_client):
    """Rejected OCR must not commit items into verified medical history."""
    client = authenticated_client
    patient_code = create_test_patient(client)

    doc_content = "Illegible scan with corrupt diagnosis: Asthma"

    files = {
        "file": (
            "corrupt.txt",
            io.BytesIO(doc_content.encode("utf-8")),
            "text/plain",
        )
    }

    upload_resp = client.post(
        f"/api/v1/patients/{patient_code}/documents/upload",
        files=files,
    )

    assert upload_resp.status_code == 201, upload_resp.text

    doc_id = upload_resp.json()["document_id"]

    verify_resp = client.patch(
        f"/api/v1/documents/{doc_id}/verify",
        json={
            "verification_status": "REJECTED",
            "reviewer_notes": "Illegible scan, rejected.",
        },
    )

    assert verify_resp.status_code == 200, verify_resp.text
    assert verify_resp.json()["verification_status"] == "REJECTED"

    hist_resp = client.get(f"/api/v1/patients/{patient_code}/history")
    assert hist_resp.status_code == 200, hist_resp.text

    hist = hist_resp.json()
    assert len(hist["verified_conditions"]) == 0
