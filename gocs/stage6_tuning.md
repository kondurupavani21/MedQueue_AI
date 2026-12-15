# Stage 6 targeted tuning

This stage runs a small, fixed hyperparameter grid for XGBoost and Random Forest across Model A (current encounter) and Model B (current + history). The tuning experiment used a 20,000-row subset to stay within available execution resources. It is exploratory and not a definitive large-scale optimization.

Selection uses validation score = 0.5 * Macro F1 + 0.5 * combined Acuity 1/2 recall. The holdout test was evaluated only after choosing one config per family/feature-set from validation. This score is a research heuristic, not a clinically validated utility function. Dataset labels are ED-derived triage acuity, not validated OPD urgency.

Selected finalists and artifacts are stored under `backend/models/stage6_*_tuned.joblib`; report at `backend/reports/stage6_tuning_report.json`. Training data files are not included in this archive.
