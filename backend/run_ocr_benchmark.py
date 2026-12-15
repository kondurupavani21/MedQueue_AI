"""
Run the MedQueue AI five-sample OCR benchmark locally.

Run from the backend directory:
    python run_ocr_benchmark.py

Expected extracted dataset layout:
    backend/
      ocr_benchmark/
        ground_truth.json
        documents/
          OCR-01_...
"""
import json
from pathlib import Path
from app.services.ocr_service import extract_clinical_text

ROOT = Path(__file__).resolve().parent
BENCHMARK_DIR = ROOT / "ocr_benchmark"
GROUND_TRUTH = BENCHMARK_DIR / "ground_truth.json"
OUTPUT = BENCHMARK_DIR / "ocr_benchmark_results.json"

def main():
    if not GROUND_TRUTH.is_file():
        raise FileNotFoundError(
            f"Missing {GROUND_TRUTH}. Extract the benchmark ZIP into "
            f"{BENCHMARK_DIR} so ground_truth.json and documents/ are inside it."
        )

    samples = json.loads(GROUND_TRUTH.read_text(encoding="utf-8"))
    results = []

    for sample in samples:
        for format_key in ("image_file", "pdf_file"):
            relative_path = sample.get(format_key)
            if not relative_path:
                continue

            file_path = BENCHMARK_DIR / relative_path
            if not file_path.is_file():
                print(f"SKIPPED: missing file: {file_path}")
                continue

            text, engine, metadata = extract_clinical_text(
                str(file_path), file_path.name
            )

            result = {
                "sample_id": sample["sample_id"],
                "document_type": sample["document_type"],
                "format": format_key.replace("_file", ""),
                "filename": file_path.name,
                "engine": engine,
                "extraction_status": metadata.get("extraction_status"),
                "extracted_text": text,
                "metadata": metadata,
                "ground_truth": sample["ground_truth"],
            }
            results.append(result)

            print("\n" + "=" * 76)
            print(
                f'{sample["sample_id"]} | {sample["document_type"]} | '
                f'{file_path.suffix.upper()}'
            )
            print("ENGINE:", engine)
            print("STATUS:", metadata.get("extraction_status"))
            print("TEXT:\n", text)
            print("METADATA:", metadata)

    OUTPUT.write_text(
        json.dumps(results, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("\n" + "=" * 76)
    print(f"Completed: {len(results)} document runs")
    print(f"Results saved to: {OUTPUT}")
    print("Read-only OCR benchmark: no MongoDB writes were performed.")

if __name__ == "__main__":
    main()
