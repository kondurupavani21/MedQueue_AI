import React, { useState, useEffect } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import { useAuth } from '../context/AuthContext';
import { SeverityBadge, PriorityScoreBadge, PatientTypeBadge } from '../components/common/Badge';
import EmptyState from '../components/common/EmptyState';
import {
  Stethoscope,
  ClipboardCheck,
  Plus,
  Trash2,
  Calendar,
  FileText,
  Pill,
  HeartPulse,
  Wind,
  Droplet,
  Thermometer,
  AlertCircle,
  Save,
  CheckCircle2,
  ArrowRight,
  Sparkles,
} from 'lucide-react';
import api from '../services/api';
import PreviousRecordsAndAISummaryPanel from '../components/medical/PreviousRecordsAndAISummaryPanel';

const COMMON_DIAGNOSES = [
  'Acute Viral Upper Respiratory Infection',
  'Acute Bronchitis',
  'Acute Gastroenteritis',
  'Hypertensive Urgency / Uncontrolled HTN',
  'Type 2 Diabetes Mellitus - Follow-up',
  'Migraine / Tension Cephalea',
  'Musculoskeletal Strain / Back Pain',
  'Allergic Rhinitis / Dermatitis',
  'General Fatigue & Nutritional Evaluation',
];

export default function Consultation() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const {
    patients,
    queue,
    assignedDoctorPatient,
    completeConsultation,
    addToast,
  } = useApp();

  // Resolve one specific queue visit. Route params prefer backend entry/encounter IDs.
  const routeIdentity = id ? decodeURIComponent(id) : null;
  const getQueueIdentity = (item) =>
    item?.backendEntryId ||
    item?.entryId ||
    item?.queueEntryId ||
    item?.encounterId ||
    item?.encounter_id ||
    null;

  let patientInQueue = null;

  if (routeIdentity) {
    patientInQueue =
      queue.find((item) => getQueueIdentity(item) === routeIdentity) || null;

    // Backward compatibility for old patientId URLs is safe only when unique.
    if (!patientInQueue) {
      const legacyMatches = queue.filter((item) => item.patientId === routeIdentity);
      if (legacyMatches.length === 1) patientInQueue = legacyMatches[0];
    }
  } else if (assignedDoctorPatient) {
    const assignedIdentity = getQueueIdentity(assignedDoctorPatient);
    patientInQueue = assignedIdentity
      ? queue.find((item) => getQueueIdentity(item) === assignedIdentity) || assignedDoctorPatient
      : null;
  } else if (queue.length === 1) {
    patientInQueue = queue[0];
  }

  const targetPatientId =
    patientInQueue?.patientId ||
    (routeIdentity && patients.some((item) => item.patientId === routeIdentity)
      ? routeIdentity
      : assignedDoctorPatient?.patientId);

  const patientProfile = targetPatientId
    ? patients.find((item) => item.patientId === targetPatientId)
    : null;
  const [canonicalPatient, setCanonicalPatient] = useState(null);
  const [profileLoadError, setProfileLoadError] = useState('');

  useEffect(() => {
    let cancelled = false;
    if (!targetPatientId) return undefined;
    api.getPatient(targetPatientId)
      .then((profile) => { if (!cancelled) setCanonicalPatient(profile); })
      .catch((loadError) => {
        if (!cancelled) setProfileLoadError(loadError?.message || 'Canonical patient profile could not be loaded.');
      });
    return () => { cancelled = true; };
  }, [targetPatientId]);

  // Canonical demographics are authoritative; active queue fields supply visit-specific symptoms/vitals.
  const localVisitPatient = patientInQueue
    ? { ...(patientProfile || {}), ...patientInQueue }
    : assignedDoctorPatient && targetPatientId
      ? { ...(patientProfile || {}), ...assignedDoctorPatient }
      : patientProfile;
  const patient = localVisitPatient
    ? {
        ...localVisitPatient,
        ...(canonicalPatient || {}),
        patientId: localVisitPatient.patientId || canonicalPatient?.patient_code,
        patientName: canonicalPatient?.full_name || localVisitPatient.patientName,
        phoneNumber: canonicalPatient?.contact || localVisitPatient.phoneNumber,
        bloodGroup: canonicalPatient?.blood_group || localVisitPatient.bloodGroup,
        // Explicitly restore visit-scoped queue values after merging canonical profile.
        ...(patientInQueue || {}),
        patientName: canonicalPatient?.full_name || localVisitPatient.patientName,
        age: canonicalPatient?.age ?? localVisitPatient.age,
        gender: canonicalPatient?.gender || localVisitPatient.gender,
        bloodGroup: canonicalPatient?.blood_group || localVisitPatient.bloodGroup,
      }
    : null;

  // Consultation Form State
  const [diagnosis, setDiagnosis] = useState('');
  const [doctorNotes, setDoctorNotes] = useState('');
  const [followUpDate, setFollowUpDate] = useState('');
  // Start with no medication rows. Prescriptions must be explicitly entered by the doctor.
  const [prescriptions, setPrescriptions] = useState([]);

  // Validation
  const [error, setError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);



  if (!patient) {
    return (
      <EmptyState
        icon={Stethoscope}
        title="No Patient Selected for Consultation"
        description="Select an active waiting patient from the Priority Queue or Doctor Dashboard to begin."
        actionText="View Waiting Queue"
        actionLink="/priority-queue"
      />
    );
  }

  const addPrescriptionRow = () => {
    setPrescriptions((prev) => [
      ...prev,
      {
        medicine: '',
        dosage: '',
        frequency: '',
        duration: '',
        instructions: '',
      },
    ]);
  };

  const updatePrescriptionRow = (index, field, value) => {
    setPrescriptions((prev) => {
      const updated = [...prev];
      updated[index] = { ...updated[index], [field]: value };
      return updated;
    });
  };

  const removePrescriptionRow = (index) => {
    setPrescriptions((prev) => prev.filter((_, i) => i !== index));
  };

  const handleComplete = async (e) => {
    e.preventDefault();
    setError('');

    if (!diagnosis.trim()) {
      setError('Please provide a clinical diagnosis before completing the consultation.');
      return;
    }

    const queueIdentity =
      patient.backendEntryId ||
      patient.entryId ||
      patient.queueEntryId ||
      patient.encounterId ||
      patient.encounter_id;

    if (!queueIdentity) {
      setError(
        'This visit has no queue-entry or encounter ID. Refresh the queue and reopen the patient from the Doctor Dashboard.'
      );
      return;
    }

    setIsSubmitting(true);

    try {
      const consultationData = {
        patientId: patient.patientId,
        patientName: patient.patientName,
        backendEntryId: patient.backendEntryId || patient.entryId || patient.queueEntryId,
        entryId: patient.entryId || patient.backendEntryId || patient.queueEntryId,
        encounterId: patient.encounterId || patient.encounter_id,
        doctorName: user?.name || 'Dr. Attending Physician',
        diagnosis: diagnosis.trim(),
        prescription: prescriptions.filter((p) => p.medicine && p.medicine.trim()),
        doctorNotes: doctorNotes.trim(),
        followUpDate,
        vitalsSummary: {
          heartRate: patient.heartRate ?? null,
          spo2: patient.spo2 ?? null,
          bloodPressure: patient.bloodPressure ?? null,
          temperature: patient.temperature ?? null,
        },
      };

      const completedRecord = await completeConsultation(consultationData);

      if (!completedRecord) {
        setError(
          'The consultation was not completed because the queue update was not confirmed. The patient remains in the queue.'
        );
        return;
      }

      navigate('/priority-queue');
    } catch (completionError) {
      console.error('Consultation completion failed:', completionError);
      setError(
        completionError?.message ||
        'Consultation completion failed. The patient remains in the queue.'
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      {/* Consultation Header Banner */}
      <div className="bg-white rounded-3xl p-6 sm:p-7 border border-[#E7E0D9]/80 shadow-xs">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-5 border-b border-[#EEE9E3]">
          <div>
            <div className="flex items-center gap-2 mb-1.5">
              <span className="font-mono text-xs font-bold bg-[#F5E8E0]/70 text-[#B86F51] px-2.5 py-0.5 rounded-md">
                {patient.patientId}
              </span>
              <PatientTypeBadge type={patient.patientType} />
              <SeverityBadge severity={patient.severity} />
            </div>
            <h2 className="text-2xl font-black text-[#292725] tracking-tight">
              {patient.patientName}
            </h2>
            <p className="text-xs text-[#817A73] mt-0.5">
              {patient.age ?? 'Age not recorded'} yrs • {patient.gender || 'Gender not recorded'} • Blood group: {patient.bloodGroup || patient.blood_group || 'Not recorded'} • Attending Doctor: <strong>{user?.name || 'Dr. Attending Physician'}</strong>
            </p>
          </div>

          <div className="flex items-center gap-2">
            <Link
              to={`/patients/${patient.patientId}/history`}
              className="px-3 py-2 rounded-xl border border-[#E7E0D9] text-[#625B54] hover:bg-[#F6F3EF] text-xs font-semibold transition"
            >
              Past Visit History
            </Link>
          </div>
        </div>

        {/* Presenting Symptoms & Vitals Snapshot */}
        <div className="pt-4 grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
          <div className="bg-[#F6F3EF] rounded-xl p-2.5 border border-[#EEE9E3]">
            <span className="text-[#A39B93] block text-[10px] uppercase font-semibold">Pulse</span>
            <div className="flex items-center gap-1 font-bold text-[#292725] mt-0.5">
              <HeartPulse className="w-3.5 h-3.5 text-rose-500" />
              <span>{patient.heartRate !== null && patient.heartRate !== undefined && patient.heartRate !== '' ? `${patient.heartRate} bpm` : 'Not recorded'}</span>
            </div>
          </div>
          <div className="bg-[#F6F3EF] rounded-xl p-2.5 border border-[#EEE9E3]">
            <span className="text-[#A39B93] block text-[10px] uppercase font-semibold">SpO2</span>
            <div className="flex items-center gap-1 font-bold text-[#292725] mt-0.5">
              <Wind className="w-3.5 h-3.5 text-[#C98263]" />
              <span>{patient.spo2 !== null && patient.spo2 !== undefined && patient.spo2 !== '' ? `${patient.spo2}%` : 'Not recorded'}</span>
            </div>
          </div>
          <div className="bg-[#F6F3EF] rounded-xl p-2.5 border border-[#EEE9E3]">
            <span className="text-[#A39B93] block text-[10px] uppercase font-semibold">Blood Pressure</span>
            <div className="font-bold text-[#292725] mt-0.5">
              {patient.bloodPressure || 'Not recorded'}
            </div>
          </div>
          <div className="bg-[#F6F3EF] rounded-xl p-2.5 border border-[#EEE9E3]">
            <span className="text-[#A39B93] block text-[10px] uppercase font-semibold">Temperature</span>
            <div className="flex items-center gap-1 font-bold text-[#292725] mt-0.5">
              <Thermometer className="w-3.5 h-3.5 text-amber-500" />
              <span>
                {patient.temperature !== null && patient.temperature !== undefined && patient.temperature !== ''
                  ? `${patient.temperature}${patient.temperatureUnit || patient.temperature_unit ? ` ${patient.temperatureUnit || patient.temperature_unit}` : ' (unit not recorded)'}`
                  : 'Not recorded'}
              </span>
            </div>
          </div>
          <div className="bg-[#F6F3EF] rounded-xl p-2.5 border border-[#EEE9E3]">
            <span className="text-[#A39B93] block text-[10px] uppercase font-semibold">Priority</span>
            <div className="mt-0.5">
              <PriorityScoreBadge score={patient.priorityScore} />
            </div>
          </div>
        </div>

        {patient.symptoms && (
          <div className="mt-3 p-3 rounded-xl bg-[#F5E8E0]/50 border border-[#F5E8E0] text-xs">
            <span className="font-semibold text-[#704631]">Chief Complaints:</span>{' '}
            <span className="text-[#85543E]">
              {Array.isArray(patient.symptoms) ? patient.symptoms.join(', ') : patient.symptoms}
            </span>
          </div>
        )}
      </div>

      {/* CONSULTATION CLINICAL FORM */}
      <form onSubmit={handleComplete} className="space-y-6">
        {profileLoadError && (
          <div className="p-3 rounded-xl border border-amber-200 bg-amber-50 text-amber-800 text-xs">
            Canonical demographics could not be refreshed: {profileLoadError}
          </div>
        )}
        {error && (
          <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 flex items-center gap-2 text-rose-700 text-xs font-medium">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-500" />
            <span>{error}</span>
          </div>
        )}

        {/* PREVIOUS MEDICAL RECORDS & AI CLINICAL SUMMARY (5-SECTION CLINICAL GOVERNANCE) */}
        {(patient.encounter_id || patient.encounterId) ? (
          <PreviousRecordsAndAISummaryPanel
            key={`${patient.patientCode || patient.patientId}-${patient.encounter_id || patient.encounterId || 'no-encounter'}`}
            patientCode={patient.patientCode || patient.patientId}
            encounterId={patient.encounter_id || patient.encounterId}
            patientData={patient}
            canVerify={true}
            onUseDiagnosis={(diag) => setDiagnosis(diag)}
          />
        ) : (
          <div className="p-3 rounded-xl border border-amber-200 bg-amber-50 text-amber-800 text-xs">
            The active encounter ID is missing. AI summary lookup is paused to avoid
            querying with a patient ID or queue token. Refresh the queue and reopen
            this visit.
          </div>
        )}

        {/* 1. Clinical Diagnosis */}
        <div className="bg-white rounded-3xl p-6 border border-[#E7E0D9]/80 shadow-xs space-y-4">
          <div className="flex items-center gap-2 pb-3 border-b border-[#EEE9E3]">
            <FileText className="w-4 h-4 text-[#C98263]" />
            <h3 className="text-sm font-bold text-[#292725]">
              1. Clinical Diagnosis *
            </h3>
          </div>

          <div>
            <label className="block text-xs font-semibold text-[#625B54] mb-1">
              Primary Medical Diagnosis
            </label>
            <input
              type="text"
              value={diagnosis}
              onChange={(e) => setDiagnosis(e.target.value)}
              placeholder="e.g. Acute Upper Respiratory Tract Infection with reactive bronchospasm"
              className="w-full px-4 py-2.5 rounded-xl border border-[#E7E0D9] text-sm text-[#292725] focus:outline-hidden focus:border-[#C98263] focus:ring-3 focus:ring-[#C98263]/10 transition font-medium"
            />
          </div>

          {/* Quick Clinical Suggestions Chips */}
          <div>
            <span className="block text-[11px] font-semibold text-[#A39B93] mb-2">
              Common Clinical Suggestions:
            </span>
            <div className="flex flex-wrap gap-1.5">
              {COMMON_DIAGNOSES.map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => setDiagnosis(d)}
                  className="px-2.5 py-1 rounded-lg bg-[#F6F3EF] hover:bg-[#F5E8E0] hover:border-[#D9B39E] border border-[#E7E0D9] text-[11px] font-medium text-[#625B54] transition cursor-pointer"
                >
                  + {d}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* 2. Prescription Table */}
        <div className="bg-white rounded-3xl p-6 border border-[#E7E0D9]/80 shadow-xs space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-[#EEE9E3]">
            <div className="flex items-center gap-2">
              <Pill className="w-4 h-4 text-[#C98263]" />
              <h3 className="text-sm font-bold text-[#292725]">
                2. Medical Prescription & Regimen
              </h3>
            </div>
            <button
              type="button"
              onClick={addPrescriptionRow}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#F5E8E0] text-[#C98263] hover:bg-[#F5E8E0] text-xs font-semibold transition cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Add Medication</span>
            </button>
          </div>

          <div className="space-y-3">
            {prescriptions.map((rx, idx) => (
              <div
                key={idx}
                className="grid grid-cols-1 sm:grid-cols-12 gap-2.5 p-3 rounded-2xl bg-[#F6F3EF] border border-[#E7E0D9]/70 items-center text-xs"
              >
                {/* Medicine Name */}
                <div className="sm:col-span-4">
                  <label className="block text-[10px] font-semibold text-[#A39B93] mb-1">
                    Medicine / Drug Name
                  </label>
                  <input
                    type="text"
                    value={rx.medicine}
                    onChange={(e) => updatePrescriptionRow(idx, 'medicine', e.target.value)}
                    placeholder="e.g. Amoxicillin 500mg"
                    className="w-full px-3 py-1.5 rounded-lg border border-[#E7E0D9] text-xs bg-white focus:outline-hidden focus:border-[#C98263]"
                  />
                </div>

                {/* Dosage */}
                <div className="sm:col-span-2">
                  <label className="block text-[10px] font-semibold text-[#A39B93] mb-1">
                    Dosage
                  </label>
                  <input
                    type="text"
                    value={rx.dosage}
                    onChange={(e) => updatePrescriptionRow(idx, 'dosage', e.target.value)}
                    placeholder="1 tab"
                    className="w-full px-3 py-1.5 rounded-lg border border-[#E7E0D9] text-xs bg-white focus:outline-hidden focus:border-[#C98263]"
                  />
                </div>

                {/* Frequency */}
                <div className="sm:col-span-2">
                  <label className="block text-[10px] font-semibold text-[#A39B93] mb-1">
                    Frequency
                  </label>
                  <select
                    value={rx.frequency}
                    onChange={(e) => updatePrescriptionRow(idx, 'frequency', e.target.value)}
                    className="w-full px-2 py-1.5 rounded-lg border border-[#E7E0D9] text-xs bg-white focus:outline-hidden focus:border-[#C98263]"
                  >
                    <option value="">Select frequency</option>
                    <option value="Once daily">Once daily</option>
                    <option value="BD (Twice daily)">BD (Twice daily)</option>
                    <option value="TDS (3 times/day)">TDS (3 times/day)</option>
                    <option value="QID (4 times/day)">QID (4 times/day)</option>
                    <option value="SOS (As needed)">SOS (As needed)</option>
                  </select>
                </div>

                {/* Duration */}
                <div className="sm:col-span-2">
                  <label className="block text-[10px] font-semibold text-[#A39B93] mb-1">
                    Duration
                  </label>
                  <input
                    type="text"
                    value={rx.duration}
                    onChange={(e) => updatePrescriptionRow(idx, 'duration', e.target.value)}
                    placeholder="5 days"
                    className="w-full px-3 py-1.5 rounded-lg border border-[#E7E0D9] text-xs bg-white focus:outline-hidden focus:border-[#C98263]"
                  />
                </div>

                {/* Delete button */}
                <div className="sm:col-span-2 flex justify-end pt-3 sm:pt-0">
                  <button
                    type="button"
                    onClick={() => removePrescriptionRow(idx)}
                    className="p-2 rounded-lg text-[#A39B93] hover:text-rose-600 hover:bg-rose-50 transition cursor-pointer"
                    title="Remove medication"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* 3. Clinical Notes & Follow-up */}
        <div className="bg-white rounded-3xl p-6 border border-[#E7E0D9]/80 shadow-xs space-y-4">
          <div className="flex items-center gap-2 pb-3 border-b border-[#EEE9E3]">
            <Calendar className="w-4 h-4 text-[#C98263]" />
            <h3 className="text-sm font-bold text-[#292725]">
              3. Doctor Advice & Follow-up
            </h3>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="sm:col-span-2">
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Physician Notes / Advice to Patient
              </label>
              <textarea
                value={doctorNotes}
                onChange={(e) => setDoctorNotes(e.target.value)}
                rows="3"
                placeholder="Maintain adequate oral hydration, rest for 48 hours. Report to ER immediately if dyspnea worsens..."
                className="w-full px-4 py-2.5 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263] transition"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Follow-up Date
              </label>
              <input
                type="date"
                value={followUpDate}
                onChange={(e) => setFollowUpDate(e.target.value)}
                className="w-full px-3 py-2.5 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263] transition bg-white"
              />
              <span className="text-[11px] text-[#A39B93] mt-1 block">
                Scheduled return date for review.
              </span>
            </div>
          </div>
        </div>

        {/* SUBMISSION BUTTONS */}
        <div className="flex items-center justify-end gap-3 pt-2">
          <Link
            to="/priority-queue"
            className="px-5 py-3 rounded-xl border border-[#D9D1C9] text-[#625B54] text-sm font-semibold hover:bg-[#EEE9E3] transition cursor-pointer"
          >
            Cancel
          </Link>

          <button
            type="submit"
            disabled={isSubmitting}
            className="px-6 py-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-sm shadow-md shadow-emerald-500/20 transition active:scale-95 cursor-pointer flex items-center gap-2"
          >
            <ClipboardCheck className="w-5 h-5" />
<span>
  {isSubmitting
    ? 'Saving Consultation...'
    : 'Complete Consultation & Update Queue'}
</span>          </button>
        </div>
      </form>
    </div>
  );
}
