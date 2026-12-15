# Stage 9 — Thresholds, uncertainty handling and safe prioritization safeguards

## Implemented (operational review flags, not clinical thresholds)
- Added configurable review triggers in ML inference: maximum-class confidence below 0.60, top-two probability margin below 0.15, three or more missing vital measurements, a model prediction in acuity 1–2, and emergency-screening escalation.
- Added `review_required` and `review_reasons` to the ML prediction API response.
- Triggers flag cases for clinician review; they do not independently change the model's acuity classification or claim a validated treatment/wait-time threshold.
- Emergency-screening pathway remains separate and takes precedence over routine queue handling.
- Existing queue doctor-override endpoint requires a doctor role and textual rationale; Stage 9 preserves it.

## Safeguard interpretation
- Low confidence / close class probabilities: abstention-style review flag; do not treat probability as an individual patient's risk estimate.
- Multiple missing vitals: review data completeness; do not silently interpret missing measurements as reassuring.
- Acuity 1–2: always explicitly flag clinician confirmation.
- Emergency trigger: emergency path; never use confidence to suppress or downgrade the trigger.
- Override: record through existing authenticated doctor override route with rationale.

## Trigger values are provisional engineering defaults
`0.60`, `0.15`, and `3 missing vital fields` are not validated clinical cutoffs. They are configurable software review triggers for evaluation and usability testing only. Do not use in live clinical operations without clinical governance, validation, and approval.

## Validation status
- Python syntax validation performed on changed inference and schema modules.
- API integration / clinical validation not claimed. Full test execution depends on the project's backend environment and dependencies.
- Dataset labels are ED-derived proxy labels; external and prospective OPD validation is still required.
