# Stage 8 — Probability Calibration Audit

## Purpose
Evaluate raw probability reliability for four Stage 6 finalist models. This is evaluation only; no calibration transform was fitted and no model was replaced.

## Method
- Reconstructed the fixed Stage 6 20,000-row subset and random_state=42 stratified 70/15/15 split using project dataset loader.
- Evaluated test partition (3,000 rows) for A XGB, A RF, B XGB, B RF.
- Metrics: multiclass log loss; multiclass Brier (mean per-sample sum of squared class-probability errors); and confidence-bin accuracy vs mean max predicted probability.
- Bins: 0.2–0.4, 0.4–0.6, 0.6–0.8, 0.8–1.0.

## Results
| Model | Accuracy | Log loss (lower better) | Multiclass Brier (lower better) | Mean max confidence |
|---|---:|---:|---:|---:|
| A XGB | 0.8390 | 0.3641 | 0.2197 | 0.8147 |
| A RF | 0.8237 | 0.4044 | 0.2434 | 0.8083 |
| B XGB | 0.8550 | 0.3415 | 0.2017 | 0.8179 |
| B RF | 0.8393 | 0.3823 | 0.2278 | 0.8097 |

## Confidence-bin observation
For all four models, the 0.8–1.0 maximum-confidence bin contained most test samples and showed accuracy of approximately 95.1–96.8%, higher than the lower-confidence bins. This bin-level result is not a guarantee for an individual case and does not establish clinical calibration.

Detailed bin data and results are in `stage8_calibration_report.json`.

## Limitations and safety
- Data are ED-derived proxy labels, not validated OPD triage labels.
- This is a limited fixed subset and single test split; calibration may vary by site, population, time, and class.
- Confidence-bin accuracy is only a coarse reliability check; calibration curves, per-class calibration, uncertainty-based abstention, external validation, and prospective evaluation remain outstanding.
- No probability-calibration method (e.g. temperature scaling or isotonic calibration) was fitted, and no threshold is proposed for clinical use.
- The system must not use confidence to bypass emergency screening or clinician assessment.
