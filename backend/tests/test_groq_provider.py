"""Regression tests for Groq provider routing and missing-vital handling."""
import json
from unittest.mock import patch, MagicMock

from app.schemas.triage import TriageInput
from app.services.triage_service import calculate_triage_priority
from app.services.llm_service import GroqClinicalLLMProvider


def test_missing_vitals_are_not_imputed_as_normal():
    result = calculate_triage_priority(TriageInput(age=35, symptoms=["mild cough"]))
    factor_titles = {factor.title for factor in result.factors}
    assert "Heart Rate Unrecorded" in factor_titles
    assert "Blood Pressure Unrecorded" in factor_titles
    assert "Temperature Unrecorded" in factor_titles
    assert "Blood Glucose Unrecorded" in factor_titles
    assert "SpO2 Unrecorded" in factor_titles
    assert "do not interpret missing values as normal" in result.summary


def test_groq_provider_uses_ai_narrative_and_preserves_deterministic_fields():
    provider = GroqClinicalLLMProvider(
        api_key="test-key",
        model="openai/gpt-oss-20b",
        base_url="https://api.groq.com/openai/v1",
        timeout=1,
    )
    payload = {
        "choices": [{
            "message": {
                "content": json.dumps({
                    "clinical_interpretation": "AI interpretation grounded in supplied record.",
                    "key_findings": "Fever is recorded; oxygen saturation is recorded.",
                    "limitations": "No previous records were supplied to this summary.",
                })
            }
        }]
    }
    response = MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
    with patch("urllib.request.urlopen", return_value=response):
        result = provider.generate_clinical_summary(
            encounter={"encounter_id": "ENC-TEST", "chief_complaint": "fever", "vitals": {"temperature": 38.3, "temperature_unit": "C"}},
            patient={"age": 35, "gender": "Female", "full_name": "Should Not Be Sent"},
            verified_history=[],
            previous_consultations=[],
            documents=[],
            triage_assessment={},
        )
    assert result["ai_clinical_interpretation"].startswith("AI interpretation")
    assert result["provider_used"].startswith("groq:")
    assert result["generation_mode"] == "GROQ_AI_WITH_DETERMINISTIC_CLINICAL_SAFEGUARDS"
    assert result["vitals_objective_assessment"]  # deterministic facts remain present


