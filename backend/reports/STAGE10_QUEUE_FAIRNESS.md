# Stage 10 — Queue aging and starvation safeguards

## Change
The Dynamic Hybrid live queue score now applies monotonic wait-time aging after the configured starvation threshold. Aging boost is scaled by the configured wait weight, grows at 3 score points per overdue minute before scaling, and is capped at 300. Emergency entries continue to receive a separate top-rank score and are not subject to the aging rule.

## Safeguards and limitations
- Aging is a scheduling heuristic, not a clinical assessment or guarantee of a maximum wait.
- Queue rank is not a substitute for scheduled reassessment; staff should reassess patients whose condition changes or who wait beyond local policy.
- This change does not establish a fairness guarantee across patient subgroups. Demographic/accessibility fairness analysis and workload-aware simulation remain future validation work.
- Simulation comparisons should use realistic arrivals, service-time assumptions, multiple random seeds and local data before operational adoption.

## Tests added
- Dynamic-hybrid score increases with waiting beyond threshold.
- Aging boost is capped.
- Emergency rank remains above non-emergency score in the test scenario.

Integration and operational tests are pending in this environment.
