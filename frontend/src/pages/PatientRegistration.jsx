import React, { useState, useEffect, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import { calculatePriority } from '../utils/priorityCalculator';
import { normalizePhone } from '../utils/patientUtils';
import { evaluateEmergencyIntake } from '../utils/emergencyScreening';
import MedicalDocumentUpload from '../components/medical/MedicalDocumentUpload';
import api from '../services/api';
import {
  UserPlus,
  RotateCcw,
  HeartPulse,
  Activity,
  Thermometer,
  Wind,
  Droplet,
  Search,
  CheckCircle,
  AlertCircle,
  AlertTriangle,
  ShieldAlert,
  History,
  Info,
  Phone,
  User,
  Calendar,
  Building2,
  Stethoscope,
  Pill,
  Plus,
  Trash2,
  FileText,
  UploadCloud,
} from 'lucide-react';

const COMMON_SYMPTOMS = [
  'Fever',
  'Cough',
  'Chest Pain',
  'Shortness of Breath',
  'Dizziness',
  'Severe Headache',
  'Abdominal Pain',
  'Vomiting',
  'Fatigue',
  'High Blood Pressure',
  'Trauma / Fall Injury',
  'Allergic Reaction',
];

const CHRONIC_CONDITIONS = [
  'Hypertension',
  'Diabetes Mellitus',
  'Cardiovascular Disease',
  'Asthma / COPD',
  'Chronic Kidney Disease',
  'Thyroid Disorder',
  'None',
];

export default function PatientRegistration() {
  const navigate = useNavigate();
  const { patients, registerPatientRecord, addToast } = useApp();

  // Form State
  const [patientName, setPatientName] = useState('');
  const [age, setAge] = useState('');
  const [gender, setGender] = useState('Male');
  const [bloodGroup, setBloodGroup] = useState('');
  const [phoneNumber, setPhoneNumber] = useState('');
  const [patientSearchQuery, setPatientSearchQuery] = useState('');
  const [patientType, setPatientType] = useState('New Card / First Visit');
  const [existingPatientMatch, setExistingPatientMatch] = useState(null);
  const [patientSearchResults, setPatientSearchResults] = useState([]);
const [isSearchingPatients, setIsSearchingPatients] = useState(false);
const [patientSearchError, setPatientSearchError] = useState('');
const [selectedPatientEncounters, setSelectedPatientEncounters] = useState([]);
const [isLoadingPatientHistory, setIsLoadingPatientHistory] = useState(false);

    // Current Encounter Symptoms
  const [chiefComplaint, setChiefComplaint] = useState('');
  const [complaintCategory, setComplaintCategory] = useState('');
  const [symptomDuration, setSymptomDuration] = useState('');
  const [customSymptomDurationValue, setCustomSymptomDurationValue] = useState('');
  const [customSymptomDurationUnit, setCustomSymptomDurationUnit] = useState('days');
  const [selectedSymptoms, setSelectedSymptoms] = useState([]);
  const [customSymptom, setCustomSymptom] = useState('');

  // Clinical Assessment
  const [avpu, setAvpu] = useState('ALERT');
  const [mentalStatus, setMentalStatus] = useState('');

  // Vital Signs
  const [temperature, setTemperature] = useState('');
  const [heartRate, setHeartRate] = useState('');
  const [respiratoryRate, setRespiratoryRate] = useState('');
  const [systolicBP, setSystolicBP] = useState('');
  const [diastolicBP, setDiastolicBP] = useState('');
  const [spo2, setSpo2] = useState('');
  const [sugarLevel, setSugarLevel] = useState('');
  const [painScore, setPainScore] = useState('');

  // Previous Consultation Inquiry (Phase 2 Requirement)
  const [hasConsultedBefore, setHasConsultedBefore] = useState('No'); // 'Yes', 'No', 'Not sure'
  const [previousConsultations, setPreviousConsultations] = useState([
    {
      id: '1',
      facilityName: '',
      doctorName: '',
      consultationDate: '',
      previousSymptoms: '',
      previousDiagnosis: '',
      previousInvestigations: '',
      treatmentPrescribed: '',
      medicinesTaken: '',
      durationOfTreatment: '',
      treatmentResponse: 'UNCHANGED', // 'IMPROVED', 'UNCHANGED', 'WORSENED', 'NOT_SURE'
      sideEffects: '',
    },
  ]);

  // Medical History
  const [selectedDiseases, setSelectedDiseases] = useState([]);
  const [customHistory, setCustomHistory] = useState('');

  // Only a backend-confirmed patient identity may own uploaded documents.
  // New patients receive their canonical ID during backend registration.
  const targetPatientId = existingPatientMatch?.patientId || null;

  // Validation / UI
  const [errors, setErrors] = useState({});
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [registrationRequestId, setRegistrationRequestId] = useState(() => crypto.randomUUID());

  // Backend patient search. A result is never selected automatically.
  useEffect(() => {
    let cancelled = false;

    if (patientType !== 'Existing Patient') {
      setIsSearchingPatients(false);
      setPatientSearchResults([]);
      setPatientSearchError('');
      return undefined;
    }

    const query = patientSearchQuery.trim();
    setIsSearchingPatients(true);
    const timer = setTimeout(async () => {
      try {
        const results = await api.searchPatients(query);
        if (cancelled) return;
        setPatientSearchResults(Array.isArray(results) ? results : []);
        setPatientSearchError('');
      } catch (error) {
        if (cancelled) return;
        console.error('Backend patient search failed:', error);
        setPatientSearchError(error?.message || 'Unable to search patient records.');
        setPatientSearchResults([]);
      } finally {
        if (!cancelled) setIsSearchingPatients(false);
      }
    }, 250);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [patientSearchQuery, patientType]);

  const selectExistingPatient = async (candidate) => {
    if (!candidate?.patient_code) {
      addToast('The selected patient record has no patient ID.', 'error');
      return;
    }

    setIsLoadingPatientHistory(true);
    setPatientSearchError('');

    try {
      const [profile, encounters] = await Promise.all([
        api.getPatient(candidate.patient_code),
        api.getPatientEncounters(candidate.patient_code),
      ]);

      if (!profile?.patient_code) {
        throw new Error('The patient profile could not be verified by the backend.');
      }

      const localProfile = patients.find(
        (patient) => patient.patientId === profile.patient_code
      );
      const selected = {
        patientId: profile.patient_code,
        patientName: profile.full_name,
        age: profile.age,
        gender: profile.gender,
        phoneNumber: profile.contact,
        totalEncounters: profile.total_encounters || 0,
        // Preserve local visit summaries if this patient exists in this browser.
        // Backend encounters remain separately available in selectedPatientEncounters.
        visits: localProfile?.visits || [],
      };

      setExistingPatientMatch(selected);
      setSelectedPatientEncounters(Array.isArray(encounters) ? encounters : []);
      setPatientName(profile.full_name || '');
      setAge(String(profile.age ?? ''));
      setGender(profile.gender || 'Other');
      setBloodGroup(profile.blood_group || '');
      setPhoneNumber(profile.contact || '');

      addToast(`Selected existing patient ${profile.patient_code}.`, 'success');
    } catch (error) {
      console.error('Unable to load selected patient:', error);
      setPatientSearchError(error?.message || 'Unable to load the selected patient record.');
      setExistingPatientMatch(null);
      setSelectedPatientEncounters([]);
    } finally {
      setIsLoadingPatientHistory(false);
    }
  };

  // Synchronous Clinical Emergency Screening
  const emergencyScreening = useMemo(() => {
    return evaluateEmergencyIntake(
      {
        spo2,
        systolicBP,
        diastolicBP,
        heartRate,
        respiratoryRate,
        temperature,
        bloodSugar: sugarLevel,
        avpu,
        mentalStatus,
      },
      [
        ...selectedSymptoms,
        ...(customSymptom.trim() ? [customSymptom.trim()] : []),
      ],
      chiefComplaint
    );
  }, [
    spo2,
    systolicBP,
    diastolicBP,
    heartRate,
    respiratoryRate,
    temperature,
    sugarLevel,
    avpu,
    mentalStatus,
    selectedSymptoms,
    customSymptom,
    chiefComplaint,
  ]);

  // Previous Consultation form helpers
  const addConsultationRow = () => {
    setPreviousConsultations((prev) => [
      ...prev,
      {
        id: String(Date.now()),
        facilityName: '',
        doctorName: '',
        consultationDate: '',
        previousSymptoms: '',
        previousDiagnosis: '',
        previousInvestigations: '',
        treatmentPrescribed: '',
        medicinesTaken: '',
        durationOfTreatment: '',
        treatmentResponse: 'UNCHANGED',
        sideEffects: '',
      },
    ]);
  };

  const updateConsultationRow = (id, field, value) => {
    setPreviousConsultations((prev) =>
      prev.map((c) => (c.id === id ? { ...c, [field]: value } : c))
    );
  };

  const removeConsultationRow = (id) => {
    setPreviousConsultations((prev) => prev.filter((c) => c.id !== id));
  };const toggleSymptom = (symptom) => {
  setSelectedSymptoms((prev) =>
    prev.includes(symptom)
      ? prev.filter((item) => item !== symptom)
      : [...prev, symptom]
  );
};

const addCustomSymptom = () => {
  const value = customSymptom.trim();
  if (!value) return;

  setSelectedSymptoms((prev) =>
    prev.some((item) => item.toLowerCase() === value.toLowerCase())
      ? prev
      : [...prev, value]
  );

  setCustomSymptom('');
};

const toggleDisease = (condition) => {
  setSelectedDiseases((prev) => {
    if (condition === 'None') {
      return prev.includes('None') ? [] : ['None'];
    }

    const withoutNone = prev.filter((item) => item !== 'None');

    return withoutNone.includes(condition)
      ? withoutNone.filter((item) => item !== condition)
      : [...withoutNone, condition];
  });
};

  const handleReset = () => {
    // A reset starts a new registration operation. Never reuse the previous
    // operation's idempotency key for a different patient/visit.
    setRegistrationRequestId(crypto.randomUUID());
    setPatientName('');
    setAge('');
    setGender('Male');
    setBloodGroup('');
    setPhoneNumber('');
    setPatientSearchQuery('');
    setPatientType('New Card / First Visit');
    setExistingPatientMatch(null);
    setPatientSearchResults([]);
    setIsSearchingPatients(false);
    setPatientSearchError('');
    setSelectedPatientEncounters([]);
    setIsLoadingPatientHistory(false);
    setChiefComplaint('');
    setSelectedSymptoms([]);
    setCustomSymptom('');
    setTemperature('');
    setHeartRate('');
    setSystolicBP('');
    setComplaintCategory('');
    setSymptomDuration('');
    setCustomSymptomDurationValue('');
    setCustomSymptomDurationUnit('days');
    setRespiratoryRate('');
    setAvpu('ALERT');
    setMentalStatus('');
    setDiastolicBP('');
    setSpo2('');
    setSugarLevel('');
    setPainScore('');
    setHasConsultedBefore('No');
    setPreviousConsultations([
      {
        id: '1',
        facilityName: '',
        doctorName: '',
        consultationDate: '',
        previousSymptoms: '',
        previousDiagnosis: '',
        previousInvestigations: '',
        treatmentPrescribed: '',
        medicinesTaken: '',
        durationOfTreatment: '',
        treatmentResponse: 'UNCHANGED',
        sideEffects: '',
      },
    ]);
    setSelectedDiseases([]);
    setCustomHistory('');
    setErrors({});
  };

  const validate = () => {
    const err = {};
    if (!patientName.trim()) err.patientName = 'Patient name is required.';
    if (!age || isNaN(age) || Number(age) < 0 || Number(age) > 125) {
      err.age = 'Please enter a valid age (0–125).';
    }
    if (!phoneNumber.trim() || normalizePhone(phoneNumber).length < 7) {
      err.phoneNumber = 'A valid phone number is required (min. 7 digits).';
    }
    if (selectedSymptoms.length === 0 && !chiefComplaint.trim()) {
      err.symptoms = 'Please select or enter at least one presenting symptom or chief complaint.';
    }
    if (symptomDuration === 'Custom') {
      const durationValue = Number(customSymptomDurationValue);
      if (!customSymptomDurationValue || !Number.isFinite(durationValue) || durationValue <= 0 || durationValue > 10000) {
        err.symptomDuration = 'Enter a duration greater than 0 and no more than 10,000.';
      }
    }
    if (temperature && (isNaN(temperature) || Number(temperature) < 90 || Number(temperature) > 110)) {
      err.temperature = 'Valid temp: 90°F–110°F.';
    }
    if (heartRate && (isNaN(heartRate) || Number(heartRate) < 30 || Number(heartRate) > 250)) {
      err.heartRate = 'Valid HR: 30–250 bpm.';
    }
    if (
  respiratoryRate &&
  (isNaN(respiratoryRate) ||
    Number(respiratoryRate) < 5 ||
    Number(respiratoryRate) > 80)
) {
  err.respiratoryRate = 'Valid respiratory rate: 5–80 breaths/min.';
}
    if (spo2 && (isNaN(spo2) || Number(spo2) < 50 || Number(spo2) > 100)) {
      err.spo2 = 'Valid SpO2: 50%–100%.';
    }
   if (
  sugarLevel !== '' &&
  (isNaN(sugarLevel) ||
    Number(sugarLevel) < 20 ||
    Number(sugarLevel) > 800)
) {
  err.sugarLevel = 'Valid sugar: 20–800 mg/dL.';
}

if (
  painScore !== '' &&
  (isNaN(painScore) ||
    Number(painScore) < 0 ||
    Number(painScore) > 10)
) {
  err.painScore = 'Pain score must be between 0 and 10.';
}
    if (systolicBP && (isNaN(systolicBP) || Number(systolicBP) < 50 || Number(systolicBP) > 260)) {
      err.bloodPressure = 'Valid systolic: 50–260.';
    }
    if (diastolicBP && (isNaN(diastolicBP) || Number(diastolicBP) < 30 || Number(diastolicBP) > 160)) {
      err.bloodPressure = 'Valid diastolic: 30–160.';
    }

    setErrors(err);
    return Object.keys(err).length === 0;
  };

 
const handleSubmit = async (e) => {
  e.preventDefault();

  const isValid = validate();

  if (!isValid) {
    console.warn('Registration stopped because validation failed.');
    return;
  }

  if (patientType === 'Existing Patient' && !existingPatientMatch) {
    addToast('Please search for and select an existing patient first.', 'error');
    return;
  }

  setIsSubmitting(true);

  try {
    const bp =
      systolicBP !== '' && diastolicBP !== ''
        ? `${systolicBP}/${diastolicBP}`
        : '';

    // New patient IDs are allocated only by the backend. Never invent a
    // browser-local ID that could collide with persistent MongoDB records.
    const assignedId = existingPatientMatch?.patientId || null;

    const effectiveChiefComplaint =
      chiefComplaint.trim() ||
      (selectedSymptoms.length > 0
        ? selectedSymptoms[0]
        : 'General Consultation');

    const resolvedSymptomDuration = symptomDuration === 'Custom'
      ? `${Number(customSymptomDurationValue)} ${customSymptomDurationUnit}`
      : (symptomDuration || 'Unknown');

    const cleanPrevConsultations =
      hasConsultedBefore === 'Yes'
        ? previousConsultations
            .filter((c) =>
              c.facilityName.trim() ||
              c.previousDiagnosis.trim() ||
              c.treatmentPrescribed.trim() ||
              c.medicinesTaken.trim()
            )
            .map((c) => ({
              facility_name: c.facilityName.trim() || 'External Clinic',
              doctor_name: c.doctorName.trim() || null,
              consultation_date: c.consultationDate || null,
              previous_symptoms: c.previousSymptoms
                ? c.previousSymptoms.split(',').map((s) => s.trim()).filter(Boolean)
                : [],
              previous_diagnosis: c.previousDiagnosis.trim() || null,
              previous_investigations: c.previousInvestigations
                ? c.previousInvestigations.split(',').map((s) => s.trim()).filter(Boolean)
                : [],
              treatment_prescribed: c.treatmentPrescribed.trim() || null,
              medicines_taken: c.medicinesTaken
                ? c.medicinesTaken.split(',').map((s) => s.trim()).filter(Boolean)
                : [],
              duration_of_treatment: c.durationOfTreatment.trim() || null,
              treatment_response: c.treatmentResponse || 'UNCHANGED',
              side_effects_reported: c.sideEffects.trim() || null,
              source_provenance: 'PATIENT_REPORTED',
            }))
        : [];

    const patientData = {
      patientId: assignedId,
      patientName: patientName.trim(),
      registrationRequestId,
      age: Number(age),
      gender,
      bloodGroup: bloodGroup || null,
      phoneNumber: phoneNumber.trim(),
      patientType: existingPatientMatch ? 'Existing Patient' : patientType,
      chiefComplaint: effectiveChiefComplaint,
      complaintCategory: complaintCategory || null,
      symptomDuration: resolvedSymptomDuration,
      symptoms: selectedSymptoms.length > 0
        ? selectedSymptoms
        : [effectiveChiefComplaint],

      // Current-visit vitals only. Blank values remain null.
      temperature: temperature !== '' ? Number(temperature) : null,
      heartRate: heartRate !== '' ? Number(heartRate) : null,
      respiratoryRate: respiratoryRate !== '' ? Number(respiratoryRate) : null,
      systolicBP: systolicBP !== '' ? Number(systolicBP) : null,
      diastolicBP: diastolicBP !== '' ? Number(diastolicBP) : null,
      bloodPressure: bp || null,
      spo2: spo2 !== '' ? Number(spo2) : null,
      sugarLevel: sugarLevel !== '' ? Number(sugarLevel) : null,
      painScore: painScore !== '' ? Number(painScore) : null,
      avpu,
      mentalStatus: mentalStatus.trim() || null,

      previousDiseases: selectedDiseases,
      customHistory: customHistory.trim(),
      hasConsultedBefore,
      previousConsultations: cleanPrevConsultations,
      visits: existingPatientMatch ? existingPatientMatch.visits || [] : [],
    };

    const triageResult = calculatePriority(patientData);

    // Wait for patient, encounter, and queue creation to finish.
    const result = await registerPatientRecord(patientData, triageResult);

    if (!result?.entryId || !result?.patientCode) {
      throw new Error('Registration did not return the expected queue entry details.');
    }

    // Save patient-reported previous consultations as supplementary history.
    if (cleanPrevConsultations.length > 0) {
      const historyResults = await Promise.allSettled(
        cleanPrevConsultations.map((pcon) =>
          api.recordPreviousConsultation(result.patientCode, {
            patient_code: result.patientCode,
            ...pcon,
          })
        )
      );

      const failedHistoryCount = historyResults.filter(
        (item) => item.status === 'rejected'
      ).length;

      if (failedHistoryCount > 0) {
        console.warn(
          `${failedHistoryCount} previous consultation record(s) could not be saved.`
        );
      }
    }

    addToast(
      existingPatientMatch
        ? `Returning patient ${patientName} registered for a new visit.`
        : `New patient ${patientName} registered successfully.`,
      existingPatientMatch ? 'info' : 'success'
    );

    // Navigate using this visit's unique queue entry ID.
    setRegistrationRequestId(crypto.randomUUID());
    navigate(`/priority/${encodeURIComponent(result.entryId)}`);
  } catch (error) {
    console.error('Patient registration failed:', error);
    addToast(
      error?.message || 'Patient registration failed. Please try again.',
      'error'
    );
  } finally {
    setIsSubmitting(false);
  }
};


  return (
    <div className="max-w-4xl mx-auto space-y-6">
      {/* Page Title & Intro */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-[#292725] tracking-tight">
            Patient Outpatient Registration & Clinical Triage
          </h2>
          <p className="text-xs text-[#817A73] mt-1">
            Capture patient intake, previous external consultations, medical documents, and run the emergency screening pathway.
          </p>
        </div>

        <button
          type="button"
          onClick={handleReset}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-[#E7E0D9] text-[#625B54] hover:bg-[#EEE9E3] text-xs font-semibold transition cursor-pointer self-start"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          <span>Clear Form</span>
        </button>
      </div>

      {/* EXISTING PATIENT DETECTION BANNER */}
      {existingPatientMatch && (
        <div className="p-4 rounded-2xl bg-[#F5E8E0] border border-[#E8D2C4] flex items-start justify-between gap-3 animate-in fade-in">
          <div className="flex items-start gap-3">
            <div className="p-2 rounded-xl bg-[#F5E8E0] text-[#B86F51] shrink-0">
              <History className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h4 className="text-sm font-bold text-[#704631]">
                  Existing Patient Identified!
                </h4>
                <span className="font-mono text-xs font-bold bg-[#E8D2C4]/80 text-[#85543E] px-2 py-0.5 rounded">
                  {existingPatientMatch.patientId}
                </span>
              </div>
              <p className="text-xs text-[#B86F51] mt-1">
                Selected backend patient <strong>{existingPatientMatch.patientName}</strong>. The existing patient profile is retained and this registration creates a separate new encounter.
              </p>
            </div>
          </div>
        </div>
      )}

      {existingPatientMatch && (
        <div className="px-4 py-3 rounded-xl bg-[#F6F3EF] border border-[#E7E0D9]">
          <h4 className="text-xs font-bold text-[#292725]">Previous Visit History</h4>
          <p className="text-xs text-[#625B54] mt-1">
            {isLoadingPatientHistory
              ? 'Loading previous encounters...'
              : `${selectedPatientEncounters.length} historical encounter(s) retrieved from the backend. Historical records are not copied into this visit's current vital signs.`}
          </p>
        </div>
      )}

      {/* SYNCHRONOUS EMERGENCY ESCALATION ALERT BANNER */}
      {emergencyScreening.isEmergency && (
        <div className="p-5 rounded-2xl bg-rose-50 border-2 border-rose-500 shadow-md flex items-start gap-4 animate-in fade-in">
          <div className="p-2.5 rounded-xl bg-rose-600 text-white shrink-0 mt-0.5 animate-pulse">
            <ShieldAlert className="w-6 h-6" />
          </div>
          <div className="space-y-2 flex-1">
            <div className="flex items-center gap-2">
              <span className="px-2.5 py-0.5 rounded-full text-xs font-black tracking-wider bg-rose-600 text-white uppercase">
                Clinical Emergency Warning
              </span>
              <span className="text-xs font-semibold text-rose-700">Immediate Action Required</span>
            </div>
            <p className="text-sm font-bold text-rose-950">
              {emergencyScreening.actionRequired}
            </p>
            <div className="space-y-1 pt-1 border-t border-rose-200">
              <p className="text-xs font-semibold text-rose-800">Critical Clinical Triggers Identified:</p>
              <ul className="list-disc list-inside space-y-0.5 text-xs text-rose-900 font-medium">
                {emergencyScreening.reasons.map((r, i) => (
                  <li key={i}>{r}</li>
                ))}
              </ul>
            </div>
            <p className="text-[11px] text-rose-600/90 italic pt-1">
              Safety Net Protocol: Standardized clinical warning pathway. Do not delay emergency physician review for administrative document uploads.
            </p>
          </div>
        </div>
      )}

      {/* REGISTRATION FORM */}
      <form onSubmit={handleSubmit} className="space-y-6">
        {/* SECTION 1: PERSONAL INFORMATION */}
        <div className="bg-white rounded-2xl p-6 border border-[#E7E0D9]/80 shadow-xs space-y-4">
          <div className="flex items-center gap-2 pb-3 border-b border-[#EEE9E3]">
            <User className="w-4 h-4 text-[#C98263]" />
            <h3 className="text-sm font-bold text-[#292725]">
              1. Patient Personal Information
            </h3>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {/* Patient contact and existing-patient search */}
            <div className="sm:col-span-2">
              {patientType === 'Existing Patient' && (
                <div className="mb-4">
                  <label className="block text-xs font-semibold text-[#625B54] mb-1">
                    Find Existing Patient *
                  </label>
                  <div className="relative">
                    <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#A39B93]">
                      <Search className="w-4 h-4" />
                    </div>
                    <input
                      type="text"
                      value={patientSearchQuery}
                      onChange={(e) => {
                        setPatientSearchQuery(e.target.value);
                        setExistingPatientMatch(null);
                        setSelectedPatientEncounters([]);
                        setPatientSearchError('');
                      }}
                      placeholder="Search by Patient ID, name, or phone number"
                      autoComplete="off"
                      className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] focus:ring-3 focus:ring-[#C98263]/10 transition"
                    />
                  </div>
                  <p className="text-[11px] text-[#817A73] mt-1">
                    Recent registered patients load automatically. Type a patient ID, name, or phone number to narrow the results.
                  </p>
                  <div className="mt-3 space-y-2">
                    {isSearchingPatients && (
                      <p className="text-xs text-[#817A73]">Searching registered patients...</p>
                    )}
                    {patientSearchError && (
                      <p className="text-xs text-rose-600">{patientSearchError}</p>
                    )}
                    {!isSearchingPatients && !patientSearchError &&
                      patientSearchResults.length === 0 && (
                        <p className="text-xs text-[#817A73]">
                          {patientSearchQuery.trim().length >= 2
                            ? 'No matching backend patient records found.'
                            : 'No patient profiles are currently available in the backend directory.'}
                        </p>
                      )}
                    {patientSearchResults.map((candidate) => (
                      <button
                        key={candidate.patient_code}
                        type="button"
                        onClick={() => selectExistingPatient(candidate)}
                        disabled={isLoadingPatientHistory}
                        className="w-full text-left p-3 rounded-xl border border-[#E7E0D9] hover:border-[#C98263] hover:bg-[#F5E8E0] disabled:opacity-50 transition"
                      >
                        <span className="block text-sm font-semibold text-[#292725]">{candidate.full_name}</span>
                        <span className="block text-xs text-[#817A73] mt-1">
                          {candidate.patient_code} · Age {candidate.age} · {candidate.gender} · {candidate.contact}
                        </span>
                        <span className="block text-xs text-[#817A73]">
                          {candidate.total_encounters || 0} previous encounter(s)
                        </span>
                      </button>
                    ))}
                    {isLoadingPatientHistory && (
                      <p className="text-xs text-[#B86F51]">Loading patient profile and encounter history...</p>
                    )}
                  </div>
                </div>
              )}

              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Phone Number *
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#A39B93]">
                  <Phone className="w-4 h-4" />
                </div>
                <input
                  type="tel"
                  value={phoneNumber}
                  onChange={(e) => {
                    setPhoneNumber(e.target.value);
                    if (patientType === 'Existing Patient') {
                      setExistingPatientMatch(null);
                      setSelectedPatientEncounters([]);
                    }
                  }}
                  placeholder="e.g. 9876543210"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] focus:ring-3 focus:ring-[#C98263]/10 transition"
                />
              </div>
              {errors.phoneNumber && (
                <p className="text-[11px] text-rose-500 mt-1">{errors.phoneNumber}</p>
              )}
            </div>

            {/* Patient Name */}
            <div className="sm:col-span-2">
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Patient Full Name *
              </label>
              <input
                type="text"
                value={patientName}
                onChange={(e) => setPatientName(e.target.value)}
                placeholder="Enter patient full name"
                className="w-full px-4 py-2.5 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] focus:ring-3 focus:ring-[#C98263]/10 transition"
              />
              {errors.patientName && (
                <p className="text-[11px] text-rose-500 mt-1">{errors.patientName}</p>
              )}
            </div>

            {/* Age */}
            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Age (Years) *
              </label>
              <input
                type="number"
                value={age}
                onChange={(e) => setAge(e.target.value)}
                placeholder="Age"
                min="0"
                max="125"
                className="w-full px-4 py-2.5 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] focus:ring-3 focus:ring-[#C98263]/10 transition"
              />
              {errors.age && (
                <p className="text-[11px] text-rose-500 mt-1">{errors.age}</p>
              )}
            </div>

            {/* Gender */}
            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Gender *
              </label>
              <select
                value={gender}
                onChange={(e) => setGender(e.target.value)}
                className="w-full px-4 py-2.5 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] bg-white"
              >
                <option value="Male">Male</option>
                <option value="Female">Female</option>
                <option value="Other">Other</option>
              </select>
            </div>

            {/* Blood Group */}
            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Blood Group
              </label>
              <select
                value={bloodGroup}
                onChange={(e) => setBloodGroup(e.target.value)}
                className="w-full px-4 py-2.5 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] bg-white"
              >
                <option value="">Unknown / Not provided</option>
                <option value="A+">A+</option>
                <option value="A-">A-</option>
                <option value="B+">B+</option>
                <option value="B-">B-</option>
                <option value="AB+">AB+</option>
                <option value="AB-">AB-</option>
                <option value="O+">O+</option>
                <option value="O-">O-</option>
              </select>
            </div>

            {/* Patient Type */}
            <div className="sm:col-span-2">
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Registration Type
              </label>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setPatientType('New Card / First Visit');
                    setPatientSearchQuery('');
                    setExistingPatientMatch(null);
                    setPatientSearchResults([]);
                    setPatientSearchError('');
                    setSelectedPatientEncounters([]);
                  }}
                  className={`py-2 px-3 text-xs font-semibold rounded-xl border transition cursor-pointer ${
                    patientType === 'New Card / First Visit' && !existingPatientMatch
                      ? 'bg-[#F5E8E0] border-[#C98263] text-[#B86F51]'
                      : 'border-[#E7E0D9] text-[#625B54] hover:border-[#D9D1C9]'
                  }`}
                >
                  New Card / First Visit
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setPatientType('Existing Patient');
                    setPatientSearchQuery('');
                    setExistingPatientMatch(null);
                    setPatientSearchResults([]);
                    setPatientSearchError('');
                    setSelectedPatientEncounters([]);
                  }}
                  className={`py-2 px-3 text-xs font-semibold rounded-xl border transition cursor-pointer ${
                    patientType === 'Existing Patient' || existingPatientMatch
                      ? 'bg-[#F5E8E0] border-[#C98263] text-[#B86F51]'
                      : 'border-[#E7E0D9] text-[#625B54] hover:border-[#D9D1C9]'
                  }`}
                >
                  Existing Patient
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* SECTION 2: CURRENT PRESENTING SYMPTOMS & CHIEF COMPLAINT */}
        <div className="bg-white rounded-2xl p-6 border border-[#E7E0D9]/80 shadow-xs space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-[#EEE9E3]">
            <div className="flex items-center gap-2">
              <Activity className="w-4 h-4 text-[#C98263]" />
              <h3 className="text-sm font-bold text-[#292725]">
                2. Current Presentation & Symptoms *
              </h3>
            </div>
            <span className="text-xs text-[#A39B93]">
              {selectedSymptoms.length} symptom(s) tagged
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="sm:col-span-2">
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Primary Chief Complaint
              </label>
              <input
                type="text"
                value={chiefComplaint}
                onChange={(e) => setChiefComplaint(e.target.value)}
                placeholder="e.g. Recurrent fever with persistent dry cough and breathlessness"
                className="w-full px-4 py-2.5 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263]"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Symptom Duration
              </label>
              <select
                value={symptomDuration}
                onChange={(e) => {
                  setSymptomDuration(e.target.value);
                  setErrors((prev) => ({ ...prev, symptomDuration: undefined }));
                }}
                className="w-full px-3 py-2.5 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263] bg-white"
              >
                <option value="">Select duration / Unknown</option>
                <option value="1 day">1 day</option>
                <option value="2-3 days">2–3 days</option>
                <option value="1 week">1 week</option>
                <option value="2 weeks">2 weeks</option>
                <option value="1 month+">1 month or more</option>
                <option value="Custom">Custom duration</option>
              </select>

              {symptomDuration === 'Custom' && (
                <div className="grid grid-cols-2 gap-2 mt-2">
                  <div>
                    <label className="block text-[11px] font-medium text-[#817A73] mb-1">
                      How long?
                    </label>
                    <input
                      type="number"
                      min="0.1"
                      max="10000"
                      step="0.1"
                      inputMode="decimal"
                      value={customSymptomDurationValue}
                      onChange={(e) => {
                        setCustomSymptomDurationValue(e.target.value);
                        setErrors((prev) => ({ ...prev, symptomDuration: undefined }));
                      }}
                      placeholder="Enter amount"
                      className="w-full px-3 py-2.5 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263]"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-medium text-[#817A73] mb-1">
                      Time unit
                    </label>
                    <select
                      value={customSymptomDurationUnit}
                      onChange={(e) => setCustomSymptomDurationUnit(e.target.value)}
                      className="w-full px-3 py-2.5 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263] bg-white"
                    >
                      <option value="minutes">Minutes</option>
                      <option value="hours">Hours</option>
                      <option value="days">Days</option>
                      <option value="weeks">Weeks</option>
                      <option value="months">Months</option>
                      <option value="years">Years</option>
                    </select>
                  </div>
                </div>
              )}
              {errors.symptomDuration && (
                <p className="text-[11px] text-rose-500 mt-1">{errors.symptomDuration}</p>
              )}
            </div>
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#625B54] mb-1">
              Complaint Category
            </label>
            <select
              value={complaintCategory}
              onChange={(e) => setComplaintCategory(e.target.value)}
              className="w-full px-3 py-2.5 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263] bg-white"
            >
              <option value="">Select category / Unknown</option>
              <option value="Cardiovascular">Cardiovascular</option>
              <option value="Respiratory">Respiratory</option>
              <option value="Neurological">Neurological</option>
              <option value="Gastrointestinal">Gastrointestinal</option>
              <option value="Musculoskeletal">Musculoskeletal</option>
              <option value="Genitourinary">Genitourinary</option>
              <option value="Dermatological">Dermatological</option>
              <option value="ENT / Eye">ENT / Eye</option>
              <option value="Endocrine / Metabolic">Endocrine / Metabolic</option>
              <option value="Mental Health">Mental Health</option>
              <option value="General / Other">General / Other</option>
            </select>
          </div>
          {errors.symptoms && (
            <p className="text-[11px] text-rose-500">{errors.symptoms}</p>
          )}

          {/* Symptom Quick Chips */}
          <div>
            <span className="block text-[11px] font-semibold text-[#817A73] mb-1.5">
              Associated Presenting Symptoms:
            </span>
            <div className="flex flex-wrap gap-2">
              {COMMON_SYMPTOMS.map((sym) => {
                const isSelected = selectedSymptoms.includes(sym);
                const isCritical = ['Chest Pain', 'Shortness of Breath', 'Trauma / Fall Injury'].includes(sym);

                return (
                  <button
                    key={sym}
                    type="button"
                    onClick={() => toggleSymptom(sym)}
                    className={`px-3 py-1.5 rounded-xl text-xs font-medium border transition cursor-pointer flex items-center gap-1.5 ${
                      isSelected
                        ? isCritical
                          ? 'bg-rose-100 border-rose-400 text-rose-800 font-bold'
                          : 'bg-[#F5E8E0] border-[#C98263] text-[#85543E] font-bold'
                        : 'bg-[#F6F3EF] border-[#E7E0D9] text-[#625B54] hover:bg-[#EEE9E3]'
                    }`}
                  >
                    <span>{sym}</span>
                    {isSelected && <span className="text-xs">✓</span>}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Custom Symptom Input */}
          <div className="flex gap-2 pt-2">
            <input
              type="text"
              value={customSymptom}
              onChange={(e) => setCustomSymptom(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  addCustomSymptom();
                }
              }}
              placeholder="Or add other specific symptom..."
              className="flex-1 px-4 py-2 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263] transition"
            />
            <button
              type="button"
              onClick={addCustomSymptom}
              className="px-4 py-2 rounded-xl bg-[#EEE9E3] hover:bg-[#E7E0D9] text-[#625B54] text-xs font-semibold transition cursor-pointer"
            >
              Add
            </button>
          </div>
        </div>

        {/* SECTION 3: PREVIOUS CONSULTATION FOR THIS PROBLEM (Phase 2 Requirement) */}
        <div className="bg-white rounded-2xl p-6 border border-[#E7E0D9]/80 shadow-xs space-y-5">
          <div className="flex items-center gap-2 pb-3 border-b border-[#EEE9E3]">
            <Stethoscope className="w-4 h-4 text-[#C98263]" />
            <h3 className="text-sm font-bold text-[#292725]">
              3. Previous Consultations for Current Problem
            </h3>
          </div>

          <div className="bg-[#F5E8E0]/50 p-4 rounded-xl border border-[#F5E8E0] space-y-3">
            <label className="block text-xs font-bold text-indigo-950">
              Have you consulted another doctor or hospital for this current problem? *
            </label>
            <div className="flex flex-wrap gap-2.5">
              {['Yes', 'No', 'Not sure'].map((opt) => (
                <button
                  key={opt}
                  type="button"
                  onClick={() => setHasConsultedBefore(opt)}
                  className={`px-4 py-2 rounded-xl text-xs font-bold border transition cursor-pointer ${
                    hasConsultedBefore === opt
                      ? 'bg-[#C98263] text-white border-[#C98263] shadow-xs'
                      : 'bg-white text-[#625B54] border-[#E7E0D9] hover:bg-[#F6F3EF]'
                  }`}
                >
                  {opt}
                </button>
              ))}
            </div>
            <p className="text-[11px] text-[#817A73]">
              Captures prior diagnosis, prescribed drugs, and whether symptoms improved, remained unchanged, or worsened. All details are optional if unknown.
            </p>
          </div>

          {/* Conditional Previous Consultation Form */}
          {hasConsultedBefore === 'Yes' && (
            <div className="space-y-4 pt-2 animate-in fade-in">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-[#292725]">
                  Documented / Patient-Reported External Consultations
                </span>
                <button
                  type="button"
                  onClick={addConsultationRow}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#F5E8E0] text-[#B86F51] hover:bg-[#F5E8E0] text-xs font-semibold transition cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add Another Consultation</span>
                </button>
              </div>

              {previousConsultations.map((pcon, idx) => (
                <div
                  key={pcon.id}
                  className="p-5 rounded-2xl bg-[#F6F3EF] border border-[#E7E0D9] space-y-4 relative"
                >
                  <div className="flex items-center justify-between pb-2 border-b border-[#E7E0D9]">
                    <span className="font-bold text-xs text-[#292725] flex items-center gap-2">
                      <Building2 className="w-3.5 h-3.5 text-[#C98263]" />
                      <span>Previous Consultation #{idx + 1}</span>
                    </span>
                    {previousConsultations.length > 1 && (
                      <button
                        type="button"
                        onClick={() => removeConsultationRow(pcon.id)}
                        className="p-1 rounded-lg text-[#A39B93] hover:text-rose-600 hover:bg-rose-50 transition cursor-pointer"
                        title="Remove consultation"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    {/* Facility */}
                    <div>
                      <label className="block text-[10px] font-semibold text-[#817A73] mb-1">
                        Previous Hospital or Clinic
                      </label>
                      <input
                        type="text"
                        value={pcon.facilityName}
                        onChange={(e) => updateConsultationRow(pcon.id, 'facilityName', e.target.value)}
                        placeholder="e.g. Apollo Clinic / City Govt Hospital"
                        className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-xs bg-white focus:outline-hidden focus:border-[#C98263]"
                      />
                    </div>

                    {/* Doctor */}
                    <div>
                      <label className="block text-[10px] font-semibold text-[#817A73] mb-1">
                        Previous Doctor Name (if known)
                      </label>
                      <input
                        type="text"
                        value={pcon.doctorName}
                        onChange={(e) => updateConsultationRow(pcon.id, 'doctorName', e.target.value)}
                        placeholder="e.g. Dr. K. Rao"
                        className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-xs bg-white focus:outline-hidden focus:border-[#C98263]"
                      />
                    </div>

                    {/* Consultation Date */}
                    <div>
                      <label className="block text-[10px] font-semibold text-[#817A73] mb-1">
                        Consultation Date (Approximate)
                      </label>
                      <input
                        type="date"
                        value={pcon.consultationDate}
                        onChange={(e) => updateConsultationRow(pcon.id, 'consultationDate', e.target.value)}
                        className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-xs bg-white focus:outline-hidden focus:border-[#C98263]"
                      />
                    </div>

                    {/* Previous Diagnosis */}
                    <div className="sm:col-span-2">
                      <label className="block text-[10px] font-semibold text-[#817A73] mb-1">
                        Previous Diagnosis (as documented or communicated)
                      </label>
                      <input
                        type="text"
                        value={pcon.previousDiagnosis}
                        onChange={(e) => updateConsultationRow(pcon.id, 'previousDiagnosis', e.target.value)}
                        placeholder="e.g. Viral Bronchitis, Acute Gastritis"
                        className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-xs bg-white focus:outline-hidden focus:border-[#C98263]"
                      />
                    </div>

                    {/* Response to Treatment */}
                    <div>
                      <label className="block text-[10px] font-semibold text-[#817A73] mb-1">
                        Response to Treatment *
                      </label>
                      <select
                        value={pcon.treatmentResponse}
                        onChange={(e) => updateConsultationRow(pcon.id, 'treatmentResponse', e.target.value)}
                        className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-xs bg-white focus:outline-hidden focus:border-[#C98263]"
                      >
                        <option value="IMPROVED">Improved</option>
                        <option value="UNCHANGED">Unchanged (No improvement)</option>
                        <option value="WORSENED">Worsened</option>
                        <option value="NOT_SURE">Not sure</option>
                      </select>
                    </div>

                    {/* Treatment Prescribed & Medicines Taken */}
                    <div className="sm:col-span-2">
                      <label className="block text-[10px] font-semibold text-[#817A73] mb-1">
                        Medicines the Patient Reports Taking & Prescriptions
                      </label>
                      <input
                        type="text"
                        value={pcon.medicinesTaken}
                        onChange={(e) => updateConsultationRow(pcon.id, 'medicinesTaken', e.target.value)}
                        placeholder="e.g. Azithromycin 500mg, Paracetamol, Cough Syrup"
                        className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-xs bg-white focus:outline-hidden focus:border-[#C98263]"
                      />
                    </div>

                    {/* Treatment Duration */}
                    <div>
                      <label className="block text-[10px] font-semibold text-[#817A73] mb-1">
                        Duration of Treatment
                      </label>
                      <input
                        type="text"
                        value={pcon.durationOfTreatment}
                        onChange={(e) => updateConsultationRow(pcon.id, 'durationOfTreatment', e.target.value)}
                        placeholder="e.g. 5 days, 2 weeks"
                        className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-xs bg-white focus:outline-hidden focus:border-[#C98263]"
                      />
                    </div>

                    {/* Previous Investigations */}
                    <div className="sm:col-span-2">
                      <label className="block text-[10px] font-semibold text-[#817A73] mb-1">
                        Previous Investigations / Tests Done
                      </label>
                      <input
                        type="text"
                        value={pcon.previousInvestigations}
                        onChange={(e) => updateConsultationRow(pcon.id, 'previousInvestigations', e.target.value)}
                        placeholder="e.g. Chest X-Ray, CBC, Blood Sugar"
                        className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-xs bg-white focus:outline-hidden focus:border-[#C98263]"
                      />
                    </div>

                    {/* Side effects reported */}
                    <div>
                      <label className="block text-[10px] font-semibold text-[#817A73] mb-1">
                        Side Effects / Adverse Symptoms
                      </label>
                      <input
                        type="text"
                        value={pcon.sideEffects}
                        onChange={(e) => updateConsultationRow(pcon.id, 'sideEffects', e.target.value)}
                        placeholder="e.g. Nausea, skin rash"
                        className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-xs bg-white focus:outline-hidden focus:border-[#C98263]"
                      />
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* SECTION 4: MEDICAL DOCUMENT UPLOAD (Prescriptions, Labs, EMR) */}
        {targetPatientId ? (
          <MedicalDocumentUpload
            patientCode={targetPatientId}
            canVerify={false}
            readOnly={false}
          />
        ) : (
          <div className="bg-white rounded-2xl p-5 border border-[#E7E0D9]/80 shadow-xs">
            <div className="flex items-start gap-3">
              <Info className="w-4 h-4 text-[#C98263] mt-0.5 shrink-0" />
              <div>
                <p className="text-sm font-semibold text-[#292725]">Medical document upload</p>
                <p className="text-xs text-[#817A73] mt-1">
                  Register this patient first. The backend will assign the permanent patient ID;
                  documents can then be uploaded from the confirmed patient record.
                </p>
              </div>
            </div>
          </div>
        )}

        {/* SECTION 5: INTAKE VITAL SIGNS */}
        <div className="bg-white rounded-2xl p-6 border border-[#E7E0D9]/80 shadow-xs space-y-4">
          <div className="flex items-center gap-2 pb-3 border-b border-[#EEE9E3]">
            <HeartPulse className="w-4 h-4 text-[#C98263]" />
            <h3 className="text-sm font-bold text-[#292725]">
              5. Intake Vital Signs (Station Measurements)
            </h3>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {/* Temperature */}
            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Body Temperature (°F)
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-[#A39B93]">
                  <Thermometer className="w-4 h-4 text-amber-500" />
                </div>
                <input
                  type="number"
                  step="0.1"
                  value={temperature}
                  onChange={(e) => setTemperature(e.target.value)}
                  placeholder="e.g. 98.6"
                  className="w-full pl-9 pr-3 py-2 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] transition"
                />
              </div>
              {errors.temperature && (
                <p className="text-[11px] text-rose-500 mt-1">{errors.temperature}</p>
              )}
            </div>

            {/* Heart Rate */}
            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Heart Rate (bpm)
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-[#A39B93]">
                  <HeartPulse className="w-4 h-4 text-rose-500" />
                </div>
                <input
                  type="number"
                  value={heartRate}
                  onChange={(e) => setHeartRate(e.target.value)}
                  placeholder="e.g. 78"
                  className="w-full pl-9 pr-3 py-2 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] transition"
                />
              </div>
              {errors.heartRate && (
                <p className="text-[11px] text-rose-500 mt-1">{errors.heartRate}</p>
              )}
            </div>
            {/* Respiratory Rate */}
<div>
  <label className="block text-xs font-semibold text-[#625B54] mb-1">
    Respiratory Rate (breaths/min)
  </label>
  <div className="relative">
    <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-[#A39B93]">
      <Wind className="w-4 h-4 text-[#C98263]" />
    </div>
    <input
      type="number"
      value={respiratoryRate}
      onChange={(e) => setRespiratoryRate(e.target.value)}
      placeholder="e.g. 16"
      className="w-full pl-9 pr-3 py-2 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] transition"
    />
  </div>
  {errors.respiratoryRate && (
  <p className="text-[11px] text-rose-500 mt-1">
    {errors.respiratoryRate}
  </p>
)}
</div>


{/* AVPU Assessment */}
<div>
  <label className="block text-xs font-semibold text-[#625B54] mb-1">
    AVPU – Level of Responsiveness
  </label>
  <select
    value={avpu}
    onChange={(e) => setAvpu(e.target.value)}
    className="w-full px-3 py-2.5 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] bg-white"
  >
    <option value="ALERT">Alert</option>
    <option value="VOICE">Responds to Voice</option>
    <option value="PAIN">Responds to Pain</option>
    <option value="UNRESPONSIVE">Unresponsive</option>
  </select>
</div>
{/* Mental Status */}
<div>
  <label className="block text-xs font-semibold text-[#625B54] mb-1">
    Mental Status / Observations
  </label>
  <input
    type="text"
    value={mentalStatus}
    onChange={(e) => setMentalStatus(e.target.value)}
    placeholder="e.g. Alert, confused, drowsy, lethargic"
    className="w-full px-3 py-2.5 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263]"
  />
</div>
            {/* SpO2 */}
            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Oxygen Saturation (SpO2 %)
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-[#A39B93]">
                  <Wind className="w-4 h-4 text-[#C98263]" />
                </div>
                <input
                  type="number"
                  value={spo2}
                  onChange={(e) => setSpo2(e.target.value)}
                  placeholder="e.g. 98"
                  className="w-full pl-9 pr-3 py-2 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] transition"
                />
              </div>
              {errors.spo2 && (
                <p className="text-[11px] text-rose-500 mt-1">{errors.spo2}</p>
              )}
            </div>

            {/* Blood Pressure */}
            <div className="sm:col-span-2">
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Blood Pressure (mmHg)
              </label>
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="number"
                  value={systolicBP}
                  onChange={(e) => setSystolicBP(e.target.value)}
                  placeholder="Systolic (e.g. 120)"
                  className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] transition"
                />
                <input
                  type="number"
                  value={diastolicBP}
                  onChange={(e) => setDiastolicBP(e.target.value)}
                  placeholder="Diastolic (e.g. 80)"
                  className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] transition"
                />
              </div>
            </div>

            {/* Blood Sugar */}
            {/* Pain Score */}
<div>
  <label className="block text-xs font-semibold text-[#625B54] mb-1">
    Pain Score (0–10)
  </label>
  <input
    type="number"
    min="0"
    max="10"
    value={painScore}
    onChange={(e) => setPainScore(e.target.value)}
    placeholder="0 = No pain, 10 = Worst pain"
    className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263]"
  />
  {errors.painScore && (
  <p className="text-[11px] text-rose-500 mt-1">
    {errors.painScore}
  </p>
)}
</div>
            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Random Blood Sugar (mg/dL)
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-[#A39B93]">
                  <Droplet className="w-4 h-4 text-[#C98263]" />
                </div>
                <input
                  type="number"
                  value={sugarLevel}
                  onChange={(e) => setSugarLevel(e.target.value)}
                  placeholder="e.g. 110"
                  className="w-full pl-9 pr-3 py-2 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] transition"
                />
              </div>
            </div>
          </div>
        </div>

        {/* SECTION 6: CHRONIC COMORBIDITIES & MEDICAL HISTORY */}
        <div className="bg-white rounded-2xl p-6 border border-[#E7E0D9]/80 shadow-xs space-y-4">
          <div className="flex items-center gap-2 pb-3 border-b border-[#EEE9E3]">
            <History className="w-4 h-4 text-[#C98263]" />
            <h3 className="text-sm font-bold text-[#292725]">
              6. Known Chronic Conditions & Past History
            </h3>
          </div>

          <div className="flex flex-wrap gap-2">
            {CHRONIC_CONDITIONS.map((cond) => {
              const isSelected = selectedDiseases.includes(cond);
              return (
                <button
                  key={cond}
                  type="button"
                  onClick={() => toggleDisease(cond)}
                  className={`px-3 py-1.5 rounded-xl text-xs font-medium border transition cursor-pointer ${
                    isSelected
                      ? 'bg-[#F5E8E0] border-[#C98263] text-[#B86F51] font-bold'
                      : 'bg-[#F6F3EF] border-[#E7E0D9] text-[#625B54] hover:bg-[#EEE9E3]'
                  }`}
                >
                  {cond}
                </button>
              );
            })}
          </div>

          <textarea
            value={customHistory}
            onChange={(e) => setCustomHistory(e.target.value)}
            rows="2"
            placeholder="Additional known chronic illnesses, previous hospitalizations, drug allergies..."
            className="w-full px-4 py-2.5 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263] transition"
          />
        </div>

        {/* SUBMIT BUTTONS */}
        <div className="flex items-center justify-end gap-3 pt-2">
          <button
            type="button"
            onClick={handleReset}
            className="px-5 py-3 rounded-xl border border-[#D9D1C9] text-[#625B54] text-sm font-semibold hover:bg-[#EEE9E3] transition cursor-pointer"
          >
            Clear
          </button>
          <button
            type="submit"
            disabled={isSubmitting}
            className="px-6 py-3 rounded-xl bg-[#C98263] hover:bg-[#B86F51] text-white font-bold text-sm shadow-md shadow-[#C98263]/25 transition active:scale-95 cursor-pointer flex items-center gap-2"
          >
            <UserPlus className="w-4 h-4" />
            <span>Register & Prioritize Patient</span>
          </button>
        </div>
      </form>
    </div>
  );
}
