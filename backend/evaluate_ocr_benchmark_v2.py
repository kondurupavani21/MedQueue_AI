"""
MedQueue AI - OCR benchmark evaluator v2
Read-only evaluation. Does not call OCR and does not access MongoDB.

Metric design:
- Scalar fields: normalized text presence (format tolerant).
- Medication fields: medicine name, strength, and instruction fragments are
  evaluated independently where the ground truth allows.
- Laboratory fields: test name, result, unit and reference range are checked
  individually; row association is explicitly NOT validated.
- Checklist: never guesses YES/NO association from OCR line order. All eight
  states are marked NEEDS_VISUAL_VERIFICATION.
"""

import csv
import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent / "ocr_benchmark"
GT_PATH = BASE_DIR / "ground_truth.json"
RESULTS_PATH = BASE_DIR / "ocr_benchmark_results.json"
JSON_OUT = BASE_DIR / "ocr_benchmark_evaluation_v2.json"
CSV_OUT = BASE_DIR / "ocr_benchmark_evaluation_v2.csv"


def clean_text(value):
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    # Repair common UTF-8-as-Windows-1252 display artifacts.
    for bad, good in (
        ("â€”", " "), ("â€“", " "), ("—", " "), ("–", " "),
        ("Â", " "), ("°", " "), ("º", " "),
    ):
        text = text.replace(bad, good)
    text = text.replace("ı", "i")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def tokens(value):
    return re.findall(r"[a-z]+|[0-9]+(?:\.[0-9]+)?|[%/+]", clean_text(value))


def normalized_presence(ocr_text, expected):
    """
    Whitespace/punctuation tolerant token-sequence matching.
    Numeric values and units remain explicit tokens.
    """
    actual_tokens = tokens(ocr_text)
    expected_tokens = tokens(expected)
    if not expected_tokens:
        return False
    width = len(expected_tokens)
    return any(actual_tokens[i:i + width] == expected_tokens
               for i in range(len(actual_tokens) - width + 1))


def add_check(rows, result, field, expected, matched, metric,
              observed=None, status=None, note=None):
    rows.append({
        "sample_id": result.get("sample_id"),
        "format": result.get("format"),
        "filename": result.get("filename"),
        "field": field,
        "expected": expected,
        "observed": observed if observed is not None else "",
        "matched": matched if matched is not None else "",
        "status": status or ("MATCH" if matched else "MISMATCH"),
        "metric_type": metric,
        "note": note or "",
    })


def check_scalar(rows, result, field, expected, text):
    matched = normalized_presence(text, expected)
    add_check(rows, result, field, expected, matched,
              "normalized_text_presence", observed="See extracted_text")


def medication_components(medication):
    """
    Split a ground-truth medication phrase into independently testable parts.
    Expected examples:
      'Metformin 500 mg — twice daily after meals'
      'Antacid suspension — dose as directed on label; verify with clinician'
    """
    parts = re.split(r"\s+[—–-]\s+", medication, maxsplit=1)
    left = parts[0].strip()
    instruction = parts[1].strip() if len(parts) > 1 else ""

    # Keep medicine name and strength as a single identity phrase.
    # Remove optional tablet-count wording from instruction comparison only.
    instruction = re.sub(
        r"\b\d+\s*(?:tab(?:let)?s?|caps?(?:ule)?s?)\b",
        " ",
        instruction,
        flags=re.IGNORECASE,
    )
    instruction = re.sub(r"\s+", " ", instruction).strip()
    return left, instruction


def evaluate_medications(rows, result, medications, text):
    for index, medication in enumerate(medications, 1):
        identity, instruction = medication_components(medication)
        identity_ok = normalized_presence(text, identity)
        add_check(
            rows, result, f"medication_{index}.name_strength",
            identity, identity_ok, "normalized_medication_identity",
            observed="See extracted_text",
            note="Medicine name and strength checked together.",
        )
        if instruction:
            instruction_ok = normalized_presence(text, instruction)
            add_check(
                rows, result, f"medication_{index}.instruction",
                instruction, instruction_ok, "normalized_instruction_presence",
                observed="See extracted_text",
                note="Tablet/capsule count wording is ignored; timing/frequency words are retained.",
            )


def evaluate_lab(rows, result, tests, text):
    for index, test in enumerate(tests, 1):
        for component in ("name", "result", "unit", "reference_range"):
            expected = test[component]
            matched = normalized_presence(text, expected)

            note = "Individual text presence only; correct test-row association is not established."
            # Do not silently treat I/l OCR ambiguity as a pass.
            if test["name"].casefold() == "tsh" and component == "unit":
                note += " Manually verify uppercase I versus lowercase l in mIU/L."
            add_check(
                rows, result, f"test_{index}_{component}",
                expected, matched, "normalized_lab_component_presence",
                observed="See extracted_text", note=note,
            )


def evaluate_checklist(rows, result, checklist):
    for key, expected in checklist.items():
        add_check(
            rows, result, f"checklist.{key}", str(expected).lower(),
            None, "visual_checkbox_verification",
            observed="NOT EVALUATED",
            status="NEEDS_VISUAL_VERIFICATION",
            note="OCR reading order is insufficient to associate checkbox state with its label. Inspect source image/PDF visually.",
        )


