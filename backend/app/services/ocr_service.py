"""Clinical Document OCR, Direct PDF Extraction, and Structured Entity Parser.

Provides high-accuracy text extraction for patient-carried prescriptions, lab reports,
imaging results, discharge summaries, and consultation notes.
Implements:
1. Direct text extraction for text-based PDFs (via pypdf).
2. OCR engine fallback for images and scans (via pytesseract/Pillow).
3. Structured extraction of clinical entities: patient identity identifiers,
   document date, source facility/doctor, diagnoses, medications with dosages,
   laboratory tests with reference ranges/flags, and imaging findings.
4. Explicit uncertainty and confidence scoring (never guessing unreadable values).
"""
import logging
from datetime import datetime
import os
import re
import shutil
from typing import Any, Dict, List, Tuple

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from app.schemas.medical_document import (
    ExtractedFieldItem,
    ExtractedLabItem,
    ExtractedMedicationItem,
)

logger = logging.getLogger("medqueue.ocr")

KNOWN_CONDITIONS = [
    "Hypertension", "Essential Hypertension", "Diabetes Mellitus Type 2", "Type 2 Diabetes",
    "Type 1 Diabetes", "Asthma", "Bronchial Asthma", "COPD", "Chronic Kidney Disease",
    "Coronary Artery Disease", "Ischemic Heart Disease", "Atrial Fibrillation",
    "Heart Failure", "Congestive Heart Failure", "Hypothyroidism", "Hyperthyroidism",
    "Epilepsy", "Depression", "Osteoarthritis", "Gastritis", "Peptic Ulcer Disease",
    "Migraine", "Gastroesophageal Reflux Disease", "GERD", "Dyslipidemia",
]

KNOWN_MEDICATIONS = [
    "Metformin", "Amlodipine", "Lisinopril", "Atorvastatin", "Aspirin", "Ecosprin",
    "Levothyroxine", "Omeprazole", "Salbutamol", "Insulin Glargine", "Losartan",
    "Pantoprazole", "Paracetamol", "Hydrochlorothiazide", "Clopidogrel", "Telmisartan",
    "Montelukast", "Cetirizine", "Amoxicillin", "Azithromycin", "Ciprofloxacin",
]

KNOWN_ALLERGIES = [
    "Penicillin", "Sulfa", "Sulfonamides", "NSAIDs", "Aspirin", "Latex", "Codeine",
    "Amoxicillin", "Cephalosporins", "Contrast Media", "Iodine",
]

# Conservative context screening: explicit negation in the same short sentence
# suppresses a positive candidate. This is a safeguard, not full clinical NLP.
_NEGATION_RE = re.compile(
    r"\b(?:no\s+(?:history\s+of\s+)?|denies?\s+|without\s+|negative\s+for\s+|ruled\s+out\s+|not\s+known\s+to\s+have\s+)",
    re.IGNORECASE,
)

def _mention_is_explicitly_negated(text: str, term: str) -> bool:
    """Detect a clear negation immediately preceding a term in the same clause."""
    for match in re.finditer(re.escape(term), text, re.IGNORECASE):
        start = max(text.rfind(".", 0, match.start()), text.rfind("\n", 0, match.start()), text.rfind(";", 0, match.start())) + 1
        prefix = text[max(start, match.start() - 100):match.start()]
        if _NEGATION_RE.search(prefix):
            return True
    return False

