"""Regression tests for deterministic grounded clinical summary completeness."""

from app.services.llm_service import MockClinicalLLMProvider


def _generate(encounter, patient=None, triage=None):
    return MockClinicalLLMProvider().generate_clinical_summary(
        encounter=encounter,
        patient=patient or {},
        verified_history=[],
        previous_consultations=[],
        documents=[],
        triage_assessment=triage,
    )


def test_fahrenheit_temperature_is_not_misclassified_as_fever():
    result = _generate({
        "encounter_id": "ENC-TEMP-1",
        "chief_complaint": "chest pain",
        "vitals": {"temperature": 98.0},
    })
    assessment = result["vitals_objective_assessment"].lower()
    assert "98.0°f" in assessment
    assert "high pyrexia" not in assessment
    assert "fever" not in assessment


def test_recorded_respiratory_rate_glucose_and_pain_are_in_summary_and_cited():
    result = _generate({
        "encounter_id": "ENC-VITALS-1",
        "chief_complaint": "chest pain",
        "vitals": {
            "respiratory_rate": 30,
            "blood_sugar": 62,
            "pain_score": 5,
        },
    })
    assessment = result["vitals_objective_assessment"].lower()
    assert "30 breaths/min" in assessment
    assert "62 mg/dl" in assessment
    assert "below 70 mg/dl" in assessment
    assert "pain score" in assessment and "5" in assessment
    vital_claims = [c["claim"].lower() for c in result["grounded_citations"] if c["source_type"] == "VITALS"]
    assert any("respiratory rate" in claim for claim in vital_claims)
    assert any("blood glucose" in claim for claim in vital_claims)
    assert any("pain score" in claim for claim in vital_claims)


def test_encounter_emergency_escalation_is_preserved():
    result = _generate({
        "encounter_id": "ENC-EMERGENCY-1",
        "chief_complaint": "chest pain",
        "is_emergency": True,
        "escalation_level": "IMMEDIATE_ESCALATION",
        "escalation_reasons": ["RED-FLAG SYMPTOM: chest pain"],
        "action_required": "Alert emergency physician and transfer to acute care bay.",
        "vitals": {"temperature": 98.0},
    })
    assert any("IMMEDIATE EMERGENCY ESCALATION" in flag for flag in result["escalation_flags"])
    assert any("chest pain" in flag.lower() for flag in result["escalation_flags"])
    assert "transfer to acute care bay" in result["vitals_objective_assessment"].lower()
    emergency = result["section_a_current_presentation"]["emergency_status"]
    assert emergency["is_emergency"] is True
    assert emergency["escalation_level"] == "IMMEDIATE_ESCALATION"


def test_triage_emergency_escalation_is_preserved_when_encounter_flag_absent():
    result = _generate(
        {
            "encounter_id": "ENC-TRIAGE-1",
            "chief_complaint": "symptom review",
            "vitals": {},
        },
        triage={
            "is_emergency": True,
            "escalation_level": "IMMEDIATE_ESCALATION",
            "escalation_reasons": ["Red flag"],
            "action_required": "Immediate clinician assessment.",
        },
    )
    assert result["section_a_current_presentation"]["emergency_status"]["is_emergency"] is True
    assert any("IMMEDIATE EMERGENCY ESCALATION" in flag for flag in result["escalation_flags"])


def test_missing_age_and_duration_are_not_invented():
    result = _generate({"encounter_id": "ENC-MISSING-1", "chief_complaint": "fatigue", "vitals": {}})
    synopsis = result["chief_complaint_synopsis"].lower()
    assert "40-year-old" not in synopsis
    assert "1 day" not in synopsis
    assert "age not recorded" in synopsis
    assert "duration: not recorded" in synopsis


