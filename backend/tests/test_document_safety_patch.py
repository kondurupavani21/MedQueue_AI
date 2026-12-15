import pytest
from pydantic import ValidationError

from app.schemas.medical_document import DocumentVerifyPayload
from app.services import document_service


def test_identity_confirmation_defaults_to_false():
    payload = DocumentVerifyPayload(verification_status="VERIFIED")
    assert payload.confirm_patient_identity is False


def test_verification_status_is_restricted():
    with pytest.raises(ValidationError):
        DocumentVerifyPayload(verification_status="APPROVED")


def test_uncertain_identity_requires_explicit_confirmation(monkeypatch):
    class FakeDocuments:
        def find_one(self, query):
            return {
                "document_id": "DOC-TEST",
                "patient_code": "P1001",
                "identity_match_status": "UNCERTAIN",
            }

    monkeypatch.setattr(document_service, "get_medical_documents_col", lambda: FakeDocuments())
    with pytest.raises(ValueError, match="Explicit clinician confirmation"):
        document_service.verify_medical_document(
            "DOC-TEST",
            DocumentVerifyPayload(verification_status="VERIFIED"),
            reviewer_id="Doctor Test",
        )


def test_rejected_document_does_not_require_identity_confirmation(monkeypatch):
    class FakeDocuments:
        def __init__(self):
            self.updated = None

        def find_one(self, query):
            if self.updated:
                return {
                    "document_id": "DOC-TEST",
                    "patient_code": "P1001",
                    "identity_match_status": "MISMATCH",
                    **self.updated.get("$set", {}),
                }
            return {
                "document_id": "DOC-TEST",
                "patient_code": "P1001",
                "identity_match_status": "MISMATCH",
            }

        def update_one(self, query, update):
            self.updated = update

    fake = FakeDocuments()
    monkeypatch.setattr(document_service, "get_medical_documents_col", lambda: fake)
    monkeypatch.setattr(document_service, "get_audit_events_col", lambda: type("Audit", (), {"insert_one": lambda self, doc: None})())
    monkeypatch.setattr(document_service, "get_document_by_id", lambda document_id: {"document_id": document_id})
    result = document_service.verify_medical_document(
        "DOC-TEST",
        DocumentVerifyPayload(verification_status="REJECTED"),
        reviewer_id="Doctor Test",
    )
    assert result["document_id"] == "DOC-TEST"
    assert fake.updated["$set"]["verification_status"] == "REJECTED"
    assert "identity_match_status" not in fake.updated["$set"]