# Standard laboratory test patterns
LAB_TEST_PATTERNS = [
    (r"(?:HbA1c|Glycated Hemoglobin)[:\s]+([0-9\.]+)\s*(%?)", "HbA1c", "%", "4.0 - 5.6"),
    (r"(?:Fasting (?:Blood )?Sugar|FBS|Fasting Glucose)[:\s]+([0-9\.]+)\s*(mg/dL|mmol/L)?", "Fasting Blood Sugar", "mg/dL", "70 - 99"),
    (r"(?:Post-?prandial (?:Blood )?Sugar|PPBS)[:\s]+([0-9\.]+)\s*(mg/dL|mmol/L)?", "Post-prandial Blood Sugar", "mg/dL", "< 140"),
    (r"(?:Serum )?Creatinine[:\s]+([0-9\.]+)\s*(mg/dL|umol/L)?", "Serum Creatinine", "mg/dL", "0.7 - 1.3"),
    (r"(?:Blood Urea Nitrogen|BUN)[:\s]+([0-9\.]+)\s*(mg/dL)?", "Blood Urea Nitrogen", "mg/dL", "7 - 20"),
    (r"(?:Hemoglobin|Hb)[:\s]+([0-9\.]+)\s*(g/dL|g/L)?", "Hemoglobin", "g/dL", "13.5 - 17.5"),
    (r"(?:White Blood Cells|WBC|Total Leukocyte Count|TLC)[:\s]+([0-9,]+)\s*(/uL|cells/cu\.mm)?", "WBC Count", "/uL", "4,500 - 11,000"),
    (r"(?:Platelet Count|Platelets)[:\s]+([0-9,]+(?:\.[0-9]+)?)\s*(/uL|lakhs/cu\.mm)?", "Platelet Count", "/uL", "150,000 - 450,000"),
    (r"(?:Total Cholesterol|Cholesterol)[:\s]+([0-9\.]+)\s*(mg/dL)?", "Total Cholesterol", "mg/dL", "< 200"),
    (r"(?:Triglycerides)[:\s]+([0-9\.]+)\s*(mg/dL)?", "Triglycerides", "mg/dL", "< 150"),
    (r"(?:TSH|Thyroid Stimulating Hormone)[:\s]+([0-9\.]+)\s*(uIU/mL|mIU/L)?", "TSH", "uIU/mL", "0.4 - 4.0"),
    (r"(?:Serum Potassium|Potassium|K\+)[:\s]+([0-9\.]+)\s*(mEq/L|mmol/L)?", "Serum Potassium", "mEq/L", "3.5 - 5.0"),
    (r"(?:Serum Sodium|Sodium|Na\+)[:\s]+([0-9\.]+)\s*(mEq/L|mmol/L)?", "Serum Sodium", "mEq/L", "135 - 145"),
    (r"(?:Urine (?:Routine )?Protein|Urine Albumin)[:\s]+(Nil|Trace|[0-9\+]+\+|Negative|Positive)", "Urine Protein", "", "Nil"),
]


def configure_tesseract(pytesseract) -> None:
    """Configure the Tesseract executable for Windows and other environments."""

    configured_path = os.getenv("TESSERACT_CMD") or shutil.which("tesseract")

    if not configured_path:
        windows_path = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if os.path.isfile(windows_path):
            configured_path = windows_path

    if not configured_path or not os.path.isfile(configured_path):
        raise FileNotFoundError(
            "Tesseract executable not found. Set the TESSERACT_CMD environment variable."
        )

    pytesseract.pytesseract.tesseract_cmd = configured_path



SUPPORTED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}


def build_preprocessing_variants(image: Image.Image) -> Dict[str, Image.Image]:
    """Create conservative OCR variants; retain the original as a candidate."""
    oriented = ImageOps.exif_transpose(image).convert("RGB")
    gray = ImageOps.grayscale(oriented)

    # Upscaling helps Tesseract with small printed text and compact handwriting.
    scale = 2 if max(gray.size) < 2200 else 1
    if scale > 1:
        gray = gray.resize(
            (gray.width * scale, gray.height * scale),
            Image.Resampling.LANCZOS,
        )

    enhanced = ImageOps.autocontrast(gray, cutoff=1)
    denoised = enhanced.filter(ImageFilter.MedianFilter(size=3))
    sharpened = denoised.filter(
        ImageFilter.UnsharpMask(radius=1.5, percent=140, threshold=3)
    )

    # A global threshold is only one candidate: it can damage faint handwriting,
    # so the grayscale variants remain available for comparison.
    threshold = enhanced.point(lambda pixel: 255 if pixel > 175 else 0)

    return {
        "original": oriented,
        "grayscale_enhanced": enhanced,
        "denoised_sharpened": sharpened,
        "threshold": threshold,
    }



