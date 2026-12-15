# MedQueue AI — P4 corrected files

This package contains targeted corrections against the submitted `backend(1).zip` and `frontend.zip`.

## Included replacements

- `backend/app/services/ocr_service.py`
  - Adds conservative gender and blood-group candidate extraction.
  - Keeps demographic values `UNVERIFIED`; it does not overwrite the canonical patient profile.
  - Fixes literal `\\n` separators in scanned multi-page PDF OCR output.
- `backend/app/services/document_service.py`
  - Keeps `medical_documents` and `document_extractions` synchronized on upload, reprocess and verification.
  - Applies clinician field corrections while preserving the original OCR value and review provenance.
- `backend/app/routers/documents.py`
  - Reads uploads in bounded chunks and rejects files above `MAX_UPLOAD_SIZE_MB` before accumulating the full request in memory.
- `backend/app/schemas/medical_document.py`
  - Included unchanged for a complete P4 file set and compatibility.
- `frontend/src/components/medical/MedicalDocumentUpload.jsx`
  - Adds clinician-editable extracted fields and submits corrections with the verification request.
- `tests/test_p4_demographic_ocr.py`
  - Adds regression tests for demographic extraction.

## Apply

From the project root, copy the files into the matching paths, replacing the existing files. Keep a backup or commit your current state first.

Then run:

```powershell
cd backend
python -m pytest tests -q
```

And:

```powershell
cd frontend
npm run build
npm run lint
```

## Important scope and clinical safety

- This patch retains the submitted OCR engine selection: direct PDF text extraction, Tesseract OCR for images/scanned PDFs, and rule-based entity parsing.
- It does **not** integrate MedOCR-Vision. The submitted implementation did not contain an active MedOCR-Vision inference path, so this package does not claim that it is deployed.
- OCR-derived gender and blood group are candidates only. They remain attached to the source document and require clinician review; they do not automatically change the patient registration profile.
- This is a code correction package, not evidence of completed live MongoDB, real-document, or clinician workflow verification. Those must be rerun in the target environment.
