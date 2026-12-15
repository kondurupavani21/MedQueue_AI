"""Clinically Reviewed Emergency Warning-Sign Screening Engine.

Provides deterministic, rule-based screening for life-threatening physiological
instabilities and red-flag symptoms. Executes synchronously upon registration
to prevent clinical triage delays.

IMPORTANT CLINICAL NOTICE:
This screening pathway acts as an operational decision-support safety net.
It is NOT an autonomous diagnostic tool. Clinician assessment is mandatory.
"""
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


class EmergencyScreeningResult(BaseModel):
    """Structured outcome of the emergency warning-sign pathway."""
    is_emergency: bool = Field(..., description="True if immediate emergency escalation criteria are met")
    escalation_level: str = Field(..., description="IMMEDIATE_ESCALATION, HIGH_PRIORITY, or STANDARD")
    escalation_reasons: List[str] = Field(default_factory=list, description="Clinical triggers identified")
    action_required: str = Field(..., description="Explicit clinical guidance for triage/reception staff")
    evaluated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


HIGH_RISK_SYMPTOM_INDICATORS = {
    "chest pain": "Potential Acute Coronary Syndrome / Myocardial Infarction",
    "difficulty breathing": "Severe Respiratory Distress",
    "shortness of breath": "Severe Respiratory Compromise",
    "unconscious": "Loss of Consciousness / Coma",
    "unresponsive": "Unresponsive State / GCS Depression",
    "stroke": "Suspected Cerebrovascular Accident / Acute Stroke Signs",
    "facial drooping": "Focal Neurological Deficit",
    "slurred speech": "Acute Neurological / Stroke Indicator",
    "anaphylaxis": "Acute Severe Allergic Reaction / Airway Threat",
    "severe bleeding": "Active Hemorrhage / Hypovolemia Risk",
    "seizure": "Active or Recent Generalized Seizure",
    "severe head injury": "Traumatic Brain Injury / Intracranial Pressure",
}


def _has_active_symptom(text: str, trigger: str) -> bool:
    """Match a red-flag symptom while avoiding common explicit negations."""
    normalized = " ".join(str(text or "").lower().split())
    trigger = trigger.lower()

    start = normalized.find(trigger)
    while start != -1:
        preceding = normalized[:start].split()

        # Check the words immediately before the trigger.
        context = preceding[-4:]

        negations = {
            "no",
            "not",
            "denies",
            "deny",
            "without",
            "negative",
            "absent",
        }

        if not any(word in negations for word in context):
            return True

        start = normalized.find(trigger, start + 1)

    return False

AVPU_CANONICAL_VALUES = {
    "A": "ALERT",
    "ALERT": "ALERT",
    "V": "VOICE",
    "VOICE": "VOICE",
    "P": "PAIN",
    "PAIN": "PAIN",
    "U": "UNRESPONSIVE",
    "UNRESPONSIVE": "UNRESPONSIVE",
}


def normalize_avpu(value: Optional[str]) -> Optional[str]:
    """Normalize AVPU letter/full-word inputs; never infer a missing assessment."""
    if value is None:
        return None
    normalized = str(value).strip().upper()
    if not normalized:
        return None
    return AVPU_CANONICAL_VALUES.get(normalized)


