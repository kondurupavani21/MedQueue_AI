# Stage 14 — Runtime and startup verification

Date: 2026-11-29

## Scope
Static compilation, backend test-suite startup, frontend dependency/build verification, and archive integrity checks on the Stage 13 project snapshot.

## Results
- Backend Python compilation (`python -m compileall -q app`): PASS.
- Backend pytest startup: BLOCKED. Test collection fails before tests execute because `pymongo` is not installed in the verification environment (`ModuleNotFoundError`).
- Frontend dependency install (`npm ci`): did not complete within the verification timeout.
- Frontend production build (`npm run build`): BLOCKED because Vite executable is not available (`vite: not found`), consistent with incomplete dependency installation.
- Full MongoDB/live backend/frontend workflow: NOT TESTED.

## Interpretation
Compilation validates syntax only. It does not demonstrate runtime integration, database connectivity, API behavior, authorization correctness, or clinical safety. No passing pytest results or live workflow results are claimed.

## Required follow-up on the developer machine
1. In backend, install requirements from `requirements.txt` in the project's virtual environment.
2. Start MongoDB and configure the environment using `.env.example`.
3. Run `pytest -q` from the backend directory.
4. In frontend, run `npm ci`, then `npm run build`.
5. Start both services and execute the manual end-to-end checklist from registration through doctor override, consultation, and token display.
