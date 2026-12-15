import json
import csv
from pathlib import Path

report_path = Path("reports/model_evaluation_report.json")
output_dir = Path("reports/official_model_evaluation")
output_dir.mkdir(parents=True, exist_ok=True)

with report_path.open(encoding="utf-8") as f:
    report = json.load(f)

labels = [1, 2, 3, 4, 5]
summary_rows = []

for model in report["models"]:
    test = model["holdout_test"]
    cm = test["confusion_matrix"]
    name = model["model_name"]

    # Export each 5x5 confusion matrix.
    matrix_path = output_dir / f"{name}_confusion_matrix.csv"
    with matrix_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Actual / Predicted", *[f"Acuity {x}" for x in labels]])
        for label, row in zip(labels, cm):
            writer.writerow([f"Acuity {label}", *row])

    # Derive per-class precision, recall and F1 from the matrix.
    class_metrics = {}
    for i, label in enumerate(labels):
        tp = cm[i][i]
        actual_count = sum(cm[i])
        predicted_count = sum(row[i] for row in cm)
        precision = tp / predicted_count if predicted_count else 0.0
        recall = tp / actual_count if actual_count else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if precision + recall else 0.0
        class_metrics[label] = (precision, recall, f1)

    summary_rows.append({
        "model": name,
        "feature_set": model["feature_set"],
        "accuracy": test["accuracy"],
        "macro_f1": test["macro_f1"],
        "balanced_accuracy": test["balanced_accuracy"],
        "acuity_1_recall": class_metrics[1][1],
        "acuity_2_recall": class_metrics[2][1],
        "high_urgency_recall_1_2": test["high_urgency_recall_acuity_1_2"],
        "acuity_1_2_undertriage_count": sum(cm[i][j] for i in (0, 1) for j in (2, 3, 4)),
        "acuity_1_precision": class_metrics[1][0],
        "acuity_1_f1": class_metrics[1][2],
        "acuity_2_precision": class_metrics[2][0],
        "acuity_2_f1": class_metrics[2][2],
    })

summary_path = output_dir / "all_models_holdout_metrics.csv"
with summary_path.open("w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=summary_rows[0].keys())
    writer.writeheader()
    writer.writerows(summary_rows)

print("Evaluation export complete.")
print("Dataset:", report.get("dataset"))
print("Split:", report.get("split_strategy"))
print("Champion:", report.get("champion_model"))
print("Holdout samples:", report.get("test_samples"))
print("Models exported:", len(summary_rows))
print("Output folder:", output_dir.resolve())
print("Summary:", summary_path.resolve())
print("Confusion matrices: 10 CSV files")
