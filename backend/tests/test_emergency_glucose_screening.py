from app.services.emergency_screening import run_emergency_screening


def test_low_glucose_adds_high_priority_warning_without_auto_emergency():
    result = run_emergency_screening(
        vitals={"blood_sugar": 65},
    )

    assert result.is_emergency is False
    assert result.escalation_level == "HIGH_PRIORITY"
    assert any("GLUCOSE" in reason.upper() for reason in result.escalation_reasons)


def test_very_low_glucose_adds_stronger_warning_without_auto_emergency():
    result = run_emergency_screening(
        vitals={"blood_sugar": 49},
    )

    assert result.is_emergency is False
    assert result.escalation_level == "HIGH_PRIORITY"
    assert any("GLUCOSE" in reason.upper() for reason in result.escalation_reasons)
    assert any("54" in reason for reason in result.escalation_reasons)


def test_missing_glucose_does_not_create_glucose_warning():
    result = run_emergency_screening(
        vitals={"blood_sugar": None},
    )

    assert result.is_emergency is False
    assert result.escalation_level == "STANDARD"
    assert not any("GLUCOSE" in reason.upper() for reason in result.escalation_reasons)
def test_missing_avpu_does_not_create_warning_or_escalation():
    result = run_emergency_screening(avpu=None)

    assert result.is_emergency is False
    assert result.escalation_level == "STANDARD"
    assert result.escalation_reasons == []


def test_alert_avpu_remains_standard():
    result = run_emergency_screening(avpu="ALERT")

    assert result.is_emergency is False
    assert result.escalation_level == "STANDARD"


def test_voice_avpu_adds_high_priority_warning():
    result = run_emergency_screening(avpu="VOICE")

    assert result.is_emergency is False
    assert result.escalation_level == "HIGH_PRIORITY"
    assert any("AVPU" in reason.upper() for reason in result.escalation_reasons)


def test_pain_avpu_adds_high_priority_warning():
    result = run_emergency_screening(avpu="PAIN")

    assert result.is_emergency is False
    assert result.escalation_level == "HIGH_PRIORITY"
    assert any("AVPU" in reason.upper() for reason in result.escalation_reasons)


def test_unresponsive_avpu_triggers_immediate_escalation():
    result = run_emergency_screening(avpu="UNRESPONSIVE")

    assert result.is_emergency is True
    assert result.escalation_level == "IMMEDIATE_ESCALATION"
    assert any("UNRESPONSIVE" in reason.upper() for reason in result.escalation_reasons)