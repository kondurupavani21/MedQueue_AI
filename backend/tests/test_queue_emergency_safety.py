import pytest

from app.services import queue_engine


def test_emergency_metadata_recognizes_immediate_escalation():
    result = queue_engine._emergency_metadata({
        "escalation_level": "IMMEDIATE_ESCALATION",
        "escalation_reasons": ["RED-FLAG SYMPTOM: chest pain"],
        "action_required": "Transfer to acute care bay.",
    })
    assert result["is_emergency"] is True
    assert result["escalation_level"] == "IMMEDIATE_ESCALATION"
    assert result["escalation_reasons"] == ["RED-FLAG SYMPTOM: chest pain"]


def test_emergency_metadata_reads_nested_screening_result():
    result = queue_engine._emergency_metadata({
        "emergency_screening": {
            "is_emergency": True,
            "escalation_level": "IMMEDIATE_ESCALATION",
            "escalation_reasons": ["Hypotensive shock risk"],
            "action_required": "Immediate emergency handover.",
        }
    })
    assert result["is_emergency"] is True
    assert result["action_required"] == "Immediate emergency handover."


def test_legacy_queue_row_resolves_emergency_from_exact_encounter(monkeypatch):
    class FakeEncounters:
        def find_one(self, query):
            assert query == {"encounter_id": "ENC-TEST-1"}
            return {
                "encounter_id": "ENC-TEST-1",
                "is_emergency": True,
                "escalation_level": "IMMEDIATE_ESCALATION",
                "escalation_reasons": ["SBP below configured emergency threshold"],
                "action_required": "Emergency handover.",
            }

    monkeypatch.setattr(queue_engine, "get_encounters_col", lambda: FakeEncounters())
    result = queue_engine._resolved_emergency_metadata({
        "entry_id": "Q-TEST-001",
        "encounter_id": "ENC-TEST-1",
        "is_emergency": False,
    })
    assert result["is_emergency"] is True
    assert result["escalation_level"] == "IMMEDIATE_ESCALATION"


def test_emergency_entry_is_rejected_by_routine_call_guard():
    with pytest.raises(ValueError, match="Routine OPD call blocked"):
        queue_engine._raise_if_emergency_routine_call({
            "entry_id": "Q-TEST-001",
            "is_emergency": True,
            "escalation_level": "IMMEDIATE_ESCALATION",
        })


def test_non_emergency_entry_passes_routine_call_guard():
    queue_engine._raise_if_emergency_routine_call({
        "entry_id": "Q-TEST-002",
        "is_emergency": False,
        "escalation_level": "STANDARD",
    })

def test_captured_routine_queue_entry_detects_later_encounter_escalation(
    monkeypatch,
):
    class FakeEncounters:
        def find_one(self, query):
            assert query == {"encounter_id": "ENC-TEST-2"}
            return {
                "encounter_id": "ENC-TEST-2",
                "is_emergency": True,
                "escalation_level": "IMMEDIATE_ESCALATION",
                "escalation_reasons": [
                    "Newly documented emergency escalation"
                ],
                "action_required": "Immediate emergency handover.",
            }

    monkeypatch.setattr(
        queue_engine,
        "get_encounters_col",
        lambda: FakeEncounters(),
    )

    result = queue_engine._resolved_emergency_metadata({
        "entry_id": "Q-TEST-002",
        "encounter_id": "ENC-TEST-2",
        "is_emergency": False,
        "emergency_metadata_captured": True,
        "escalation_level": "STANDARD",
        "escalation_reasons": [],
    })

    assert result["is_emergency"] is True
    assert result["escalation_level"] == "IMMEDIATE_ESCALATION"
    assert "Newly documented emergency escalation" in result["escalation_reasons"]
    assert result["action_required"] == "Immediate emergency handover."