def _ocr_confidence(
    pytesseract,
    image: Image.Image,
    config: str,
) -> Tuple[str, float, int]:
    """Run one Tesseract TSV pass and derive both text and confidence from it."""
    from pytesseract import Output

    data = pytesseract.image_to_data(
        image,
        config=config,
        output_type=Output.DICT,
    )

    confidences: List[float] = []
    lines: Dict[Tuple[str, str, str, str], List[str]] = {}
    word_count = 0

    for index, raw_word in enumerate(data.get("text", [])):
        word = str(raw_word or "").strip()
        if not word:
            continue

        try:
            confidence = float(data.get("conf", [])[index])
        except (IndexError, TypeError, ValueError):
            confidence = -1.0

        if confidence >= 0:
            confidences.append(confidence)
            word_count += 1

        key = tuple(
            str(data.get(field, [""] * len(data.get("text", [])))[index])
            for field in ("page_num", "block_num", "par_num", "line_num")
        )
        lines.setdefault(key, []).append(word)

    text = "\n".join(" ".join(words) for words in lines.values()).strip()
    mean_confidence = sum(confidences) / len(confidences) if confidences else 0.0
    return text, mean_confidence, word_count


def extract_image_text_with_preprocessing(
    image: Image.Image,
    pytesseract,
) -> Tuple[str, Dict[str, Any]]:
    """
    Use a staged OCR strategy.

    A single fast candidate is attempted first. Additional candidates are run
    only when the first pass is sparse or has low technical confidence.
    Technical confidence is not clinical accuracy.
    """
    variants = build_preprocessing_variants(image)
    attempts = [
        ("grayscale_enhanced", 6),
    ]
    candidates: List[Dict[str, Any]] = []

    def run_candidate(variant_name: str, psm: int) -> None:
        variant_image = variants[variant_name]
        config = f"--oem 3 --psm {psm}"
        try:
            text, confidence, word_count = _ocr_confidence(
                pytesseract, variant_image, config
            )
        except Exception as exc:
            logger.warning(
                "OCR candidate failed: variant=%s psm=%s error=%s",
                variant_name, psm, exc,
            )
            return

        if text:
            candidates.append({
                "text": text,
                "confidence": confidence,
                "word_count": word_count,
                "variant": variant_name,
                "psm": psm,
            })

    # First pass: one TSV call, rather than separate text and confidence calls.
    run_candidate(*attempts[0])

    first = candidates[0] if candidates else None
    needs_fallback = (
        first is None
        or first["word_count"] < 8
        or first["confidence"] < 55.0
    )

    if needs_fallback:
        run_candidate("denoised_sharpened", 6)
        run_candidate("grayscale_enhanced", 11)

    if not candidates:
        return "", {
            "preprocessing_variant": None,
            "ocr_confidence": None,
            "ocr_psm": None,
            "preprocessing_candidates_tested": 1 + (2 if needs_fallback else 0),
            "candidate_diagnostics": [],
            "confidence_is_not_clinical_accuracy": True,
        }

    ranked = sorted(
        candidates,
        key=lambda item: (item["confidence"], item["word_count"]),
        reverse=True,
    )
    best = ranked[0]
    return best["text"], {
        "preprocessing_variant": best["variant"],
        "ocr_confidence": round(best["confidence"], 2),
        "ocr_psm": best["psm"],
        "recognized_word_count": best["word_count"],
        "preprocessing_candidates_tested": len(candidates),
        "candidate_diagnostics": [
            {
                "variant": item["variant"],
                "psm": item["psm"],
                "confidence": round(item["confidence"], 2),
                "recognized_word_count": item["word_count"],
            }
            for item in ranked[:3]
        ],
        "confidence_is_not_clinical_accuracy": True,
    }


