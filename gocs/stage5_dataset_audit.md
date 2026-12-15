# Stage 5 — Dataset and split audit

## Verified facts from the supplied files
- Encounter dataset: 80,000 rows, 80,000 unique patient IDs (no repeat IDs).
- History dataset: 100,000 rows, 100,000 unique patient IDs (no duplicate keys).
- All encounter patient IDs have a matching history ID; 20,000 history IDs are not present in the encounter file.
- The encounter file has 5 acuity classes: 1=3,222; 2=13,439; 3=28,921; 4=23,020; 5=11,398.
- `disposition` and `ed_los_hours` are post-arrival outcome fields and remain excluded from model features.
- With unique patient IDs in the encounter rows, the stratified split of the sampled encounter rows is patient-disjoint. The loader now fails closed if duplicate encounter patient IDs are found and checks partition overlap explicitly.

## Stage 4 experiment scope
The recorded Stage 4 run sampled 35,000 rows (24,500 train / 5,250 validation / 5,250 test), rather than using all 80,000 encounter rows.

## Limitations and remaining review
- The target labels are ED triage acuity, not validated outpatient urgency labels.
- The supplied history CSV does not document the temporal provenance of its history flags. Confirm that these represent information available before the encounter before interpreting Model B.
- No clinical validity or deployment safety claim is made from these experiments.
- Stage 5 audit does not rerun or retune the models; it validates dataset/split safeguards and documents limitations.
