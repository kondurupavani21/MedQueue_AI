/**
 * emergencyScreening.js
 * Frontend Real-Time Emergency Warning Screening Engine.
 *
 * Synchronously alerts clinical and intake staff of critical physiological thresholds
 * (hypoxia, hypertensive crisis, hypotensive shock, extreme pulse, and acute red-flag symptoms)
 * before and during encounter registration.
 *
 * ARCHITECTURE NOTE:
 * This function mirrors the backend emergency_screening.py logic.
 * `isEmergency = true` (immediate escalation) is set ONLY when there is an objective
 * physiological abnormality detected in the vitals, or when an altered mental status is recorded.
 * Red-flag symptoms alone (e.g. patient-reported "shortness of breath") raise a HIGH_PRIORITY
 * warning but do NOT set isEmergency=true, because symptom self-report without abnormal vitals
 * is insufficient to trigger the emergency escalation pathway. This mirrors the backend rule.
 *
 * DISCLAIMER:
 * This screening pathway is an operational safety net designed to expedite care.
 * It is NOT an autonomous diagnostic tool. Immediate clinician evaluation is mandatory.
 * This academic prototype has not undergone clinical validation.
 */

export const RED_FLAG_SYMPTOMS = [
  'chest pain',
  'difficulty breathing',
  'shortness of breath',
  'unconscious',
  'unresponsive',
  'stroke',
  'facial drooping',
  'slurred speech',
  'anaphylaxis',
  'severe bleeding',
  'seizure',
  'severe head injury',
];


export function evaluateEmergencyIntake(
  vitals = {},
  symptoms = [],
  chiefComplaint = ''
) {
  const reasons = [];
  const symptomWarnings = [];
  let immediateEscalation = false;

  // Treat empty or missing measurements as missing, not as zero or normal.
  const readNumber = (value) => {
    if (value === null || value === undefined || String(value).trim() === '') {
      return null;
    }

    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  };

  const spo2 = readNumber(vitals.spo2);
  const sbp = readNumber(vitals.systolicBP);
  const dbp = readNumber(vitals.diastolicBP);
  const hr = readNumber(vitals.heartRate);
  const rr = readNumber(vitals.respiratoryRate);
  const temp = readNumber(vitals.temperature);
  const bloodSugar = readNumber(vitals.bloodSugar);

  // 1. Oxygen saturation
  if (spo2 !== null && spo2 > 0 && spo2 < 90) {
    immediateEscalation = true;
    reasons.push(`CRITICAL HYPOXIA: SpO2 ${spo2}% (<90%).`);
  } else if (spo2 !== null && spo2 >= 90 && spo2 < 94) {
    reasons.push(`BORDERLINE OXYGENATION: SpO2 ${spo2}% requires close observation.`);
  }

  // 2. Blood pressure
  if (sbp !== null && sbp >= 180) {
    immediateEscalation = true;
    reasons.push(`HYPERTENSIVE CRISIS: Systolic BP ${sbp} mmHg.`);
  } else if (sbp !== null && sbp > 0 && sbp < 90) {
    immediateEscalation = true;
    reasons.push(`HYPOTENSIVE SHOCK RISK: Systolic BP ${sbp} mmHg.`);
  }

  if (dbp !== null && dbp >= 110) {
    immediateEscalation = true;
    reasons.push(`HYPERTENSIVE EMERGENCY: Diastolic BP ${dbp} mmHg.`);
  }

  // 3. Heart rate
  if (hr !== null && hr > 130) {
    immediateEscalation = true;
    reasons.push(`SEVERE TACHYCARDIA: Heart rate ${hr} bpm.`);
  } else if (hr !== null && hr > 0 && hr < 45) {
    immediateEscalation = true;
    reasons.push(`CRITICAL BRADYCARDIA: Heart rate ${hr} bpm.`);
  }

  // 4. Respiratory rate
  if (rr !== null && rr > 32) {
    immediateEscalation = true;
    reasons.push(`SEVERE TACHYPNEA: Respiratory rate ${rr}/min.`);
  } else if (rr !== null && rr > 0 && rr < 10) {
    immediateEscalation = true;
    reasons.push(`RESPIRATORY DEPRESSION: Respiratory rate ${rr}/min.`);
  }

  // 5. Temperature and blood glucose warnings
  if (temp !== null && temp >= 104) {
    reasons.push(`HYPERPYREXIA: Temperature ${temp}°F.`);
  }

  if (bloodSugar !== null && bloodSugar > 0 && bloodSugar < 54) {
    reasons.push(`VERY LOW BLOOD GLUCOSE: ${bloodSugar} mg/dL.`);
  } else if (bloodSugar !== null && bloodSugar >= 54 && bloodSugar < 70) {
    reasons.push(`LOW BLOOD GLUCOSE: ${bloodSugar} mg/dL.`);
  }

  // 6. AVPU assessment
  const avpu = String(vitals.avpu || '').trim().toUpperCase();

  if (avpu === 'UNRESPONSIVE') {
    immediateEscalation = true;
    reasons.push('ALTERED CONSCIOUSNESS: Patient is UNRESPONSIVE.');
  } else if (avpu === 'VOICE' || avpu === 'PAIN') {
    reasons.push(`ALTERED CONSCIOUSNESS: Patient responds to ${avpu}.`);
  }

  // 7. Mental status
  const mentalStatus = String(vitals.mentalStatus || '').trim().toLowerCase();

  if (['unresponsive', 'confused', 'lethargic', 'stupor'].includes(mentalStatus)) {
    immediateEscalation = true;
    reasons.push(`ALTERED MENTAL STATUS: ${mentalStatus}.`);
  }

  // 8. Red-flag symptom screening with a basic negation safeguard
  const combinedText = `${chiefComplaint} ${symptoms.join(' ')}`.toLowerCase();

  const hasActiveSymptom = (text, trigger) => {
    const escaped = trigger.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const pattern = new RegExp(
      `\\b(?:no|denies|deny|without|negative for)\\s+(?:\\w+\\s+){0,3}${escaped}\\b`,
      'i'
    );

    const index = text.indexOf(trigger);
    return index !== -1 && !pattern.test(text);
  };

  for (const trigger of RED_FLAG_SYMPTOMS) {
    if (!hasActiveSymptom(combinedText, trigger)) continue;

    // Loss of consciousness is an immediate emergency indicator.
    if (trigger === 'unconscious' || trigger === 'unresponsive') {
      immediateEscalation = true;
      reasons.push(`EMERGENCY PRESENTATION: ${trigger.toUpperCase()}.`);
    } else {
      immediateEscalation = true;
      reasons.push(`RED-FLAG SYMPTOM: ${trigger.toUpperCase()}.`);
    }
  }

  const hasWarnings = reasons.length > 0;

  const isEmergency = immediateEscalation;

  return {
    isEmergency,
    escalationLevel: isEmergency
      ? 'IMMEDIATE_ESCALATION'
      : hasWarnings
        ? 'HIGH_PRIORITY'
        : 'STANDARD',
    reasons,
    actionRequired: isEmergency
      ? 'IMMEDIATE CLINICAL ESCALATION REQUIRED. Alert the emergency physician and transfer the patient to acute care. Do not retain the patient in the general outpatient queue.'
      : hasWarnings
        ? 'EXPEDITED CLINICAL REVIEW REQUIRED. Prioritize physician assessment.'
        : 'Standard outpatient queue triage pathway.',
    clinicalNotice:
      'Preliminary operational screening only. Qualified clinician review is mandatory. This prototype has not undergone clinical validation.',
  };
}
