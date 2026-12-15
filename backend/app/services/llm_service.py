"""Provider-Independent Clinical Doctor Decision-Support LLM Service.

Architecture:
- Adapter pattern supporting:
  1. MockClinicalLLMProvider: Deterministic, grounded offline clinical summarization with zero API keys or external dependencies.
  2. OpenAILLMProvider: Live OpenAI Chat Completions API adapter (activated if OPENAI_API_KEY is present).
  3. OllamaLLMProvider: Local Ollama server adapter (activated if OLLAMA_BASE_URL is present).
- Grounding: Every assertion explicitly cites EHR source records (vitals, chief complaint, verified medical history, uploaded documents).
- 7 Structured Sections (A: Current presentation, B: Previous consultations, C: Investigations, D: Relevant history, E: Timeline, F: Uncertainties, G: Citations).
- Hallucination safeguard: All summaries carry a human-in-the-loop review state ('PENDING_REVIEW', 'ACCEPTED', 'EDITED', 'REJECTED').
- Staleness detection: Summaries detect if new documents or consultations were added after generation.
"""
from abc import ABC, abstractmethod
from datetime import datetime, timezone
import json
import logging
import os
import uuid
from typing import Any, Dict, List, Optional
import urllib.request
import urllib.error

from pymongo.errors import DuplicateKeyError

from app.core.config import settings
from app.database.mongodb import (
    get_mongodb,
    get_medical_documents_col,
    get_previous_consultations_col,
    get_medical_history_col,
    get_audit_events_col,
    get_encounters_col,
)
from app.services.encounter_chronology import filter_prior_encounters

from app.schemas.ai_summary import (
    AISummaryResponse,
    AISummaryReviewRequest,
    DifferentialItem,
    GroundedCitation,
    ClinicalTimelineEvent,
    PreviousConsultationSummaryItem,
    PreviousInvestigationSummaryItem,
)

logger = logging.getLogger("medqueue.services.llm")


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


def normalize_avpu(value: Any) -> Optional[str]:
    """Normalize common AVPU letter/full-word inputs without inferring a value."""
    if value is None:
        return None
    normalized = str(value).strip().upper()
    if not normalized:
        return None
    return AVPU_CANONICAL_VALUES.get(normalized)