def extract_clinical_text(
    file_path: str,
    filename: str,
    mode: str = "AUTO",
) -> Tuple[str, str, Dict[str, Any]]:
    """
    Extract text from PDF, image, or TXT.

    AUTO: direct PDF text extraction first, OCR fallback for scanned PDFs/images.
    FORCE_OCR: use OCR for PDFs/images, bypassing direct PDF text extraction.
    FORCE_TEXT: use direct PDF/TXT extraction only; never invoke Tesseract.
    """
    ext = os.path.splitext(filename)[1].lower()
    normalized_mode = str(mode or "AUTO").strip().upper()
    if normalized_mode not in {"AUTO", "FORCE_OCR", "FORCE_TEXT"}:
        raise ValueError("mode must be AUTO, FORCE_OCR, or FORCE_TEXT")

    extracted_text = ""
    engine_name = "Rule-Based Clinical Extraction Adapter"
    metadata: Dict[str, Any] = {
        "page_count": 1,
        "is_scanned": False,
        "extraction_status": "PROCESSING",
        "requested_mode": normalized_mode,
    }

    # Direct text extraction for text-based PDFs, unless OCR was explicitly forced.
    if ext == ".pdf" and normalized_mode != "FORCE_OCR":
        try:
            from pypdf import PdfReader
            reader = PdfReader(file_path)
            metadata["page_count"] = len(reader.pages)
            pages_text = []
            for idx, page in enumerate(reader.pages):
                page_text = page.extract_text() or ""
                if page_text.strip():
                    pages_text.append(f"--- [Page {idx + 1}] ---\n{page_text}")
            combined = "\n\n".join(pages_text).strip()
            if len(combined) > 20:
                extracted_text = combined
                engine_name = "pypdf-Direct-Text-Extractor-v5.0"
            else:
                metadata["is_scanned"] = True
        except Exception as pdf_err:
            logger.warning(
                "pypdf extraction failed for %s; considering OCR: %s",
                filename, pdf_err,
            )
            metadata["is_scanned"] = True
            metadata["direct_text_error"] = str(pdf_err)

    # FORCE_TEXT must not silently switch to OCR.
    if normalized_mode == "FORCE_TEXT" and not extracted_text and ext != ".txt":
        metadata["extraction_status"] = "FAILED"
        metadata["extraction_error"] = (
            "No embedded text was available; FORCE_TEXT does not run OCR."
        )
        return "", "NO_TEXT_EXTRACTED", metadata

    should_ocr = (
        normalized_mode in {"AUTO", "FORCE_OCR"}
        and not extracted_text
        and (ext in SUPPORTED_IMAGE_EXTENSIONS or (ext == ".pdf" and metadata.get("is_scanned")) or (ext == ".pdf" and normalized_mode == "FORCE_OCR"))
    )

    if should_ocr:
        try:
            import pytesseract
            configure_tesseract(pytesseract)
            page_texts = []
            preprocessing_results = []

            if ext in SUPPORTED_IMAGE_EXTENSIONS:
                with Image.open(file_path) as img:
                    page_text, prep_metadata = extract_image_text_with_preprocessing(
                        img, pytesseract
                    )
                    if page_text:
                        page_texts.append(page_text)
                    preprocessing_results.append(prep_metadata)

            elif ext == ".pdf":
                import fitz
                pdf_doc = fitz.open(file_path)
                try:
                    metadata["page_count"] = len(pdf_doc)
                    for page_index, page in enumerate(pdf_doc):
                        # 2x rasterization is retained for legibility; avoid
                        # unnecessarily rendering at higher resolution.
                        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                        page_image = Image.frombytes(
                            "RGB", [pix.width, pix.height], pix.samples
                        )
                        page_text, prep_metadata = extract_image_text_with_preprocessing(
                            page_image, pytesseract
                        )
                        if page_text:
                            page_texts.append(
                                f"--- [Page {page_index + 1}] ---\n{page_text}"
                            )
                        preprocessing_results.append(prep_metadata)
                finally:
                    pdf_doc.close()

            extracted_text = "\n\n".join(
                value.strip() for value in page_texts if value and value.strip()
            ).strip()
            if extracted_text:
                engine_name = "Tesseract-OCR-Engine-v5.0"
                metadata["preprocessing"] = preprocessing_results
            else:
                metadata["ocr_error"] = "OCR returned no readable text."
        except Exception as ocr_err:
            logger.exception("OCR failed for %s", filename)
            metadata["ocr_error"] = str(ocr_err)

    # Direct text files.
    if not extracted_text and ext == ".txt":
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as handle:
                content = handle.read(1_000_000)
            if any(char.isalnum() for char in content) and len(content.strip()) > 10:
                extracted_text = content.strip()
                engine_name = "Direct-Text-Stream-Reader"
        except OSError as exc:
            metadata["text_read_error"] = str(exc)

    if not extracted_text:
        metadata["extraction_status"] = "FAILED"
        metadata["extraction_error"] = (
            metadata.get("ocr_error")
            or metadata.get("direct_text_error")
            or "No readable text could be extracted."
        )
        return "", "NO_TEXT_EXTRACTED", metadata

    metadata["extraction_status"] = "EXTRACTED"
    return extracted_text, engine_name, metadata


