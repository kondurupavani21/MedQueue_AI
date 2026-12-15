from datetime import datetime, timezone

from app.services.encounter_chronology import (
    encounter_timestamp,
    filter_prior_encounters,
    parse_clinical_timestamp,
)


def test_parse_clinical_timestamp_handles_z_and_date_only():
    assert parse_clinical_timestamp("2026-12-09T10:00:00Z") == datetime(
        2026, 12, 9, 10, 0, tzinfo=timezone.utc
    )
    assert parse_clinical_timestamp("2026-12-08").date().isoformat() == "2026-12-08"


def test_filter_prior_encounters_excludes_active_and_future_visits():
    active = {
        "encounter_id": "VISIT-2",
        "arrival_time": "2026-12-09T10:00:00Z",
    }
    records = [
        {"encounter_id": "VISIT-1", "arrival_time": "2026-12-01T09:00:00Z"},
        {"encounter_id": "VISIT-2", "arrival_time": "2026-12-09T10:00:00Z"},
        {"encounter_id": "VISIT-3", "arrival_time": "2026-12-10T08:00:00Z"},
    ]
    assert [item["encounter_id"] for item in filter_prior_encounters(active, records)] == [
        "VISIT-1"
    ]


def test_filter_prior_encounters_excludes_unknown_dates_conservatively():
    active = {"encounter_id": "CURRENT", "arrival_time": "2026-12-09T10:00:00Z"}
    records = [
        {"encounter_id": "KNOWN-OLD", "arrival_time": "2026-12-08T10:00:00Z"},
        {"encounter_id": "UNKNOWN"},
    ]
    assert [item["encounter_id"] for item in filter_prior_encounters(active, records)] == [
        "KNOWN-OLD"
    ]


def test_filter_prior_encounters_returns_empty_if_active_date_missing():
    active = {"encounter_id": "CURRENT"}
    records = [{"encounter_id": "OLD", "arrival_time": "2026-12-01T10:00:00Z"}]
    assert filter_prior_encounters(active, records) == []