def run_emergency_screening(
    vitals: Optional[Dict[str, Any]] = None,
    symptoms: Optional[List[str]] = None,
    chief_complaint: Optional[str] = None,
    mental_status: Optional[str] = None,
    avpu: Optional[str] = None,
) -> EmergencyScreeningResult:  
    """Evaluate patient intake measurements against emergency clinical pathways."""
    vitals = vitals or {}
    symptoms = symptoms or []
    chief_complaint = (chief_complaint or "").lower()
    reasons: List[str] = []
    immediate_escalation = False

    # Extract vitals safely (avoiding silent normal defaults)
    spo2 = vitals.get("spo2")
    systolic_bp = vitals.get("systolic_bp")
    diastolic_bp = vitals.get("diastolic_bp")
    heart_rate = vitals.get("heart_rate")
    respiratory_rate = vitals.get("respiratory_rate")
    temperature_f = vitals.get("temperature")  # in Fahrenheit

    # 1. Oxygen Saturation (SpO2)
    if spo2 is not None:
        try:
            val_spo2 = float(spo2)
            if val_spo2 > 0 and val_spo2 < 90.0:
                if val_spo2 <= 70.0:
                    reasons.append(
                        f"CRITICAL HYPOXIA / SENSOR VERIFICATION: SpO2 {val_spo2}% (<90%) indicates life-threatening hypoxemia. "
                        "Immediate emergency assessment and acute oxygenation required. Staff must verify probe placement and "
                        "waveform to rule out measurement artifact without delaying supportive care."
                    )
                else:
                    reasons.append(f"CRITICAL HYPOXIA: SpO2 {val_spo2}% (<90%) indicates severe arterial desaturation.")
                immediate_escalation = True
            elif val_spo2 >= 90.0 and val_spo2 < 94.0:
                reasons.append(f"BORDERLINE OXYGENATION: SpO2 {val_spo2}% (<94%) requires close monitoring.")
        except (ValueError, TypeError):
            pass

    # 2. Blood Pressure (Hypertensive Crisis or Shock)
    try:
        if systolic_bp is not None:
            sbp = float(systolic_bp)
            if sbp >= 180.0:
                reasons.append(f"HYPERTENSIVE CRISIS: Systolic BP {sbp} mmHg (>=180 mmHg) risks acute end-organ damage.")
                immediate_escalation = True
            elif sbp < 90.0 and sbp > 0.0:
                reasons.append(f"HYPOTENSIVE SHOCK RISK: Systolic BP {sbp} mmHg (<90 mmHg) indicates hemodynamic collapse.")
                immediate_escalation = True

        if diastolic_bp is not None:
            dbp = float(diastolic_bp)
            if dbp >= 110.0:
                reasons.append(f"HYPERTENSIVE EMERGENCY: Diastolic BP {dbp} mmHg (>=110 mmHg).")
                immediate_escalation = True
    except (ValueError, TypeError):
        pass

    # 3. Heart Rate (Pulse bpm)
    if heart_rate is not None:
        try:
            hr = float(heart_rate)
            if hr > 130.0:
                reasons.append(f"SEVERE TACHYCARDIA: Heart rate {hr} bpm (>130 bpm).")
                immediate_escalation = True
            elif hr < 45.0 and hr > 0.0:
                reasons.append(f"CRITICAL BRADYCARDIA: Heart rate {hr} bpm (<45 bpm).")
                immediate_escalation = True
        except (ValueError, TypeError):
            pass

    # 4. Respiratory Rate
    if respiratory_rate is not None:
        try:
            rr = float(respiratory_rate)
            if rr > 32.0:
                reasons.append(f"SEVERE TACHYPNEA: Respiratory rate {rr}/min (>32/min) indicates respiratory failure.")
                immediate_escalation = True
            elif rr < 10.0 and rr > 0.0:
                reasons.append(f"RESPIRATORY DEPRESSION: Respiratory rate {rr}/min (<10/min) indicates hypoventilation.")
                immediate_escalation = True
        except (ValueError, TypeError):
            pass

    # 5. Core Temperature (Hyperpyrexia)
    if temperature_f is not None:
        try:
            temp = float(temperature_f)
            if temp >= 104.0:
                reasons.append(f"HYPERPYREXIA: Body temperature {temp}°F (>=104°F) carries neurological risk.")
        except (ValueError, TypeError):
            pass
        # 6. Blood Glucose Safety Warning (mg/dL)
    blood_sugar = vitals.get("blood_sugar")

    if blood_sugar is not None:
        try:
            glucose = float(blood_sugar)

            if glucose > 0 and glucose < 54:
                reasons.append(
                    f"VERY LOW BLOOD GLUCOSE: {glucose} mg/dL (<54 mg/dL). "
                    "Prompt clinician assessment is required. Verify the measurement "
                    "and follow the hospital's approved hypoglycemia protocol."
                )
            elif glucose >= 54 and glucose < 70:
                reasons.append(
                    f"LOW BLOOD GLUCOSE: {glucose} mg/dL (<70 mg/dL). "
                    "Clinician assessment is required. Verify the measurement "
                    "and follow the hospital's approved hypoglycemia protocol."
                )

        except (ValueError, TypeError):
            pass
    # 7. AVPU Consciousness Assessment
    avpu_value = normalize_avpu(avpu)
    if avpu is not None and str(avpu).strip() and avpu_value is None:
        reasons.append(
            f"AVPU VALUE REQUIRES REVIEW: supplied value '{avpu}' is not a recognized "
            "AVPU response (A/ALERT, V/VOICE, P/PAIN, U/UNRESPONSIVE). "
            "Repeat and verify the consciousness assessment."
        )
    elif avpu_value == "UNRESPONSIVE":
        reasons.append(
            "AVPU ALERT: Patient assessed as UNRESPONSIVE. "
            "Immediate emergency clinical assessment is required."
        )
        immediate_escalation = True

    elif avpu_value in ("VOICE", "PAIN"):
        reasons.append(
            f"ALTERED CONSCIOUSNESS (AVPU): Patient responds to "
            f"{avpu_value.lower()} only. Prompt clinician assessment is required."
        )
    # 8. Mental Status
    
    normalized_mental_status = str(mental_status or "").strip().lower()
    if normalized_mental_status in ["unresponsive", "confused", "lethargic", "stupor"]:
        reasons.append(f"ALTERED MENTAL STATUS: Patient reported as '{mental_status}'.")
        immediate_escalation = True
        

   
    # 9. Red-Flag Symptoms & Chief Complaint Screening
    combined_text = (
        chief_complaint + " " +
        " ".join(str(s).lower() for s in symptoms)
    ).strip()

    for trigger, clinical_desc in HIGH_RISK_SYMPTOM_INDICATORS.items():
        if _has_active_symptom(combined_text, trigger):
            reasons.append(
                f"RED-FLAG SYMPTOM: '{trigger.title()}' ({clinical_desc})."
            )
            immediate_escalation = True
    # 10. Return the final screening decision
    if immediate_escalation:
        return EmergencyScreeningResult(
            is_emergency=True,
            escalation_level="IMMEDIATE_ESCALATION",
            escalation_reasons=reasons,
            action_required=(
                "IMMEDIATE CLINICAL ESCALATION REQUIRED: Patient meets clinical red-flag criteria. "
                "Alert the on-duty emergency physician immediately and transfer to acute care bay. "
                "Do NOT retain in general outpatient queue. Clinical staff must recheck potentially "
                "discordant vitals without delaying appropriate emergency care. "
                "Emergency safety warnings cannot be overridden by ML scoring or missing medical history; "
                "the clinician remains responsible for final clinical decisions."
            ),
        )

    elif reasons:
        return EmergencyScreeningResult(
            is_emergency=False,
            escalation_level="HIGH_PRIORITY",
            escalation_reasons=reasons,
            action_required=(
                "EXPEDITED CLINICAL REVIEW: Monitor patient closely; "
                "prioritize for physician assessment."
            ),
        )

    return EmergencyScreeningResult(
        is_emergency=False,
        escalation_level="STANDARD",
        escalation_reasons=[],
        action_required="Standard outpatient queue triage pathway.",
    )
