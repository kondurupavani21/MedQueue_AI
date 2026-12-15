"""Chronological filtering helpers for encounter-scoped clinical context.

Only records with a known timestamp strictly earlier than the active encounter
are eligible to be presented as prior in-hospital visits.
"""
from datetime import date, datetime, time, timezone
from typing import Any, Iterable


def parse_clinical_timestamp(value: Any):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, time.min)
    elif isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = datetime.combine(date.fromisoformat(raw[:10]), time.min)
            except ValueError:
                return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def encounter_timestamp(encounter: dict):
    consultation = encounter.get("consultation") or {}
    completion = encounter.get("consultation_completion") or {}
    for value in (
        encounter.get("arrival_time"),
        encounter.get("created_at"),
        completion.get("completed_at"),
        encounter.get("completed_at"),
        consultation.get("recorded_at"),
    ):
        parsed = parse_clinical_timestamp(value)
        if parsed is not None:
            return parsed
    return None


def filter_prior_encounters(active_encounter: dict, records: Iterable[dict]) -> list[dict]:
    """Return only distinct, dated encounters strictly before the active visit.

    Unknown dates are excluded rather than risk leaking a later encounter into
    an earlier visit's history.
    """
    active_id = active_encounter.get("encounter_id")
    active_time = encounter_timestamp(active_encounter)
    if active_time is None:
        return []
    result = []
    for record in records:
        if not isinstance(record, dict):
            continue
        record_id = record.get("encounter_id")
        if not record_id or record_id == active_id:
            continue
        record_time = encounter_timestamp(record)
        if record_time is not None and record_time < active_time:
            result.append(record)
    return sorted(result, key=encounter_timestamp, reverse=True)
