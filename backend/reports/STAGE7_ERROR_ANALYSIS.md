# Stage 7 — Holdout error analysis

This report analyzes the Stage 6 finalist holdout confusion matrices. Rows are true acuity and columns are predicted acuity (1–5). It does not use new model training.

## Main observations

- The most frequent cross-class confusion is between Acuity 3 and 4.
- Some Acuity 4 records are classified as Acuity 3 or 5.
- High-urgency misses mostly involve Acuity 2 predicted as Acuity 3, while Acuity 1 errors mostly land in Acuity 2.
- Model B XGBoost has the highest reported finalist test Macro F1; B Random Forest has the highest combined high-urgency recall among finalists in Stage 6. Do not treat this as a clinical model selection decision.

## Limitations

- This is aggregated confusion-matrix analysis, not patient-level review.
- Calibration is not assessed; probability outputs were not included in the report.
- Dataset labels are ED triage acuity proxies and are not validated OPD urgency labels.
- The limited tuning sample and reproducibility should be audited before final reporting.

## Detailed metrics

Per-class recall and precision are included in `stage7_error_analysis.json` for each finalist.