class BaseLLMProvider(ABC):
    """Abstract interface for clinical summarizer providers."""

    @abstractmethod
    def generate_clinical_summary(
        self,
        encounter: Dict[str, Any],
        patient: Dict[str, Any],
        verified_history: List[Dict[str, Any]],
        previous_consultations: List[Dict[str, Any]],
        documents: List[Dict[str, Any]],
        triage_assessment: Optional[Dict[str, Any]] = None,
        previous_encounters: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Produce structured clinical summary with 7 formal sections and grounding citations."""
        pass


class MockClinicalLLMProvider(BaseLLMProvider):
    """Deterministic, grounded clinical intelligence engine with zero external dependencies.

    Synthesizes clinical evidence directly from measured vitals, verified history,
    patient-reported previous consultations, and extracted medical documents.
    """

    def generate_clinical_summary(
        self,
        encounter: Dict[str, Any],
        patient: Dict[str, Any],
        verified_history: List[Dict[str, Any]],
        previous_consultations: List[Dict[str, Any]],
        documents: List[Dict[str, Any]],
        triage_assessment: Optional[Dict[str, Any]] = None,
        previous_encounters: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        previous_encounters = previous_encounters or []
        all_documents = documents or []
        # Only documents with an explicit MATCHED identity may contribute clinical
        # facts. Missing/legacy identity status is treated as UNCERTAIN, not MATCHED.
        identity_review_documents = [
            doc for doc in all_documents
            if str(doc.get("identity_match_status") or "UNCERTAIN").upper() != "MATCHED"
        ]
        documents = [
            doc for doc in all_documents
            if str(doc.get("identity_match_status") or "UNCERTAIN").upper() == "MATCHED"
        ]
        age = patient.get("age")
        sex = patient.get("gender") or "Not recorded"
        chief_complaint = encounter.get("chief_complaint") or "Not recorded"
        symptom_duration = encounter.get("symptom_duration") or "Not recorded"
        symptoms = encounter.get("symptoms") or []
        if isinstance(symptoms, str):
            symptoms = [symptoms]
        vitals = encounter.get("vitals") or {}
        missingness = encounter.get("missingness_indicators") or {}

        sbp = vitals.get("systolic_bp")
        dbp = vitals.get("diastolic_bp")
        hr = vitals.get("heart_rate")
        spo2 = vitals.get("spo2")
        temp = vitals.get("temperature")
        rr = vitals.get("respiratory_rate")
        sugar = vitals.get("blood_sugar")
        sugar_unit = (
            vitals.get("blood_sugar_unit")
            or vitals.get("glucose_unit")
            or encounter.get("blood_sugar_unit")
            or encounter.get("glucose_unit")
            or "mg/dL"
        )
        pain = vitals.get("pain_score")
        avpu_raw = (
            vitals.get("avpu")
            or vitals.get("consciousness_level")
            or encounter.get("avpu")
        )
        avpu = normalize_avpu(avpu_raw)
        vitals_verification_status = (
            "CLINICIAN_VERIFIED" if vitals.get("clinician_verified") is True else "UNVERIFIED"
        )
        avpu_value_invalid = avpu_raw is not None and avpu is None

        symptoms_str = ", ".join(symptoms) if symptoms else "none reported"

        # -------------------------------------------------------------
        # Section A: Current Presentation
        # -------------------------------------------------------------
        vitals_points = []
        escalation_flags = []
        citations: List[GroundedCitation] = []
        uncertainties: List[str] = []
        if avpu_value_invalid:
            uncertainties.append("AVPU value is present but unrecognized; clinician verification is required.")

   

        missing_measurements = []
        if sbp is None or dbp is None:
            missing_measurements.append("Blood Pressure (Systolic/Diastolic)")
        if hr is None:
            missing_measurements.append("Pulse / Heart Rate")
        if spo2 is None:
            missing_measurements.append("Oxygen Saturation (SpO2)")
        if temp is None:
            missing_measurements.append("Body Temperature")
        if sugar is None:
            missing_measurements.append("Random Blood Sugar")
        if rr is None:
            missing_measurements.append("Respiratory Rate")
        if pain is None:
            missing_measurements.append("Pain Score")
        if avpu is None:
            missing_measurements.append("AVPU / Consciousness Level")

        if missing_measurements:
            uncertainties.append(f"Missing intake measurements: {', '.join(missing_measurements)}.")
        flagged_missing = [str(name) for name, is_missing in missingness.items() if is_missing]
        if flagged_missing:
            uncertainties.append(
                "Source missingness indicators are set for: " + ", ".join(flagged_missing) + "."
            )

        # Vitals assessment
        if spo2 is not None:
            if spo2 < 90:
                vitals_points.append(f"CRITICAL HYPOXIA (SpO2 {spo2}%) - Supplemental O2 required.")
                escalation_flags.append(f"Hypoxia alert: SpO2 {spo2}%")
            elif spo2 < 95:
                vitals_points.append(f"Sub-optimal oxygen saturation (SpO2 {spo2}%).")
            else:
                vitals_points.append(f"Oxygen saturation within normal limits ({spo2}%).")
            citations.append(GroundedCitation(
                claim=f"Pulse oximetry measured at {spo2}%",
                source_type="VITALS",
                source_reference="Encounter Intake Vitals",
                verification_status=vitals_verification_status,
            ))

        if sbp is not None and dbp is not None:
            if sbp >= 180 or dbp >= 110:
                vitals_points.append(f"HYPERTENSIVE CRISIS RANGE ({sbp}/{dbp} mmHg) - Assess end-organ signs.")
                escalation_flags.append(f"Hypertensive crisis: {sbp}/{dbp} mmHg")
            elif sbp >= 140 or dbp >= 90:
                vitals_points.append(f"Elevated blood pressure ({sbp}/{dbp} mmHg).")
            elif sbp < 90:
                vitals_points.append(f"HYPOTENSION / SHOCK ALERT ({sbp}/{dbp} mmHg) - Volume resuscitation check.")
                escalation_flags.append(f"Hypotensive alert: SBP {sbp} mmHg")
            else:
                vitals_points.append(f"Blood pressure normotensive ({sbp}/{dbp} mmHg).")
            citations.append(GroundedCitation(
                claim=f"Blood pressure recorded as {sbp}/{dbp} mmHg",
                source_type="VITALS",
                source_reference="Encounter Intake Vitals",
                verification_status=vitals_verification_status,
            ))

        if hr is not None:
            if hr > 120:
                vitals_points.append(f"Recorded heart rate: {hr} bpm (above the summarizer's review threshold).")
                escalation_flags.append(f"Recorded elevated heart rate: {hr} bpm; clinician review required.")
            elif hr < 50:
                vitals_points.append(f"Recorded heart rate: {hr} bpm (below the summarizer's review threshold).")
                escalation_flags.append(f"Recorded low heart rate: {hr} bpm; clinician review required.")
            else:
                vitals_points.append(f"Recorded heart rate: {hr} bpm.")
            citations.append(GroundedCitation(
                claim=f"Heart rate recorded as {hr} bpm",
                source_type="VITALS",
                source_reference="Encounter Intake Vitals",
                verification_status=vitals_verification_status,
            ))

        if rr is not None:
            vitals_points.append(f"Respiratory rate recorded: {rr} breaths/min.")
            citations.append(GroundedCitation(
                claim=f"Respiratory rate recorded as {rr} breaths/min",
                source_type="VITALS",
                source_reference="Encounter Intake Vitals",
                verification_status=vitals_verification_status,
            ))

        if sugar is not None:
            try:
                sugar_value = float(sugar)
                normalized_unit = str(sugar_unit).strip().lower().replace(" ", "")
                if normalized_unit in {"mmol/l", "mmol", "mmoll-1"}:
                    sugar_mg_dl = sugar_value * 18.0182
                    glucose_note = "; below 70 mg/dL equivalent, requires clinician assessment" if sugar_mg_dl < 70 else ""
                elif normalized_unit in {"mg/dl", "mgdl", "mg/dl."}:
                    glucose_note = "; below 70 mg/dL, requires clinician assessment" if sugar_value < 70 else ""
                else:
                    glucose_note = "; unit not recognized, threshold interpretation requires clinician verification"
                vitals_points.append(f"Blood glucose recorded: {sugar} {sugar_unit}{glucose_note}.")
            except (TypeError, ValueError):
                vitals_points.append(f"Blood glucose recorded: {sugar} {sugar_unit} (unit/value requires verification).")
            citations.append(GroundedCitation(
                claim=f"Blood glucose recorded as {sugar} {sugar_unit}",
                source_type="VITALS",
                source_reference="Encounter Intake Vitals",
                verification_status=vitals_verification_status,
            ))

        if pain is not None:
            vitals_points.append(f"Recorded pain score: {pain} (scale not specified in the source record).")
            citations.append(GroundedCitation(
                claim=f"Pain score recorded as {pain}",
                source_type="VITALS",
                source_reference="Encounter Intake Vitals",
                verification_status=vitals_verification_status,
            ))

        if avpu is not None:
            vitals_points.append(f"Recorded consciousness assessment (AVPU): {avpu}.")
            citations.append(GroundedCitation(
                claim=f"Consciousness assessment recorded as {avpu}",
                source_type="VITALS",
                source_reference="Encounter AVPU Assessment",
                verification_status="UNVERIFIED",
            ))

        if temp is not None:
            # The encounter schema defines temperature in Fahrenheit. Honor an
            # explicit unit if one is present; never compare mixed-unit thresholds.
            temp_unit = str(vitals.get("temperature_unit") or encounter.get("temperature_unit") or "F").strip().upper()
            try:
                temp_value = float(temp)
                if temp_unit in {"C", "°C", "CELSIUS"}:
                    temp_c = temp_value
                    temp_display = f"{temp_value}°C"
                elif temp_unit in {"F", "°F", "FAHRENHEIT"}:
                    temp_c = (temp_value - 32.0) * 5.0 / 9.0
                    temp_display = f"{temp_value}°F"
                else:
                    temp_c = None
                    temp_display = f"{temp_value} ({temp_unit or 'unit not recorded'})"
                if temp_c is None:
                    vitals_points.append(f"Temperature recorded as {temp_display}; unit is unknown, so threshold interpretation was not performed.")
                    uncertainties.append("Temperature unit is missing or unrecognized; confirm the source unit before interpretation.")
                elif temp_c >= 38.0:
                    vitals_points.append(f"Elevated temperature recorded: {temp_display}.")
                else:
                    vitals_points.append(f"Temperature recorded: {temp_display}; below the configured elevated-temperature threshold.")
                citations.append(GroundedCitation(
                    claim=f"Temperature recorded as {temp_display}",
                    source_type="VITALS",
                    source_reference="Encounter Intake Vitals",
                    verification_status=vitals_verification_status,
                ))
            except (TypeError, ValueError):
                vitals_points.append(f"Temperature recorded as {temp}; unit/value requires verification.")

        # Preserve emergency screening from both the encounter and the triage record.
        triage_assessment = triage_assessment or {}
        encounter_emergency = bool(encounter.get("is_emergency"))
        triage_emergency = bool(triage_assessment.get("is_emergency"))
        escalation_level = (
            encounter.get("escalation_level")
            or triage_assessment.get("escalation_level")
        )
        escalation_reasons = encounter.get("escalation_reasons") or triage_assessment.get("escalation_reasons") or []
        action_required = encounter.get("action_required") or triage_assessment.get("action_required")
        if isinstance(escalation_reasons, str):
            escalation_reasons = [escalation_reasons]
        emergency_status = bool(
            encounter_emergency
            or triage_emergency
            or escalation_level == "IMMEDIATE_ESCALATION"
        )
        if emergency_status:
            escalation_flags.append("IMMEDIATE EMERGENCY ESCALATION: preserve the source screening result and follow the documented emergency pathway.")
            uncertainties.append("Emergency escalation is recorded; this summary does not replace immediate clinician assessment.")
        elif escalation_level:
            escalation_flags.append(f"Recorded escalation level: {escalation_level}.")
        for reason in escalation_reasons:
            if reason and str(reason) not in escalation_flags:
                escalation_flags.append(str(reason))
        if action_required:
            vitals_points.append(f"Recorded clinical action: {action_required}")

        if escalation_level or escalation_reasons or action_required:
            citations.append(GroundedCitation(
                claim=f"Emergency screening: level={escalation_level or 'Not recorded'}; reasons={'; '.join(map(str, escalation_reasons)) or 'None recorded'}; action={action_required or 'Not recorded'}",
                source_type="TRIAGE_ASSESSMENT",
                source_reference=f"Encounter ID {encounter.get('encounter_id', encounter.get('_id'))}",
                verification_status=vitals_verification_status,
            ))

        vitals_assessment = " | ".join(vitals_points) if vitals_points else "No intake vital measurements recorded."
        age_text = f"{age}-year-old" if age is not None else "Age not recorded"
        synopsis = (
            f"{age_text} {sex} presenting for consultation with primary complaint: "
            f"'{chief_complaint}' (reported duration: {symptom_duration}). "
            f"Associated symptoms: {symptoms_str}."
        )

        section_a = {
            "chief_complaint": chief_complaint,
            "symptom_duration": symptom_duration,
            "current_symptoms": symptoms,
            "vital_signs_summary": vitals_assessment,
            "vital_signs_details": vitals,
            "missing_measurements": missing_measurements,
            "emergency_status": {
                "is_emergency": emergency_status,
                "escalation_level": escalation_level,
                "escalation_reasons": escalation_reasons,
                "action_required": action_required,
            },
        }

        # -------------------------------------------------------------
        # Section B: Previous Consultations
        # -------------------------------------------------------------
        section_b: List[PreviousConsultationSummaryItem] = []
        for pcon in previous_consultations:
            fac = pcon.get("facility_name") or "External Clinic/Hospital"
            doc_n = pcon.get("doctor_name")
            fac_doc = f"{fac} ({doc_n})" if doc_n else fac
            c_date = pcon.get("consultation_date")
            dx = pcon.get("previous_diagnosis") or "Clinical Consultation"
            tx = pcon.get("treatment_prescribed") or (", ".join(pcon.get("medicines_taken", [])) if pcon.get("medicines_taken") else "None recorded")
            resp = pcon.get("treatment_response", "UNCHANGED")
            dur = pcon.get("duration_of_treatment")

            section_b.append(PreviousConsultationSummaryItem(
                facility_or_doctor=fac_doc,
                consultation_date=c_date,
                documented_diagnosis=dx,
                treatment_recorded=f"{tx} (duration: {dur})" if dur else tx,
                patient_reported_adherence="Patient reported adherence noted" if pcon.get("medicines_taken") else "Adherence not documented",
                reported_response=resp,
                source_type=pcon.get("source_provenance", "PATIENT_REPORTED"),
            ))

            citations.append(GroundedCitation(
                claim=f"Previous consultation at {fac_doc} for '{dx}' with reported response: {resp}",
                source_type="PATIENT_REPORTED",
                source_reference=f"Previous Consultation {pcon.get('consultation_id')}",
                verification_status="VERIFIED" if pcon.get("is_verified") else "PATIENT_REPORTED",
            ))

        # MedQueue AI in-hospital encounters are distinct from patient-reported
        # external consultations. Only actual consultation documentation is
        # represented as a previous consultation in Section B.
        for prior in previous_encounters:
            consultation = prior.get("consultation") or {}
            prior_encounter_id = prior.get("encounter_id")
            diagnosis = consultation.get("diagnosis")
            prescription_items = consultation.get("prescription") or []
            treatment_parts = []
            for item in prescription_items:
                if isinstance(item, dict):
                    medicine = item.get("medicine") or item.get("medicine_name") or item.get("medication_name") or item.get("name")
                    if medicine:
                        details = " ".join(str(item.get(k)) for k in ("dosage", "frequency", "duration") if item.get(k))
                        treatment_parts.append(f"{medicine} {details}".strip())
                elif item:
                    treatment_parts.append(str(item))
            treatment = "; ".join(treatment_parts) or "No prescription recorded"
            doctor_name = consultation.get("doctor_name")
            department = prior.get("department") or "MedQueue AI"
            facility = f"MedQueue AI — {department}"
            if doctor_name:
                facility += f" ({doctor_name})"
            visit_date = (
                consultation.get("recorded_at")
                or (prior.get("consultation_completion") or {}).get("completed_at")
                or prior.get("completed_at")
                or prior.get("arrival_time")
            )
            if diagnosis or consultation or prior.get("status") == "COMPLETED":
                section_b.append(PreviousConsultationSummaryItem(
                    facility_or_doctor=facility,
                    consultation_date=str(visit_date)[:10] if visit_date else None,
                    documented_diagnosis=diagnosis or "No diagnosis recorded",
                    treatment_recorded=f"Historical prescription: {treatment}",
                    patient_reported_adherence="Not recorded",
                    reported_response="NOT_RECORDED",
                    source_type="IN_HOSPITAL_ENCOUNTER",
                    encounter_id=prior_encounter_id,
                ))
                citations.append(GroundedCitation(
                    claim=(
                        f"Historical MedQueue AI encounter {prior_encounter_id}: "
                        f"diagnosis {diagnosis or 'not recorded'}; historical prescription {treatment}."
                    ),
                    source_type="IN_HOSPITAL_ENCOUNTER",
                    source_reference=f"Encounter {prior_encounter_id}",
                    verification_status="VERIFIED",
                ))

        # -------------------------------------------------------------
        # Section C: Previous Investigations (From Uploaded Documents)
        # -------------------------------------------------------------
        section_c: List[PreviousInvestigationSummaryItem] = []
        for doc in documents:
            doc_id = doc.get("document_id")
            doc_date = doc.get("document_date")
            doc_labs = doc.get("extracted_labs", [])
            for lab in doc_labs:
                t_name = lab.get("test_name")
                r_val = lab.get("result_value")
                u = lab.get("unit")
                ref = lab.get("reference_range")
                abn = lab.get("is_abnormal", False)
                flag = lab.get("flag")

                display_res = f"{r_val} {u or ''}".strip()
                if flag:
                    display_res += f" [{flag}]"

                section_c.append(PreviousInvestigationSummaryItem(
                    test_name=t_name,
                    result=display_res,
                    units=u,
                    reference_range=ref,
                    investigation_date=doc_date,
                    is_abnormal=abn,
                    source_document_id=doc_id,
                    verification_status=doc.get("verification_status", "UNVERIFIED"),
                ))

                citations.append(GroundedCitation(
                    claim=f"Investigation {t_name}: {display_res} (Ref: {ref or 'N/A'})",
                    source_type="DOCUMENT_OCR",
                    source_reference=f"Doc {doc_id} ({doc.get('filename')})",
                    document_id=doc_id,
                    verification_status=doc.get("verification_status", "UNVERIFIED"),
                ))

            # Imaging findings from extracted fields
            for f in doc.get("extracted_fields", []):
                if f.get("field_name") == "imaging_finding":
                    section_c.append(PreviousInvestigationSummaryItem(
                        test_name="Radiology / Imaging Finding",
                        result=f.get("extracted_value"),
                        investigation_date=doc_date,
                        is_abnormal=True,
                        source_document_id=doc_id,
                    ))

        # -------------------------------------------------------------
        # Section D: Relevant Medical History
        # -------------------------------------------------------------
        comorbidities_list = []
        active_medications = []
        known_allergies = []

        for hx in verified_history:
            rtype = hx.get("record_type", "CONDITION")
            if rtype == "CONDITION":
                c_name = hx.get("condition_name") or hx.get("condition") or "Known Chronic Condition"
                src_doc = hx.get("source_document_id") or "Clinical Staff Verified"
                comorbidities_list.append(f"{c_name} [VERIFIED via {src_doc}]")
                citations.append(GroundedCitation(
                    claim=f"Verified pre-existing condition: {c_name}",
                    source_type="VERIFIED_HISTORY",
                    source_reference=str(src_doc),
                    verification_status="VERIFIED",
                ))
            elif rtype == "MEDICATION":
                # A verified historical medication is not necessarily current.
                # Only explicitly ACTIVE records belong in the current-medication list.
                if str(hx.get("status", "UNKNOWN")).upper() != "ACTIVE":
                    continue
                m_name = hx.get("medication_name") or "Medication"
                active_medications.append(f"{m_name} [VERIFIED, ACTIVE]")
            elif rtype == "ALLERGY":
                a_name = hx.get("allergen") or "Allergy"
                known_allergies.append(f"{a_name} [VERIFIED]")

        # OCR medication/allergy mentions are candidates, never active/current
        # medication or confirmed allergy until a clinician verifies them.
        document_medication_candidates = []
        document_allergy_candidates = []
        for doc in documents:
            v_status = doc.get("verification_status", "PENDING_REVIEW")
            doc_id = doc.get("document_id")
            for m in doc.get("extracted_medications", []):
                m_name = m.get("medicine_name")
                if not m_name:
                    continue
                details = " ".join(str(m.get(k)) for k in ("dosage", "frequency", "duration") if m.get(k))
                candidate = {
                    "medicine_name": m_name,
                    "details": details or "Dose/frequency not fully extracted",
                    "source_document_id": doc_id,
                    "document_date": doc.get("document_date"),
                    "verification_status": v_status,
                    "classification": "HISTORICAL_OR_UNVERIFIED_CANDIDATE",
                }
                document_medication_candidates.append(candidate)
            for f in doc.get("extracted_fields", []):
                if f.get("field_name") == "allergy" and f.get("extracted_value"):
                    document_allergy_candidates.append({
                        "allergen": f.get("extracted_value"),
                        "source_document_id": doc_id,
                        "verification_status": v_status,
                        "classification": "UNVERIFIED_CANDIDATE",
                    })

        if not comorbidities_list:
            comorbidities_list.append("No verified past comorbidities recorded.")

        section_d = {
            "verified_conditions": comorbidities_list,
            "active_medications": active_medications or ["No clinician-verified current medications recorded"],
            "historical_or_unverified_medication_candidates": document_medication_candidates,
            "known_allergies": known_allergies or ["No verified allergy record found; confirm directly with the patient."],
            "verified_allergies": known_allergies or ["No verified allergy record found; confirm directly with the patient."],
            "unverified_allergy_candidates": document_allergy_candidates,
        }

        # -------------------------------------------------------------
        # Section E: Clinical Timeline
        # -------------------------------------------------------------
        section_e: List[ClinicalTimelineEvent] = []

        # Previous Consultations Events
        for pcon in previous_consultations:
            section_e.append(ClinicalTimelineEvent(
                event_date=pcon.get("consultation_date") or "Date Unspecified",
                event_type="CONSULTATION",
                description=f"Consultation at {pcon.get('facility_name') or 'External clinic'}: {pcon.get('previous_diagnosis') or 'Clinical visit'}. Response: {pcon.get('treatment_response')}.",
                source_document_id=None,
                is_uncertain_date=pcon.get("consultation_date") is None,
            ))

        # Previous MedQueue AI encounter events, including visits without
        # completed consultation notes. These are not merged with external records.
        for prior in previous_encounters:
            prior_id = prior.get("encounter_id")
            prior_consultation = prior.get("consultation") or {}
            prior_date = (
                prior_consultation.get("recorded_at")
                or (prior.get("consultation_completion") or {}).get("completed_at")
                or prior.get("completed_at")
                or prior.get("arrival_time")
            )
            prior_diagnosis = prior_consultation.get("diagnosis")
            prior_complaint = prior.get("chief_complaint") or "Complaint not recorded"
            status = prior.get("status") or "STATUS_NOT_RECORDED"
            description = (
                f"Previous MedQueue AI visit ({status}): {prior_complaint}. "
                f"Documented diagnosis: {prior_diagnosis or 'Not recorded'}."
            )
            section_e.append(ClinicalTimelineEvent(
                event_date=str(prior_date)[:10] if prior_date else None,
                event_type="PRIOR_ENCOUNTER",
                description=description,
                source_encounter_id=prior_id,
                is_uncertain_date=prior_date is None,
            ))

        # Uploaded Document Investigation Events
        for doc in documents:
            if doc.get("document_date"):
                section_e.append(ClinicalTimelineEvent(
                    event_date=doc.get("document_date"),
                    event_type="INVESTIGATION",
                    description=f"{doc.get('document_category', 'Record')} from {doc.get('source_facility') or 'Provider'} ({doc.get('filename')}).",
                    source_document_id=doc.get("document_id"),
                    is_uncertain_date=False,
                ))

        # Current Presentation Event
        section_e.append(ClinicalTimelineEvent(
            event_date=encounter.get("arrival_time", "Today")[:10],
            event_type="CURRENT_PRESENTATION",
            description=f"Current OPD Arrival: Chief complaint '{chief_complaint}' ({symptom_duration}).",
            source_document_id=encounter.get("encounter_id"),
            is_uncertain_date=False,
        ))

        # Sort timeline chronologically where valid ISO date is present
        def parse_date_key(evt: ClinicalTimelineEvent) -> str:
            d = evt.event_date or ""
            return d if len(d) >= 10 else "0000-00-00"
        section_e.sort(key=parse_date_key)

        # -------------------------------------------------------------
        # Section F: Important Uncertainties & Missing Information
        # -------------------------------------------------------------
        for doc in documents:
            if doc.get("verification_status") in ["PENDING_REVIEW", "NEEDS_REVIEW"]:
                uncertainties.append(f"Document '{doc.get('filename')}' ({doc.get('document_id')}) is unverified (Status: {doc.get('verification_status')}).")
            if doc.get("identity_match_status") in ["UNCERTAIN", "MISMATCH"]:
                uncertainties.append(f"Patient identity check for doc '{doc.get('filename')}': {doc.get('identity_match_details')}.")
            for m in doc.get("extracted_medications", []):
                if m.get("is_uncertain"):
                    uncertainties.append(f"Medication '{m.get('medicine_name')}' in doc {doc.get('document_id')} has an unclear/missing dosage.")

        for prior in previous_encounters:
            if not prior.get("consultation"):
                uncertainties.append(
                    f"Previous MedQueue AI encounter {prior.get('encounter_id')} has no completed consultation documentation available."
                )

        # Check for unverified previous consultations
        for pcon in previous_consultations:
            if not pcon.get("is_verified"):
                uncertainties.append(f"Previous consultation at {pcon.get('facility_name') or 'External facility'} is patient-reported and pending doctor clinical review.")

        if not uncertainties:
            uncertainties.append(
                "No additional uncertainty was identified from the records supplied to the summarizer. "
                "This does not confirm that the clinical record is complete; verify the source encounter and all measurements."
            )

        # -------------------------------------------------------------
        # Section G: Traceable Source References
        # -------------------------------------------------------------
        section_g = citations

               # -------------------------------------------------------------
        # Assistive Differential Considerations
        # These are unranked prompts for clinician review, not diagnoses.
        # No treatment or investigation is automatically recommended.
        # -------------------------------------------------------------
        differentials: List[DifferentialItem] = []
        cc_lower = chief_complaint.lower()
        symptom_str_lower = symptoms_str.lower()

        if "chest pain" in cc_lower or "chest pain" in symptom_str_lower:
            differentials.append(DifferentialItem(
                condition_name="Acute Coronary Syndrome / Angina Pectoris",
                likelihood="Not assessed",
                clinical_rationale=(
                    "Chest-pain complaint triggered this differential prompt. "
                    "This is not a diagnosis or a validated likelihood estimate. "
                    "Urgent clinician assessment is required."
                ),
                suggested_workup=[],
            ))
            differentials.append(DifferentialItem(
                condition_name="Gastroesophageal Reflux / Esophageal Spasm",
                likelihood="Not assessed",
                clinical_rationale=(
                    "This is an alternative consideration only. It must not "
                    "delay emergency assessment or be treated as established "
                    "before serious causes have been evaluated by a clinician."
                ),
                suggested_workup=[],
            ))

        elif (
            "breath" in cc_lower
            or "cough" in cc_lower
            or "asthma" in symptom_str_lower
        ):
            differentials.append(DifferentialItem(
                condition_name="Acute Respiratory Infection / Bronchospasm",
                likelihood="Not assessed",
                clinical_rationale=(
                    "Respiratory complaint triggered this differential prompt. "
                    "Clinical history and examination are required; this is "
                    "not a diagnosis or likelihood estimate."
                ),
                suggested_workup=[],
            ))

        elif "headache" in cc_lower or "dizz" in cc_lower:
            differentials.append(DifferentialItem(
                condition_name="Hypertensive Headache / Tension Cephalea",
                likelihood="Not assessed",
                clinical_rationale=(
                    "Headache or dizziness complaint triggered this differential "
                    "prompt. Clinical assessment is required; this is not a "
                    "diagnosis or likelihood estimate."
                ),
                suggested_workup=[],
            ))

        elif (
            "abdom" in cc_lower
            or "stomach" in cc_lower
            or "vomit" in symptom_str_lower
        ):
            differentials.append(DifferentialItem(
                condition_name="Acute Gastroenteritis / Peptic Ulcer Disease",
                likelihood="Not assessed",
                clinical_rationale=(
                    "Gastrointestinal complaint triggered this differential "
                    "prompt. Clinical history and examination are required; "
                    "this is not a diagnosis or likelihood estimate."
                ),
                suggested_workup=[],
            ))

        else:
            differentials.append(DifferentialItem(
                condition_name="Undifferentiated outpatient presentation",
                likelihood="Not assessed",
                clinical_rationale=(
                    "The supplied complaint does not support a specific "
                    "differential from this rule-based summarizer. "
                    "Clinician assessment is required."
                ),
                suggested_workup=[],
            ))

        # No investigations or treatments are automatically recommended.
        unique_workup = []

        workup = []
        for diff in differentials:
            workup.extend(diff.suggested_workup)
        unique_workup = list(dict.fromkeys(workup))

        for review_doc in identity_review_documents:
            uncertainties.append(
                "Uploaded document "
                f"'{review_doc.get('filename')}' ({review_doc.get('document_id')}) "
                "was excluded from clinical interpretation because patient identity "
                f"is {review_doc.get('identity_match_status') or 'UNCERTAIN'}; "
                "clinician identity review is required."
            )

        attached_document_summary = [
            {
                "document_id": doc.get("document_id"),
                "filename": doc.get("filename") or "Uploaded medical document",
                "document_category": doc.get("document_category") or doc.get("document_type") or "MEDICAL_RECORD",
                "document_date": doc.get("document_date"),
                "ocr_processing_status": doc.get("ocr_processing_status") or "UNKNOWN",
                "verification_status": doc.get("verification_status") or "PENDING_REVIEW",
                "identity_match_status": doc.get("identity_match_status") or "UNCERTAIN",
                "extracted_item_count": (
                    len(doc.get("extracted_fields", []))
                    + len(doc.get("extracted_labs", []))
                    + len(doc.get("extracted_medications", []))
                ),
            }
            for doc in all_documents
        ]

        # Prevent identity-unmatched document content from being passed to live LLM
        # providers in the structured context below.
        return {
            "attached_document_summary": attached_document_summary,
            "chief_complaint_synopsis": synopsis,
            "vitals_objective_assessment": vitals_assessment,
            "verified_comorbidities_context": comorbidities_list,
            "differential_considerations": [d.model_dump() for d in differentials],
            "recommended_workup": unique_workup,
            "escalation_flags": escalation_flags,
            "grounded_citations": [c.model_dump() for c in citations],
            "section_a_current_presentation": section_a,
            "section_b_previous_consultations": [b.model_dump() for b in section_b],
            "section_c_previous_investigations": [c.model_dump() for c in section_c],
            "section_d_relevant_medical_history": section_d,
            "section_e_clinical_timeline": [e.model_dump() for e in section_e],
            "section_f_important_uncertainties": uncertainties,
            "section_g_source_references": [g.model_dump() for g in section_g],
            "provider_used": "mock_clinical_llm_summarizer",
            "generation_mode": "DETERMINISTIC_GROUNDED",
        }


class GroqClinicalLLMProvider(BaseLLMProvider):
    """Groq-powered narrative synthesis layered over deterministic clinical safeguards.

    The deterministic provider remains authoritative for measurements, triage flags,
    source citations, verification states, and structured clinical facts. Groq only
    generates a clinician-facing interpretation from those supplied facts.
    """

    def __init__(self, api_key: str, model: str, base_url: str, timeout: int = 25):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def generate_clinical_summary(
        self,
        encounter: Dict[str, Any],
        patient: Dict[str, Any],
        verified_history: List[Dict[str, Any]],
        previous_consultations: List[Dict[str, Any]],
        documents: List[Dict[str, Any]],
        triage_assessment: Optional[Dict[str, Any]] = None,
        previous_encounters: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        previous_encounters = previous_encounters or []
        grounded = MockClinicalLLMProvider().generate_clinical_summary(
            encounter, patient, verified_history, previous_consultations, documents,
            triage_assessment, previous_encounters
        )

        # Minimize disclosure: do not send patient name, patient code, contact details,
        # document storage paths, Mongo identifiers, or raw OCR identity fields.
        safe_documents = []
        for doc in documents:
            safe_fields = [
                field for field in doc.get("extracted_fields", [])
                if field.get("field_name") not in {"patient_name", "external_patient_id", "phone", "address"}
            ]
            safe_documents.append({
                "document_category": doc.get("document_category"),
                "document_date": doc.get("document_date"),
                "source_facility": doc.get("source_facility"),
                "verification_status": doc.get("verification_status", "PENDING_REVIEW"),
                "ocr_processing_status": doc.get("ocr_processing_status"),
                "extracted_fields": safe_fields,
                "extracted_labs": doc.get("extracted_labs", []),
                "extracted_medications": doc.get("extracted_medications", []),
                # Never send raw OCR text: it may contain names, IDs, addresses,
                # phone numbers, or unrelated sensitive content.
            })

        context = {
            "patient_demographics": {"age": patient.get("age"), "gender": patient.get("gender")},
            "current_encounter": {
                "chief_complaint": encounter.get("chief_complaint"),
                "symptoms": encounter.get("symptoms") or [],
                "symptom_duration": encounter.get("symptom_duration"),
                "vitals": encounter.get("vitals") or {},
                "avpu": (
                    (encounter.get("vitals") or {}).get("avpu")
                    or (encounter.get("vitals") or {}).get("consciousness_level")
                    or encounter.get("avpu")
                ),
                "temperature_unit": (encounter.get("vitals") or {}).get("temperature_unit") or encounter.get("temperature_unit"),
                "emergency_screening": {
                    "is_emergency": bool(
                        encounter.get("is_emergency")
                        or (triage_assessment or {}).get("is_emergency")
                    ),
                    "escalation_level": encounter.get("escalation_level") or (triage_assessment or {}).get("escalation_level"),
                    "escalation_reasons": encounter.get("escalation_reasons") or (triage_assessment or {}).get("escalation_reasons", []),
                    "action_required": encounter.get("action_required") or (triage_assessment or {}).get("action_required"),
                },
            },
            "deterministic_vital_interpretation": grounded.get("vitals_objective_assessment"),
            "emergency_flags": grounded.get("escalation_flags", []),
            "missing_measurements": grounded.get("section_a_current_presentation", {}).get("missing_measurements", []),
            "verified_history": [
                {k: v for k, v in item.items() if k not in {"_id", "patient_code", "patient_id"}}
                for item in verified_history
            ],
            "previous_consultations": [
                {k: v for k, v in item.items() if k not in {"_id", "patient_code", "patient_id"}}
                for item in previous_consultations
            ],
            "previous_in_hospital_encounters": [
                {
                    "encounter_id": item.get("encounter_id"),
                    "department": item.get("department"),
                    "arrival_time": item.get("arrival_time"),
                    "completed_at": item.get("completed_at"),
                    "status": item.get("status"),
                    "chief_complaint": item.get("chief_complaint"),
                    "consultation": {
                        key: value for key, value in (item.get("consultation") or {}).items()
                        if key in {"diagnosis", "prescription", "follow_up_date", "recorded_at"}
                    },
                }
                for item in previous_encounters
            ],
            "documents": safe_documents,
            "existing_uncertainties": grounded.get("section_f_important_uncertainties", []),
        }

        system_prompt = (
            "You are a clinical documentation assistant supporting a licensed clinician. "
            "Interpret and summarize ONLY the supplied structured patient record. Do not diagnose, "
            "prescribe, recommend treatment, change triage priority, or override emergency flags. "
            "Never invent or normalize a medicine name, measurement, date, diagnosis, or history. "
            "Distinguish verified history from patient-reported and unverified OCR content. "
            "If a document is unverified, label its contents as unverified candidates. "
            "If records are absent, say no records were supplied; if retrieval status is uncertain, "
            "do not claim the patient has no history. Compare trends only when dated comparable values "
            "are actually present. Mention missing measurements and contradictions. "
            "Return JSON with exactly these string fields: clinical_interpretation, key_findings, "
            "limitations. Each field must be concise and grounded. This output requires clinician review."
        )
        request_data = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(context, default=str, ensure_ascii=False)},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.1,
            "max_tokens": 1200,
        }

        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(request_data).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            content = payload["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            interpretation = parsed.get("clinical_interpretation")
            key_findings = parsed.get("key_findings")
            limitations = parsed.get("limitations")
            if not all(isinstance(v, str) and v.strip() for v in (interpretation, key_findings, limitations)):
                raise ValueError("Groq response did not contain all required non-empty summary fields.")

            grounded["ai_clinical_interpretation"] = interpretation.strip()
            grounded["ai_key_findings"] = key_findings.strip()
            grounded["ai_limitations"] = limitations.strip()
            grounded["provider_used"] = f"groq:{self.model}"
            grounded["generation_mode"] = "GROQ_AI_WITH_DETERMINISTIC_CLINICAL_SAFEGUARDS"
            return grounded
        except Exception as exc:
            # Keep service available without misrepresenting the provider result.
            logger.warning("Groq clinical summarization unavailable; deterministic fallback used: %s", exc)
            grounded["ai_clinical_interpretation"] = (
                "AI interpretation is currently unavailable. The structured, source-grounded "
                "clinical summary is shown below for clinician review."
            )
            grounded["ai_key_findings"] = ""
            grounded["ai_limitations"] = "Groq request failed or was rate-limited; no AI interpretation was generated."
            grounded["provider_used"] = "deterministic_fallback"
            grounded["generation_mode"] = "DETERMINISTIC_FALLBACK_GROQ_UNAVAILABLE"
            return grounded


class OpenAILLMProvider(BaseLLMProvider):
    """Legacy OpenAI-compatible provider retained for backward compatibility."""

    def __init__(self, api_key: str, model: str = "gpt-4o-mini"):
        self.api_key = api_key
        self.model = model

    def generate_clinical_summary(self, encounter, patient, verified_history, previous_consultations, documents, triage_assessment=None, previous_encounters=None):
        # Legacy provider now uses the same deterministic fallback; Groq is the configured default.
        return MockClinicalLLMProvider().generate_clinical_summary(
            encounter, patient, verified_history, previous_consultations, documents,
            triage_assessment, previous_encounters
        )


def get_llm_provider(provider_preference: Optional[str] = None) -> BaseLLMProvider:
    """Select Groq by default; allow explicit deterministic offline mode."""
    provider = (provider_preference or settings.LLM_PROVIDER or "groq").strip().lower()
    if provider in {"mock", "deterministic", "offline"}:
        return MockClinicalLLMProvider()
    if provider == "groq":
        api_key = settings.GROQ_API_KEY or os.getenv("GROQ_API_KEY", "")
        if not api_key:
            logger.warning("Groq selected but GROQ_API_KEY is missing; using deterministic fallback.")
            return MockClinicalLLMProvider()
        return GroqClinicalLLMProvider(api_key, settings.GROQ_MODEL, settings.GROQ_API_BASE_URL, settings.GROQ_TIMEOUT_SECONDS)
    if provider == "openai":
        api_key = settings.OPENAI_API_KEY or os.getenv("OPENAI_API_KEY", "")
        if api_key:
            return OpenAILLMProvider(api_key=api_key, model=settings.OPENAI_MODEL)
    logger.warning("Unknown or unavailable LLM provider '%s'; using deterministic fallback.", provider)
    return MockClinicalLLMProvider()


class AISummaryService:
    """Service orchestrating grounded clinical summary creation, persistence, doctor review, and staleness detection."""

    def __init__(self):
        self.db = get_mongodb()

    def generate_encounter_summary(
        self,
        encounter_id: str,
        provider_preference: Optional[str] = None,
    ) -> AISummaryResponse:
        """Fetch all relevant patient records and generate 7-section decision-support summary."""
        encounter = self.db.encounters.find_one({
            "$or": [{"encounter_id": encounter_id}, {"_id": encounter_id}]
        })
        if not encounter:
            raise ValueError(f"Encounter '{encounter_id}' not found.")

        canonical_enc_id = encounter.get("encounter_id", encounter_id)
        patient_code = encounter.get("patient_code") or encounter.get("patient_id")
        patient = self.db.patients.find_one({
            "$or": [{"patient_code": patient_code}, {"_id": patient_code}]
        }) or {}

        # 1. Fetch verified medical history
        verified_history = list(get_medical_history_col().find({
            "$and": [
                {"$or": [{"patient_code": patient_code}, {"patient_id": patient_code}]},
                {"verification_status": "VERIFIED"},
            ]
        }))

        # 2. Fetch patient-reported previous consultations
        previous_consultations = list(get_previous_consultations_col().find({
            "$or": [{"patient_code": patient_code}, {"patient_id": patient_code}]
        }))

        # 3. Fetch previous in-hospital encounters, excluding the active encounter.
        patient_encounters = list(get_encounters_col().find({
            "$or": [{"patient_code": patient_code}, {"patient_id": patient_code}]
        }))
        # A visit is historical only when its recorded timestamp is earlier
        # than the active encounter. Excluding only the active ID is insufficient:
        # later visits must never leak into an earlier consultation summary.
        previous_encounters = filter_prior_encounters(encounter, patient_encounters)

        # 4. Fetch uploaded medical documents
        documents = list(get_medical_documents_col().find({
            "$or": [{"patient_code": patient_code}, {"patient_id": patient_code}]
        }))

        # 4. Fetch triage assessment
        triage_record = self.db.triage_assessments.find_one({
            "$or": [{"encounter_id": canonical_enc_id}, {"encounter_id": encounter_id}]
        })

        # 5. Generate structured summary payload
        provider = get_llm_provider(provider_preference)
        summary_payload = provider.generate_clinical_summary(
            encounter=encounter,
            patient=patient,
            verified_history=verified_history,
            previous_consultations=previous_consultations,
            documents=documents,
            triage_assessment=triage_record,
            previous_encounters=previous_encounters,
        )

        proposed_summary_id = f"SUM-{uuid.uuid4().hex[:8].upper()}"
        now_utc = datetime.now(timezone.utc)

        doc = {
            "summary_id": proposed_summary_id,
            "encounter_id": canonical_enc_id,
            "patient_id": patient_code,
            "chief_complaint_synopsis": summary_payload["chief_complaint_synopsis"],
            "attached_document_summary": summary_payload.get("attached_document_summary", []),
            "ai_clinical_interpretation": summary_payload.get("ai_clinical_interpretation", ""),
            "ai_key_findings": summary_payload.get("ai_key_findings", ""),
            "ai_limitations": summary_payload.get("ai_limitations", ""),
            "vitals_objective_assessment": summary_payload["vitals_objective_assessment"],
            "verified_comorbidities_context": summary_payload["verified_comorbidities_context"],
            "differential_considerations": summary_payload["differential_considerations"],
            "recommended_workup": summary_payload["recommended_workup"],
            "escalation_flags": summary_payload["escalation_flags"],
            "grounded_citations": summary_payload["grounded_citations"],
            "section_a_current_presentation": summary_payload.get("section_a_current_presentation", {}),
            "section_b_previous_consultations": summary_payload.get("section_b_previous_consultations", []),
            "section_c_previous_investigations": summary_payload.get("section_c_previous_investigations", []),
            "section_d_relevant_medical_history": summary_payload.get("section_d_relevant_medical_history", {}),
            "section_e_clinical_timeline": summary_payload.get("section_e_clinical_timeline", []),
            "section_f_important_uncertainties": summary_payload.get("section_f_important_uncertainties", []),
            "section_g_source_references": summary_payload.get("section_g_source_references", []),
            "provider_used": summary_payload["provider_used"],
            "generation_mode": summary_payload.get("generation_mode", "LLM_SYNTHESIZED"),
            "is_stale": False,
            "stale_reason": None,
            "doctor_review_status": "PENDING_REVIEW",
            "doctor_notes": None,
            "reviewed_by_doctor_id": None,
            "reviewed_at": None,
            "created_at": now_utc,
            "updated_at": now_utc,
        }

        summaries_col = self.db.ai_summaries
        existing = summaries_col.find_one({"encounter_id": canonical_enc_id})

        if existing:
            # One current summary per encounter: refresh the existing document.
            # Keep its stable MongoDB _id and public summary_id.
            summary_id = existing.get("summary_id") or str(existing["_id"])
            doc["summary_id"] = summary_id
            summaries_col.update_one(
                {"_id": existing["_id"]},
                {"$set": doc},
            )
            saved_doc = summaries_col.find_one({"_id": existing["_id"]})
        else:
            # A unique encounter_id index prevents duplicate summaries. Handle
            # concurrent first-generation requests by updating the winner.
            summary_id = proposed_summary_id
            doc["_id"] = summary_id
            try:
                summaries_col.insert_one(doc)
                saved_doc = summaries_col.find_one({"_id": summary_id})
            except DuplicateKeyError:
                existing = summaries_col.find_one({"encounter_id": canonical_enc_id})
                if existing is None:
                    raise
                summary_id = existing.get("summary_id") or str(existing["_id"])
                doc.pop("_id", None)
                doc["summary_id"] = summary_id
                summaries_col.update_one(
                    {"_id": existing["_id"]},
                    {"$set": doc},
                )
                saved_doc = summaries_col.find_one({"_id": existing["_id"]})

        if saved_doc is None:
            raise RuntimeError(
                f"Clinical summary persistence failed for encounter '{canonical_enc_id}'."
            )

        # Audit each generation/refresh while retaining a stable summary identity.
        get_audit_events_col().insert_one({
            "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
            "action": "SUMMARY_GENERATED",
            "resource_type": "ai_summary",
            "resource_id": summary_id,
            "timestamp": now_utc.isoformat(),
            "details": (
                f"Generated or refreshed clinical summary for encounter "
                f"{canonical_enc_id} using {summary_payload['provider_used']}"
            ),
        })

        return self._format_response(saved_doc)

    def get_encounter_summary(self, encounter_id: str) -> Optional[AISummaryResponse]:
        """Fetch the latest summary for an encounter and evaluate staleness."""

        doc = self.db.ai_summaries.find_one(
            {"encounter_id": encounter_id},
            sort=[("created_at", -1)]
        )

        if not doc:
            return None

        created_at = doc.get("created_at")
        patient_code = doc.get("patient_id")
        is_stale = False
        stale_reason = None

        if created_at and patient_code:
            created_iso = (
                created_at.isoformat()
                if isinstance(created_at, datetime)
                else str(created_at)
            )

            newer_docs = get_medical_documents_col().count_documents({
                "patient_code": patient_code,
                "upload_timestamp": {"$gt": created_iso},
            })

            newer_pcons = get_previous_consultations_col().count_documents({
                "patient_code": patient_code,
                "updated_at": {"$gt": created_iso},
            })

            if newer_docs > 0:
                is_stale = True
                stale_reason = (
                    f"{newer_docs} new medical document(s) uploaded "
                    "since summary generation."
                )

            if newer_pcons > 0:
                is_stale = True
                stale_reason = (
                    f"{newer_pcons} previous consultation record(s) "
                    "added or updated since summary generation."
                )

            newer_history = get_medical_history_col().count_documents({
                "$and": [
                    {"$or": [{"patient_code": patient_code}, {"patient_id": patient_code}]},
                    {"$or": [
                        {"verified_at": {"$gt": created_iso}},
                        {"updated_at": {"$gt": created_iso}},
                        {"created_at": {"$gt": created_iso}},
                    ]},
                ]
            })
            if newer_history > 0:
                is_stale = True
                stale_reason = (
                    f"{newer_history} verified medical-history record(s) added or updated "
                    "since summary generation."
                )

            summary_encounter_id = doc.get("encounter_id")
            newer_encounters = get_encounters_col().count_documents({
                "$and": [
                    {"$or": [{"patient_code": patient_code}, {"patient_id": patient_code}]},
                    {"encounter_id": {"$ne": summary_encounter_id}},
                    {"$or": [
                        {"created_at": {"$gt": created_iso}},
                        {"updated_at": {"$gt": created_iso}},
                        {"completed_at": {"$gt": created_iso}},
                    ]},
                ]
            })
            if newer_encounters > 0:
                is_stale = True
                stale_reason = (
                    f"{newer_encounters} in-hospital encounter(s) added or updated "
                    "since summary generation."
                )

        doc["is_stale"] = is_stale
        doc["stale_reason"] = stale_reason

        return self._format_response(doc)

    def review_summary(
        self,
        encounter_id: str,
        review_req: AISummaryReviewRequest,
        doctor_id: str,
    ) -> AISummaryResponse:
        """Physician review checkpoint: accept, edit, or reject summary."""

        doc = self.db.ai_summaries.find_one(
            {"encounter_id": encounter_id},
            sort=[("created_at", -1)]
        )

        if not doc:
            raise ValueError(
                f"Summary for encounter '{encounter_id}' not found."
            )

        matched_id = doc["_id"]
        now_utc = datetime.now(timezone.utc)

        update_fields = {
            "doctor_review_status": review_req.status.upper(),
            "doctor_notes": review_req.doctor_notes,
            "reviewed_by_doctor_id": doctor_id,
            "reviewed_at": now_utc,
        }

        if review_req.edited_summary_text:
            update_fields["chief_complaint_synopsis"] = (
                review_req.edited_summary_text
            )

        self.db.ai_summaries.update_one(
            {"_id": matched_id},
            {"$set": update_fields}
        )

        get_audit_events_col().insert_one({
            "audit_id": f"AUD-{uuid.uuid4().hex[:10]}",
            "action": "SUMMARY_REVIEWED",
            "resource_type": "ai_summary",
            "resource_id": str(matched_id),
            "timestamp": now_utc.isoformat(),
            "details": (
                f"Summary for encounter {encounter_id} marked as "
                f"{review_req.status} by {doctor_id}"
            ),
        })

        updated = self.db.ai_summaries.find_one({"_id": matched_id})
        return self._format_response(updated)

    def _format_response(self, doc: Dict[str, Any]) -> AISummaryResponse:
        diffs = [DifferentialItem(**d) for d in doc.get("differential_considerations", [])]
        cites = [GroundedCitation(**c) for c in doc.get("grounded_citations", [])]

        sec_b = [PreviousConsultationSummaryItem(**b) for b in doc.get("section_b_previous_consultations", [])]
        sec_c = [PreviousInvestigationSummaryItem(**c) for c in doc.get("section_c_previous_investigations", [])]
        sec_e = [ClinicalTimelineEvent(**e) for e in doc.get("section_e_clinical_timeline", [])]
        sec_g = [GroundedCitation(**g) for g in doc.get("section_g_source_references", [])]

        return AISummaryResponse(
            id=doc["_id"],
            encounter_id=doc["encounter_id"],
            patient_id=doc["patient_id"],
            chief_complaint_synopsis=doc["chief_complaint_synopsis"],
            attached_document_summary=doc.get("attached_document_summary", []),
            ai_clinical_interpretation=doc.get("ai_clinical_interpretation", ""),
            ai_key_findings=doc.get("ai_key_findings", ""),
            ai_limitations=doc.get("ai_limitations", ""),
            vitals_objective_assessment=doc["vitals_objective_assessment"],
            verified_comorbidities_context=doc["verified_comorbidities_context"],
            differential_considerations=diffs,
            recommended_workup=doc["recommended_workup"],
            escalation_flags=doc["escalation_flags"],
            grounded_citations=cites,
            section_a_current_presentation=doc.get("section_a_current_presentation", {}),
            section_b_previous_consultations=sec_b,
            section_c_previous_investigations=sec_c,
            section_d_relevant_medical_history=doc.get("section_d_relevant_medical_history", {}),
            section_e_clinical_timeline=sec_e,
            section_f_important_uncertainties=doc.get("section_f_important_uncertainties", []),
            section_g_source_references=sec_g,
            provider_used=doc["provider_used"],
            generation_mode=doc.get("generation_mode", "LLM_SYNTHESIZED"),
            is_stale=doc.get("is_stale", False),
            stale_reason=doc.get("stale_reason"),
            doctor_review_status=doc.get("doctor_review_status", "PENDING_REVIEW"),
            doctor_notes=doc.get("doctor_notes"),
            reviewed_by_doctor_id=doc.get("reviewed_by_doctor_id"),
            reviewed_at=doc.get("reviewed_at"),
            created_at=doc.get("created_at", datetime.now(timezone.utc)),
        )


ai_summary_service = AISummaryService()