def main():
    for path in (GT_PATH, RESULTS_PATH):
        if not path.exists():
            raise FileNotFoundError(f"Required file not found: {path}")

    ground_truth = json.loads(GT_PATH.read_text(encoding="utf-8-sig"))
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8-sig"))
    gt_map = {item["sample_id"]: item["ground_truth"] for item in ground_truth}

    rows = []
    for result in results:
        sample_id = result["sample_id"]
        gt = gt_map.get(sample_id)
        if gt is None:
            print(f"WARNING: no ground truth for {sample_id}; skipped")
            continue

        text = result.get("extracted_text", "")
        if sample_id in ("OCR-01", "OCR-02"):
            for field in ("patient_name", "patient_id", "age_sex", "date",
                          "bp", "weight", "diagnosis"):
                check_scalar(rows, result, field, gt[field], text)
            if sample_id == "OCR-02":
                evaluate_medications(rows, result, gt["medications"], text)
            else:
                for i, medication in enumerate(gt.get("medications", []), 1):
                    check_scalar(rows, result, f"medication_{i}", medication, text)

        elif sample_id == "OCR-03":
            for field in ("patient_name", "patient_id", "age", "sex",
                          "blood_group", "complaint", "duration",
                          "past_history", "allergies", "bp", "pulse",
                          "temperature", "spo2", "assessment"):
                check_scalar(rows, result, field, gt[field], text)

        elif sample_id == "OCR-04":
            for field in ("patient_name", "patient_id", "age_sex"):
                check_scalar(rows, result, field, gt[field], text)
            evaluate_lab(rows, result, gt["tests"], text)

        elif sample_id == "OCR-05":
            for field in ("patient_name", "patient_id", "age_sex", "notes"):
                check_scalar(rows, result, field, gt[field], text)
            evaluate_checklist(rows, result, gt["checklist"])

    # Only objectively scored text checks enter the coverage denominator.
    scored = [r for r in rows if r["matched"] in (True, False)]
    matched_count = sum(r["matched"] is True for r in scored)
    total_scored = len(scored)
    coverage = matched_count / total_scored * 100 if total_scored else 0

    grouped = defaultdict(lambda: {"matched": 0, "total": 0, "visual": 0})
    for row in rows:
        key = (row["sample_id"], row["format"])
        if row["status"] == "NEEDS_VISUAL_VERIFICATION":
            grouped[key]["visual"] += 1
        elif row["matched"] in (True, False):
            grouped[key]["total"] += 1
            grouped[key]["matched"] += int(row["matched"] is True)

    print("\nMEDQUEUE AI - OCR BENCHMARK EVALUATION V2")
    print("=" * 86)
    print("V2 separates text matching from checkbox visual verification.")
    print("Coverage excludes checkbox states awaiting visual review.\n")
    for (sample_id, fmt), counts in sorted(grouped.items()):
        if counts["total"]:
            pct = counts["matched"] / counts["total"] * 100
            print(f"{sample_id:7} {fmt.upper():6} {counts['matched']:3}/{counts['total']:<3} {pct:6.2f}%"
                  f"   Visual checks pending: {counts['visual']}")
        else:
            print(f"{sample_id:7} {fmt.upper():6} No text checks"
                  f"   Visual checks pending: {counts['visual']}")

    pending_visual = sum(r["status"] == "NEEDS_VISUAL_VERIFICATION" for r in rows)
    mismatches = [r for r in scored if r["matched"] is False]
    print("-" * 86)
    print(f"Normalized text-presence coverage: {matched_count}/{total_scored} ({coverage:.2f}%)")
    print(f"Text mismatches requiring review: {len(mismatches)}")
    print(f"Checkbox states requiring visual verification: {pending_visual}")
    print("\nThis is not CER/WER, field-association accuracy, or clinical accuracy.")

    report = {
        "evaluation_version": 2,
        "evaluation_type": "normalized_text_presence_with_visual_checkbox_review",
        "clinical_accuracy_claim": False,
        "text_checks_matched": matched_count,
        "text_checks_total": total_scored,
        "normalized_text_presence_coverage_percent": round(coverage, 2),
        "text_mismatches": len(mismatches),
        "checkbox_states_needing_visual_verification": pending_visual,
        "results_by_sample_and_format": [
            {
                "sample_id": sample_id,
                "format": fmt,
                "matched": values["matched"],
                "total_text_checks": values["total"],
                "text_presence_percent": round(
                    values["matched"] / values["total"] * 100, 2
                ) if values["total"] else None,
                "checkboxes_pending_visual_review": values["visual"],
            }
            for (sample_id, fmt), values in sorted(grouped.items())
        ],
        "field_checks": rows,
        "limitations": [
            "Text presence does not prove correct field association.",
            "Medication name/strength and instruction fragments are checked independently, not clinically validated.",
            "Laboratory components are checked individually; row association is not verified.",
            "TSH unit I/l ambiguity requires manual review.",
            "Checkbox states are deliberately excluded from text coverage pending visual verification.",
            "Ground truth lacks complete verbatim transcriptions for CER/WER.",
            "Tesseract confidence is not clinical accuracy.",
        ],
    }

    JSON_OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    with CSV_OUT.open("w", newline="", encoding="utf-8-sig") as f:
        columns = [
            "sample_id", "format", "filename", "field", "expected",
            "observed", "matched", "status", "metric_type", "note",
        ]
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nJSON report: {JSON_OUT}")
    print(f"CSV report:  {CSV_OUT}")


if __name__ == "__main__":
    main()