def parse_clinical_entities(raw_text: str) -> Tuple[List[ExtractedFieldItem], List[ExtractedLabItem], List[ExtractedMedicationItem]]:
    """Parse candidate clinical fields, lab investigations, and medications with confidence scores."""
    fields: List[ExtractedFieldItem] = []
    labs: List[ExtractedLabItem] = []
    meds: List[ExtractedMedicationItem] = []
    text_lower = raw_text.lower()

    # 1. Patient identity identifiers printed on source record
    pat_name_match = re.search(
        r"(?:Patient\s*(?:Name)?|Pt\.?\s*Name)[:\s]+([A-Za-z\s\.]+?)(?=\n|\r|,|\bAge\b|\bDate\b|\bRx\b|\bDiagnosis\b|\bGender\b|\bSex\b|$)",
        raw_text,
        re.IGNORECASE,
    )
    if pat_name_match:
        val = pat_name_match.group(1).strip(" \t\r\n,.")
        if len(val) >= 2 and not any(w in val.lower() for w in ["hospital", "clinic", "medical"]):
            fields.append(ExtractedFieldItem(
                field_name="patient_name",
                extracted_value=val[:80],
                confidence=0.90,
                status="UNVERIFIED",
            ))

    pat_id_match = re.search(r"(?:Patient\s*(?:ID|Code|UHID|MRN|Reg\s*No\.?)|UHID|MRN)[:\s]+([A-Za-z0-9\-_]+)", raw_text, re.IGNORECASE)
    if pat_id_match:
        candidate_id = pat_id_match.group(1).strip()[:40]
        placeholder_values = {"to", "tobeassigned", "na", "n/a", "none", "unknown", "notavailable", "pending", "null", "nil"}
        normalized_id = re.sub(r"[^a-z0-9]", "", candidate_id.casefold())
        if normalized_id and normalized_id not in placeholder_values:
            fields.append(ExtractedFieldItem(
                field_name="external_patient_id",
                extracted_value=candidate_id,
                confidence=0.92,
                status="UNVERIFIED",
            ))

    pat_age_match = re.search(r"\b(?:Age|Age/Sex|Age/Gender)[:\s]+(\d{1,3})\s*(?:yrs|years)?", raw_text, re.IGNORECASE)
    if pat_age_match:
        fields.append(ExtractedFieldItem(
            field_name="patient_age",
            extracted_value=pat_age_match.group(1).strip(),
            confidence=0.90,
            status="UNVERIFIED",
        ))

    # 1b. Demographic candidates. These remain UNVERIFIED and must never
    # overwrite the registered patient profile without a separate workflow.
    gender_match = re.search(
        r"\b(?:Gender|Sex)\s*[:=-]\s*(Male|Female|Other|Non[- ]?binary)\b",
        raw_text,
        re.IGNORECASE,
    )
    # Support common Age/Sex layouts such as "Age/Sex: 42/M" or "Age: 42, Sex: F".
    if not gender_match:
        gender_match = re.search(
            r"\bAge\s*/\s*(?:Sex|Gender)\s*[:=-]\s*\d{1,3}\s*[/, -]\s*(M|F|Male|Female)\b",
            raw_text,
            re.IGNORECASE,
        )
    if gender_match:
        gender_value = gender_match.group(1).strip().casefold()
        gender_value = {"m": "Male", "f": "Female"}.get(gender_value, gender_value.title())
        fields.append(ExtractedFieldItem(
            field_name="gender",
            extracted_value=gender_value,
            confidence=0.90,
            status="UNVERIFIED",
        ))

    blood_group_match = re.search(
        r"\b(?:Blood\s*Group|Blood\s*Type|ABO\s*(?:Group|Type))\s*[:=-]?\s*"
        r"(AB\s*[+-]|A\s*[+-]|B\s*[+-]|O\s*[+-]|AB|A|B|O)(?=$|[\s,;])",
        raw_text,
        re.IGNORECASE,
    )
    if blood_group_match:
        blood_group_value = re.sub(r"\s+", "", blood_group_match.group(1)).upper()
        fields.append(ExtractedFieldItem(
            field_name="blood_group",
            extracted_value=blood_group_value,
            confidence=0.90,
            status="UNVERIFIED",
        ))

    # 2. Document Date extraction
    date_matches = re.findall(
        r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b",
        raw_text,
    )
    for candidate_date in date_matches:
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", candidate_date):
                datetime.strptime(candidate_date, "%Y-%m-%d")
            else:
                # Accept only unambiguous day/month/year or month/day/year
                # values where one of the first two components exceeds 12.
                parts = re.split(r"[/-]", candidate_date)
                first, second, year = map(int, parts)
                if first <= 12 and second <= 12:
                    continue
                fmt = "%d/%m/%Y" if first > 12 else "%m/%d/%Y"
                if len(parts[2]) == 2:
                    fmt = fmt.replace("%Y", "%y")
                datetime.strptime(candidate_date, fmt)
        except (ValueError, TypeError):
            continue
        fields.append(ExtractedFieldItem(
            field_name="document_date",
            extracted_value=candidate_date,
            confidence=0.90,
            is_uncertain=False,
            status="UNVERIFIED",
        ))
        break

    # 3. Facility / Clinic / Hospital Name
    fac_match = re.search(r"([A-Z][A-Za-z0-9\s&]+(?:Hospital|Clinic|Medical Center|Care Center|Healthcare|Dispensary))", raw_text)
    if fac_match:
        fac_val = fac_match.group(1).strip()
        fields.append(ExtractedFieldItem(
            field_name="facility_name",
            extracted_value=fac_val[:100],
            confidence=0.88,
            status="UNVERIFIED",
        ))

    # 4. Doctor Name
    doc_match = re.search(r"(?:Dr\.?|Doctor)\s+([A-Z][a-zA-Z\s\.]+)", raw_text)
    if doc_match:
        doc_val = doc_match.group(1).strip()
        fields.append(ExtractedFieldItem(
            field_name="doctor_name",
            extracted_value=f"Dr. {doc_val}"[:60],
            confidence=0.87,
            status="UNVERIFIED",
        ))

    # 5. Known Diagnoses & Chronic Conditions
    for cond in KNOWN_CONDITIONS:
        if cond.lower() in text_lower and not _mention_is_explicitly_negated(raw_text, cond):
            fields.append(ExtractedFieldItem(
                field_name="condition",
                extracted_value=cond,
                confidence=0.90,
                status="UNVERIFIED",
            ))

    # 6. Structured Medications with Dosage, Frequency, Duration
    for med in KNOWN_MEDICATIONS:
        if med.lower() in text_lower and not _mention_is_explicitly_negated(raw_text, med):
            # Look for dosage patterns near the medication name
            pattern = re.compile(
                rf"{re.escape(med)}\s*([0-9]+\s*(?:mg|mcg|g|ml|IU))?\s*([0-9\s\-\/]+|OD|BD|TDS|QID|HS|PRN|SOS|once daily|twice daily)?\s*(?:for\s*([0-9]+\s*(?:days?|weeks?|months?)))?",
                re.IGNORECASE,
            )
            match = pattern.search(raw_text)
            dosage = None
            freq = None
            dur = None
            is_unc = False

            if match:
                dosage = match.group(1)
                freq = match.group(2)
                dur = match.group(3)

            # If dosage is completely missing or illegible, mark is_uncertain
            if not dosage:
                is_unc = True

            meds.append(ExtractedMedicationItem(
                medicine_name=med,
                dosage=dosage.strip() if dosage else None,
                frequency=freq.strip() if freq else None,
                duration=dur.strip() if dur else None,
                confidence=0.88 if dosage else 0.70,
                is_uncertain=is_unc,
            ))

            fields.append(ExtractedFieldItem(
                field_name="medication",
                extracted_value=f"{med} {dosage or ''}".strip(),
                confidence=0.88 if dosage else 0.70,
                is_uncertain=is_unc,
                status="UNVERIFIED",
            ))

    # 7. Known Allergies
    no_known_allergies = bool(re.search(
        r"\b(?:no known allergies|no known drug allergies|nkda|nil known allergies)\b",
        raw_text, re.IGNORECASE
    ))
    for alg in KNOWN_ALLERGIES:
        if alg.lower() in text_lower and not no_known_allergies and not _mention_is_explicitly_negated(raw_text, alg):
            fields.append(ExtractedFieldItem(
                field_name="allergy",
                extracted_value=alg,
                confidence=0.86,
                status="UNVERIFIED",
            ))

    # 8. Laboratory Investigations.
    # Preserve only source-printed units and reference ranges. The parser does
    # not invent a laboratory-specific reference interval.
    reference_range_re = re.compile(
        r"(?:ref(?:erence)?(?:\s+range)?|normal\s+range)\s*[:=]?\s*"
        r"([<>≤≥]?\s*\d[\d,]*(?:\.\d+)?"
        r"(?:\s*[-–]\s*[<>≤≥]?\s*\d[\d,]*(?:\.\d+)?)?"
        r"(?:\s*[a-zA-Z/%µμ]+)?)",
        re.IGNORECASE,
    )

    for pattern, name, _default_unit, _default_range in LAB_TEST_PATTERNS:
        # Multiple occurrences are retained, since reports may contain serial
        # measurements. Each remains an unverified candidate.
        for match in re.finditer(pattern, raw_text, re.IGNORECASE):
            res_val = match.group(1).strip()
            extracted_unit = (
                match.group(2).strip()
                if match.lastindex and match.lastindex >= 2 and match.group(2)
                else None
            )
            line_start = raw_text.rfind("\n", 0, match.start()) + 1
            line_end = raw_text.find("\n", match.end())
            if line_end < 0:
                line_end = len(raw_text)
            source_line = raw_text[line_start:line_end]
            range_match = reference_range_re.search(source_line)
            printed_reference_range = range_match.group(1).strip() if range_match else None

            is_abnormal = False
            flag = None
            clinically_assessed = False
            try:
                numeric_value = float(res_val.replace(",", ""))
                normalized_unit = (
                    (extracted_unit or "").strip().lower().replace(" ", "")
                )
                if name == "HbA1c" and normalized_unit == "%" and numeric_value >= 6.5:
                    is_abnormal, flag, clinically_assessed = True, "HIGH", True
                elif name == "Fasting Blood Sugar" and normalized_unit == "mg/dl":
                    if numeric_value > 125:
                        is_abnormal, flag, clinically_assessed = True, "HIGH", True
                    elif numeric_value < 70:
                        is_abnormal, flag, clinically_assessed = True, "LOW", True
                    else:
                        clinically_assessed = True
                elif name == "Serum Creatinine" and normalized_unit == "mg/dl" and numeric_value > 1.3:
                    is_abnormal, flag, clinically_assessed = True, "HIGH", True
                elif name == "Hemoglobin" and normalized_unit == "g/dl" and numeric_value < 12.0:
                    is_abnormal, flag, clinically_assessed = True, "LOW", True
                elif name == "TSH" and normalized_unit in {"uiu/ml", "miu/l"}:
                    if numeric_value > 4.5:
                        is_abnormal, flag, clinically_assessed = True, "HIGH", True
                    elif numeric_value < 0.4:
                        is_abnormal, flag, clinically_assessed = True, "LOW", True
                    else:
                        clinically_assessed = True
            except (TypeError, ValueError):
                if str(res_val).lower() in {"positive", "trace", "1+", "2+", "3+"}:
                    is_abnormal, flag, clinically_assessed = True, "ABNORMAL", True

            labs.append(ExtractedLabItem(
                test_name=name,
                result_value=res_val,
                unit=extracted_unit,
                reference_range=printed_reference_range,
                is_abnormal=is_abnormal,
                flag=flag,
                confidence=0.90 if extracted_unit else 0.70,
                is_uncertain=(
                    not bool(extracted_unit)
                    or not clinically_assessed
                ),
            ))

    # 9. Imaging Findings
    img_match = re.search(r"(?:X-?Ray|CXR|Chest X-?Ray|Ultrasound|USG|CT Scan|MRI)[:\s]+([^\n\r\.]+)", raw_text, re.IGNORECASE)
    if img_match:
        findings = img_match.group(0).strip()
        fields.append(ExtractedFieldItem(
            field_name="imaging_finding",
            extracted_value=findings[:150],
            confidence=0.85,
            status="UNVERIFIED",
        ))

    return fields, labs, meds