def test_all_recorded_vitals_are_rendered_and_cited():
    result = _generate({
        "encounter_id": "ENC-ALL-VITALS-1",
        "chief_complaint": "routine review",
        "vitals": {
            "systolic_bp": 130,
            "diastolic_bp": 85,
            "heart_rate": 78,
            "spo2": 95,
            "temperature": 98.0,
            "respiratory_rate": 30,
            "blood_sugar": 62,
            "pain_score": 5,
            "avpu": "ALERT",
        },
    })
    assessment = result["vitals_objective_assessment"].lower()
    for expected in (
        "130/85 mmhg", "78 bpm", "95%", "98.0°f",
        "30 breaths/min", "62 mg/dl", "pain score: 5", "avpu): alert",
    ):
        assert expected in assessment
    claims = [c["claim"].lower() for c in result["grounded_citations"] if c["source_type"] == "VITALS"]
    for expected in ("blood pressure", "heart rate", "pulse oximetry", "temperature",
                     "respiratory rate", "blood glucose", "pain score", "consciousness assessment"):
        assert any(expected in claim for claim in claims), expected


def test_immediate_escalation_level_alone_sets_emergency_status():
    result = _generate({
        "encounter_id": "ENC-LEVEL-ONLY-1",
        "chief_complaint": "symptom review",
        "escalation_level": "IMMEDIATE_ESCALATION",
        "vitals": {},
    })
    emergency = result["section_a_current_presentation"]["emergency_status"]
    assert emergency["is_emergency"] is True
    assert any("IMMEDIATE EMERGENCY ESCALATION" in flag for flag in result["escalation_flags"])


def test_previous_in_hospital_encounter_is_in_section_b_e_and_g():
    prior = {
        "encounter_id": "ENC-PRIOR-001",
        "patient_code": "P1001",
        "department": "General Medicine",
        "arrival_time": "2026-11-01T09:30:00+00:00",
        "status": "COMPLETED",
        "chief_complaint": "Persistent cough",
        "consultation": {
            "diagnosis": "Acute bronchitis",
            "prescription": [
                {"medicine_name": "ExampleMed", "dosage": "10 mg", "frequency": "twice daily", "duration": "5 days"}
            ],
            "doctor_name": "Dr Example",
            "recorded_at": "2026-11-01T10:15:00+00:00",
        },
    }
    result = MockClinicalLLMProvider().generate_clinical_summary(
        encounter={
            "encounter_id": "ENC-CURRENT-002",
            "chief_complaint": "Cough follow-up",
            "vitals": {},
        },
        patient={"age": 40, "gender": "Female"},
        verified_history=[],
        previous_consultations=[],
        documents=[],
        triage_assessment=None,
        previous_encounters=[prior],
    )

    section_b = result["section_b_previous_consultations"]
    assert len(section_b) == 1
    assert section_b[0]["source_type"] == "IN_HOSPITAL_ENCOUNTER"
    assert section_b[0]["encounter_id"] == "ENC-PRIOR-001"
    assert section_b[0]["documented_diagnosis"] == "Acute bronchitis"
    assert "Historical prescription" in section_b[0]["treatment_recorded"]
    assert section_b[0]["reported_response"] == "NOT_RECORDED"

    timeline = result["section_e_clinical_timeline"]
    prior_events = [event for event in timeline if event["event_type"] == "PRIOR_ENCOUNTER"]
    assert len(prior_events) == 1
    assert prior_events[0]["source_encounter_id"] == "ENC-PRIOR-001"
    assert prior_events[0]["event_date"] == "2026-11-01"

    references = result["section_g_source_references"]
    assert any(
        citation["source_type"] == "IN_HOSPITAL_ENCOUNTER"
        and citation["source_reference"] == "Encounter ENC-PRIOR-001"
        for citation in references
    )


def test_prior_encounter_without_consultation_is_timeline_only_and_flagged():
    prior = {
        "encounter_id": "ENC-PRIOR-UNFINISHED",
        "department": "General Medicine",
        "arrival_time": "2026-11-02T09:00:00+00:00",
        "status": "WAITING",
        "chief_complaint": "Headache",
    }
    result = MockClinicalLLMProvider().generate_clinical_summary(
        encounter={"encounter_id": "ENC-CURRENT-003", "chief_complaint": "Review", "vitals": {}},
        patient={},
        verified_history=[],
        previous_consultations=[],
        documents=[],
        previous_encounters=[prior],
    )
    assert result["section_b_previous_consultations"] == []
    assert any(
        event["source_encounter_id"] == "ENC-PRIOR-UNFINISHED"
        for event in result["section_e_clinical_timeline"]
    )
    assert any("no completed consultation documentation" in item.lower()
               for item in result["section_f_important_uncertainties"])
