from app.database.mongodb import (
    get_medical_documents_col,
    get_document_extractions_col,
)

documents = get_medical_documents_col()
extractions = get_document_extractions_col()

safe_fields = [
    "document_type",
    "verification_status",
    "ocr_processing_status",
    "created_at",
    "updated_at",
    "ocr_error_code",
    "error_code",
]

error_fields = [
    "error",
    "error_message",
    "processing_error",
    "failure_reason",
]

for index, doc in enumerate(documents.find({}), start=1):
    document_id = doc.get("document_id")
    extraction = extractions.find_one({"document_id": document_id}) or {}

    print(f"\n--- DOCUMENT {index} ---")

    for field in safe_fields:
        if field in doc:
            print(f"{field}: {doc[field]}")

    for field in error_fields:
        if field in doc and doc[field]:
            print(f"{field}: Present (inspect locally; do not paste clinical text)")

    print("Document fields:", sorted(doc.keys()))
    print("Extraction fields:", sorted(extraction.keys()))
