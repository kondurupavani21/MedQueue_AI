"""
MedQueue AI - OCR benchmark evaluator
Read-only: reads ground_truth.json and ocr_benchmark_results.json.
Does not call the OCR engine and does not access MongoDB.
"""

import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent / "ocr_benchmark"
GROUND_TRUTH_PATH = BASE_DIR / "ground_truth.json"
RESULTS_PATH = BASE_DIR / "ocr_benchmark_results.json"
REPORT_PATH = BASE_DIR / "ocr_benchmark_evaluation.json"
CSV_PATH = BASE_DIR / "ocr_benchmark_evaluation.csv"


def normalize(value):
    """Normalize text for conservative, punctuation-insensitive comparison."""
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    # Normalize common mojibake dash sequences as separators.
    text = text.replace("â€”", " ").replace("â€“", " ").replace("—", " ").replace("–", " ")
    text = text.replace("°", " ")
    # Treat attached units consistently: "36.9C" == "36.9 C".
    text = re.sub(r"(?<=\\d)(?=[a-z])", " ", text)
    text = re.sub(r"(?<=[a-z])(?=\\d)", " ", text)
    return " ".join(re.findall(r"[a-z0-9.+/%]+", text))


def contains_expected(ocr_text, expected):
    expected_norm = normalize(expected)
    text_norm = normalize(ocr_text)
    if not expected_norm:
        return False
    # Token-boundary matching avoids accidental substring matches.
    return f" {expected_norm} " in f" {text_norm} "


def scalar_checks(sample_id, gt, text):
    checks = []

    def add(field, expected):
        checks.append({
            "field": field,
            "expected": expected,
            "matched": contains_expected(text, expected),
            "metric_type": "text_presence_proxy",
        })

    if sample_id in ("OCR-01", "OCR-02"):
        for field in ("patient_name", "patient_id", "age_sex", "date", "bp",
                      "weight", "diagnosis"):
            add(field, gt[field])
        for i, medication in enumerate(gt.get("medications", []), 1):
            add(f"medication_{i}", medication)

    elif sample_id == "OCR-03":
        for field in ("patient_name", "patient_id", "age", "sex", "blood_group",
                      "complaint", "duration", "past_history", "allergies",
                      "bp", "pulse", "temperature", "spo2", "assessment"):
            add(field, gt[field])

    elif sample_id == "OCR-04":
        for field in ("patient_name", "patient_id", "age_sex"):
            add(field, gt[field])
        for i, test in enumerate(gt.get("tests", []), 1):
            for component in ("name", "result", "unit", "reference_range"):
                add(f"test_{i}_{component}", test[component])

    elif sample_id == "OCR-05":
        for field in ("patient_name", "patient_id", "age_sex", "notes"):
            add(field, gt[field])

    return checks


def checkbox_checks(gt, text):
    """
    Check whether a YES/NO token appears immediately after each checklist
    label in the OCR text's line order. This is only an adjacency proxy:
    OCR reading order may not preserve the visual checkbox-column mapping.
    """
    labels = {
        "identity_confirmed": "Identity confirmed",
        "previous_records_available": "Previous records available",
        "medication_list_reviewed": "Medication list reviewed",
        "allergy_status_recorded": "Drug allergy status recorded",
        "vital_signs_measured": "Vital signs measured",
        "emergency_red_flags_identified": "Emergency red flags identified",
        "consent_for_document_upload": "Consent for document upload",
        "clinician_review_completed": "Clinician review completed",
    }

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    norm_lines = [normalize(line) for line in lines]
    checks = []

    for key, label in labels.items():
        label_norm = normalize(label)
        found_index = next(
            (i for i, line in enumerate(norm_lines) if label_norm in line),
            None
        )
        observed = None
        if found_index is not None:
            # If YES/NO occurs on the same line after the label, use it.
            same_line = norm_lines[found_index]
            if re.search(r"\byes\b", same_line):
                observed = True
            elif re.search(r"\bno\b", same_line):
                observed = False
            else:
                # Otherwise inspect the next non-empty line only.
                for candidate in norm_lines[found_index + 1:found_index + 2]:
                    if candidate == "yes":
                        observed = True
                    elif candidate == "no":
                        observed = False

        expected = bool(gt[key])
        checks.append({
            "field": f"checklist.{key}",
            "expected": expected,
            "observed": observed,
            "matched": observed is not None and observed == expected,
            "metric_type": "checkbox_adjacency_proxy",
        })

    return checks


