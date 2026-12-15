import pytest

from app.services.emergency_screening import run_emergency_screening


@pytest.mark.parametrize("value", ["A", "ALERT"])
def test_avpu_alert_is_standard(value):
    result = run_emergency_screening(avpu=value)
    assert result.is_emergency is False
    assert result.escalation_level == "STANDARD"


@pytest.mark.parametrize("value, expected_reason", [
    ("V", "responds to voice only"),
    ("VOICE", "responds to voice only"),
    ("P", "responds to pain only"),
    ("PAIN", "responds to pain only"),
])
def test_avpu_voice_or_pain_is_high_priority_not_emergency(value, expected_reason):
    result = run_emergency_screening(avpu=value)
    assert result.is_emergency is False
    assert result.escalation_level == "HIGH_PRIORITY"
    assert expected_reason in " ".join(result.escalation_reasons).lower()


@pytest.mark.parametrize("value", ["U", "UNRESPONSIVE"])
def test_avpu_unresponsive_immediately_escalates(value):
    result = run_emergency_screening(avpu=value)
    assert result.is_emergency is True
    assert result.escalation_level == "IMMEDIATE_ESCALATION"


def test_invalid_avpu_is_not_silently_ignored():
    result = run_emergency_screening(avpu="UNKNOWN")
    assert result.is_emergency is False
    assert result.escalation_level == "HIGH_PRIORITY"
    assert any("AVPU VALUE REQUIRES REVIEW" in reason for reason in result.escalation_reasons)


def test_missing_avpu_is_not_inferred():
    result = run_emergency_screening(avpu=None)
    assert result.is_emergency is False
    assert result.escalation_level == "STANDARD"
