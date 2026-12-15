# Stage 11 — End-to-end integration verification

## Scope
This stage reviews the existing OP-PRIOR flow across registration, encounter/vitals, emergency screening, ML prediction and review flags, queue ranking/aging, clinician override, consultation and waiting-room display. It does not replace the existing architecture.

## Static verification performed
- Python compileall over `backend/app` and `backend/tests`: **passed**.
- Source inspection confirms the queue router exposes a clinician priority override route and the queue engine persists a separate override record with reason/details.
- Project archive integrity check: **passed**.

## Runtime verification blockers
- `pytest -q` could not initialize tests because the environment is missing `pymongo` (`ModuleNotFoundError`). Tests were not run; no passing test suite is claimed.
- Frontend production build could not run because dependencies are not installed (`vite: not found`). No successful frontend build is claimed.

## Recommended local commands
Backend, from `backend` folder:
```bash
python -m pip install -r requirements.txt
python -m pytest -q
```
Frontend, from `frontend` folder:
```bash
npm ci
npm run build
npm run lint
```

## Manual integration checklist (requires running app and safe test data)
- [ ] Register a test patient and issue a token.
- [ ] Record encounter symptoms and vital signs; verify persisted encounter fields.
- [ ] Trigger emergency screening test scenarios; confirm the emergency pathway is independent of ML prediction and queue aging.
- [ ] Run ML assessment and verify prediction, uncertainty/review reasons, and missing-data warnings.
- [ ] Add a patient to queue and verify ranking under the configured policy, including wait aging.
- [ ] Perform a clinician override with a rationale; verify the changed queue priority and audit record.
- [ ] Complete consultation workflow and verify encounter status updates.
- [ ] Verify waiting-room display exposes only intended token/display information, not private clinical data.
- [ ] Verify role access and audit logging for privileged actions.

## Safety and validation status
This is a static integration review, not an end-to-end runtime or clinical validation. A hospital workflow should not be deployed for real patient prioritization until testing, privacy/security assessment, usability testing, local clinical validation, and governance approvals are completed.
