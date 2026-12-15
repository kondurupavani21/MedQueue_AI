MEDQUEUE AI — FIVE-SAMPLE OCR BENCHMARK
========================================
All names, identifiers and clinical-like values are fictional and generated for software testing.
These are NOT real patient records, NOT valid prescriptions and NOT for clinical use.

Samples:
OCR-01 | Printed prescription | Printed text accuracy
OCR-02 | Handwritten-style prescription | Medicine names, strengths, dosage and frequency
OCR-03 | OPD assessment form | Patient fields and clinical notes
OCR-04 | Laboratory report | Test names, values, units and reference ranges
OCR-05 | OPD checklist | Checkbox recognition and completeness

Each sample is provided as a PNG image and a one-page PDF.
ground_truth.json contains expected fields for field-level OCR evaluation.
evaluation_matrix.csv gives the summary test matrix.

Evaluation:
1. Upload each document separately in MedQueue AI.
2. Export or record OCR extraction results.
3. Compare each field against ground_truth.json.
4. Calculate exact-match accuracy for text fields and numeric/unit accuracy for lab results.
5. Evaluate checkbox precision/recall for OCR-05.
6. Keep all extracted clinical content unverified until clinician review.
