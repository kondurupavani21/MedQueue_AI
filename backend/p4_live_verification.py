from app.database.mongodb import (
    get_medical_documents_col,
    get_document_extractions_col,
)

documents = get_medical_documents_col()
extractions = get_document_extractions_col()

print("\nDOCUMENT STATUS SUMMARY")
for status in ["PENDING_REVIEW", "NEEDS_REVIEW", "VERIFIED", "REJECTED"]:
    print(f"{status}: {documents.count_documents({'verification_status': status})}")

print("\nOCR STATUS SUMMARY")
for status in ["EXTRACTED", "PROCESSING", "FAILED", "COMPLETED"]:
    print(f"{status}: {documents.count_documents({'ocr_processing_status': status})}")

print("\nDOCUMENT-EXTRACTION CONSISTENCY")
document_count = documents.count_documents({})
extraction_count = extractions.count_documents({})

missing = 0
for document in documents.find({}, {"document_id": 1}):
    if not extractions.find_one({"document_id": document["document_id"]}):
        missing += 1

print(f"Medical documents: {document_count}")
print(f"Document extractions: {extraction_count}")
print(f"Documents without extraction: {missing}")