def main():
    if not GROUND_TRUTH_PATH.exists():
        raise FileNotFoundError(f"Missing: {GROUND_TRUTH_PATH}")
    if not RESULTS_PATH.exists():
        raise FileNotFoundError(f"Missing: {RESULTS_PATH}")

    ground_truth = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8-sig"))
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8-sig"))

    gt_by_id = {item["sample_id"]: item for item in ground_truth}
    report_rows = []
    grouped = defaultdict(lambda: {"matched": 0, "total": 0})

    for result in results:
        sample_id = result["sample_id"]
        if sample_id not in gt_by_id:
            print(f"WARNING: no ground truth found for {sample_id}; skipped")
            continue

        gt = gt_by_id[sample_id]["ground_truth"]
        text = result.get("extracted_text", "")
        checks = scalar_checks(sample_id, gt, text)

        if sample_id == "OCR-05":
            checks.extend(checkbox_checks(gt.get("checklist", {}), text))

        for check in checks:
            check["sample_id"] = sample_id
            check["format"] = result.get("format", "unknown")
            check["filename"] = result.get("filename", "")
            report_rows.append(check)
            key = (sample_id, result.get("format", "unknown"))
            grouped[key]["total"] += 1
            grouped[key]["matched"] += int(check["matched"])

    print("\nMEDQUEUE AI - OCR BENCHMARK EVALUATION")
    print("=" * 72)
    print("These are text-presence and checkbox-adjacency proxies, not clinical accuracy.")
    print()

    for (sample_id, fmt), counts in sorted(grouped.items()):
        total = counts["total"]
        matched = counts["matched"]
        pct = (matched / total * 100) if total else 0
        print(f"{sample_id:7} {fmt.upper():6}  {matched:3}/{total:<3}  {pct:6.2f}%")

    total_matched = sum(v["matched"] for v in grouped.values())
    total_checks = sum(v["total"] for v in grouped.values())
    overall = (total_matched / total_checks * 100) if total_checks else 0
    print("-" * 72)
    print(f"Overall lexical/proxy coverage: {total_matched}/{total_checks} ({overall:.2f}%)")
    print("\nNOTE: A match does not prove correct field association or clinical safety.")

    report = {
        "evaluation_type": "text_presence_and_checkbox_adjacency_proxy",
        "clinical_accuracy_claim": False,
        "total_checks": total_checks,
        "matched_checks": total_matched,
        "overall_proxy_coverage_percent": round(overall, 2),
        "results_by_sample_and_format": [
            {
                "sample_id": sample_id,
                "format": fmt,
                "matched": counts["matched"],
                "total": counts["total"],
                "proxy_coverage_percent": round(
                    counts["matched"] / counts["total"] * 100, 2
                ) if counts["total"] else 0,
            }
            for (sample_id, fmt), counts in sorted(grouped.items())
        ],
        "field_checks": report_rows,
        "limitations": [
            "Text presence does not prove that a value is assigned to the correct field.",
            "Medication phrase matching is not a clinical medication validation.",
            "Laboratory components are checked individually, not as verified row associations.",
            "Checkbox adjacency is vulnerable to OCR reading-order errors.",
            "Ground truth does not provide complete verbatim transcriptions for CER/WER.",
            "Tesseract confidence is not clinical accuracy.",
        ],
    }

    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        import csv
        with CSV_PATH.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "sample_id", "format", "filename", "field", "expected",
                    "observed", "matched", "metric_type"
                ],
                extrasaction="ignore",
            )
            writer.writeheader()
            writer.writerows(report_rows)
        print(f"\nDetailed JSON: {REPORT_PATH}")
        print(f"Detailed CSV:  {CSV_PATH}")
    except OSError as exc:
        print(f"\nCSV export could not be written: {exc}")
        print(f"Detailed JSON: {REPORT_PATH}")


if __name__ == "__main__":
    main()
