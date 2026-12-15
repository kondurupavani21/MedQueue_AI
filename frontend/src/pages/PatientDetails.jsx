import React, { useEffect, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import api from '../services/api';
import { SeverityBadge, PriorityScoreBadge, PatientTypeBadge } from '../components/common/Badge';
import EmptyState from '../components/common/EmptyState';
import {
  User,
  Phone,
  Calendar,
  HeartPulse,
  Wind,
  Droplet,
  Thermometer,
  Activity,
  History,
  FileText,
  Stethoscope,
  Sparkles,
  ArrowRight,
  ChevronRight,
} from 'lucide-react';

export default function PatientDetails() {
  const { id } = useParams();
  const { patients, queue, initiateCallPatient } = useApp();
  const [canonicalPatient, setCanonicalPatient] = useState(null);
  const [encounterVisits, setEncounterVisits] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState('');

  const patientInQueue = queue.find((q) => q.patientId === id);
  const localPatient = patients.find((p) => p.patientId === id) || patientInQueue;

  useEffect(() => {
    let cancelled = false;
    if (!id) return undefined;
    setHistoryLoading(true);
    setHistoryError('');
    Promise.all([api.getPatient(id), api.getPatientEncounters(id)])
      .then(([profile, encounters]) => {
        if (cancelled) return;
        setCanonicalPatient(profile);
        setEncounterVisits(Array.isArray(encounters) ? encounters : (encounters?.items || encounters?.encounters || []));
      })
      .catch((error) => {
        if (!cancelled) setHistoryError(error?.message || 'Unable to load records from the clinical database.');
      })
      .finally(() => {
        if (!cancelled) setHistoryLoading(false);
      });
    return () => { cancelled = true; };
  }, [id]);

  const patient = localPatient
    ? { ...localPatient, ...(canonicalPatient || {}) }
    : canonicalPatient
      ? {
          ...canonicalPatient,
          patientId: canonicalPatient.patient_code || canonicalPatient.patientCode || id,
          patientName: canonicalPatient.full_name || canonicalPatient.name,
          phoneNumber: canonicalPatient.contact || canonicalPatient.phone,
          bloodGroup: canonicalPatient.blood_group || canonicalPatient.bloodGroup,
        }
      : null;

  if (!patient) {
    return (
      <EmptyState
        title="Patient Record Not Found"
        description={`No registered record matching ID "${id}" was found in stored patient data.`}
        actionText="Back to Patients"
        actionLink="/priority-queue"
      />
    );
  }

  const visits = encounterVisits.length
    ? encounterVisits
    : (patient.visits || []);
  const displayValue = (value, suffix = '') =>
    value !== null && value !== undefined && value !== ''
      ? `${value}${suffix}`
      : 'Not recorded';
  const bloodPressure = patient.bloodPressure ||
    (patient.vitals?.systolic_bp != null && patient.vitals?.diastolic_bp != null
      ? `${patient.vitals.systolic_bp}/${patient.vitals.diastolic_bp}`
      : null);

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      {/* Patient Profile Card */}
      <div className="bg-white rounded-3xl p-6 sm:p-8 border border-[#E7E0D9]/80 shadow-xs">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-6 border-b border-[#EEE9E3]">
          <div className="flex items-start gap-4">
            <div className="w-16 h-16 rounded-2xl bg-[#F5E8E0] border border-[#F5E8E0] text-[#C98263] flex items-center justify-center font-bold text-xl shrink-0">
              {patient.patientName?.charAt(0) || 'P'}
            </div>
            <div>
              <div className="flex items-center gap-2 mb-1">
                <span className="font-mono text-xs font-bold bg-[#F5E8E0]/70 text-[#B86F51] px-2 py-0.5 rounded">
                  {patient.patientId}
                </span>
                <PatientTypeBadge type={patient.patientType} />
                <SeverityBadge severity={patient.currentSeverity || patient.severity} />
              </div>
              <h2 className="text-2xl font-black text-[#292725] tracking-tight">
                {patient.patientName}
              </h2>
              <div className="flex flex-wrap items-center gap-3 text-xs text-[#817A73] mt-1">
                <span>{displayValue(patient.age, ' years old')}</span>
                <span>•</span>
                <span>{patient.gender || 'Not recorded'}</span>
                <span>•</span>
                <span>Blood group: {patient.bloodGroup || patient.blood_group || 'Not recorded'}</span>
                <span>•</span>
                <span className="flex items-center gap-1">
                  <Phone className="w-3.5 h-3.5 text-[#A39B93]" />
                  {patient.phoneNumber || patient.contact || 'Not recorded'}
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2 self-start sm:self-auto">
            <Link
              to={`/priority/${patient.patientId}`}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#F5E8E0] text-[#B86F51] hover:bg-[#F5E8E0] text-xs font-semibold transition"
            >
              <Sparkles className="w-4 h-4" />
              <span>AI Triage Details</span>
            </Link>
            {patientInQueue && (
              <button
                onClick={() => initiateCallPatient(patientInQueue)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#C98263] text-white hover:bg-[#B86F51] text-xs font-semibold shadow-xs shadow-[#C98263]/20 transition cursor-pointer"
              >
                <Stethoscope className="w-4 h-4" />
                <span>Call Patient</span>
              </button>
            )}
          </div>
        </div>

        {/* Vital Signs Grid */}
        <div className="pt-6 space-y-3">
          <h4 className="text-xs font-bold uppercase tracking-wider text-[#A39B93]">
            Current Vital Signs
          </h4>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
            <div className="p-3 rounded-xl bg-[#F6F3EF] border border-[#EEE9E3]">
              <span className="text-[#A39B93] text-[10px] uppercase font-semibold">Pulse Rate</span>
              <div className="flex items-center gap-1 font-bold text-[#292725] mt-1">
                <HeartPulse className="w-3.5 h-3.5 text-rose-500" />
                <span>{displayValue(patient.heartRate ?? patient.vitals?.heart_rate, ' bpm')}</span>
              </div>
            </div>

            <div className="p-3 rounded-xl bg-[#F6F3EF] border border-[#EEE9E3]">
              <span className="text-[#A39B93] text-[10px] uppercase font-semibold">SpO2 Oxygen</span>
              <div className="flex items-center gap-1 font-bold text-[#292725] mt-1">
                <Wind className="w-3.5 h-3.5 text-[#C98263]" />
                <span>{displayValue(patient.spo2 ?? patient.vitals?.spo2, '%')}</span>
              </div>
            </div>

            <div className="p-3 rounded-xl bg-[#F6F3EF] border border-[#EEE9E3]">
              <span className="text-[#A39B93] text-[10px] uppercase font-semibold">Blood Pressure</span>
              <div className="font-bold text-[#292725] mt-1">
                {bloodPressure || 'Not recorded'}
              </div>
            </div>

            <div className="p-3 rounded-xl bg-[#F6F3EF] border border-[#EEE9E3]">
              <span className="text-[#A39B93] text-[10px] uppercase font-semibold">Temperature</span>
              <div className="flex items-center gap-1 font-bold text-[#292725] mt-1">
                <Thermometer className="w-3.5 h-3.5 text-amber-500" />
                <span>{displayValue(patient.temperature ?? patient.vitals?.temperature, patient.temperatureUnit || patient.temperature_unit ? ` ${patient.temperatureUnit || patient.temperature_unit}` : '')}</span>
              </div>
            </div>

            <div className="p-3 rounded-xl bg-[#F6F3EF] border border-[#EEE9E3]">
              <span className="text-[#A39B93] text-[10px] uppercase font-semibold">Blood Sugar</span>
              <div className="flex items-center gap-1 font-bold text-[#292725] mt-1">
                <Droplet className="w-3.5 h-3.5 text-[#C98263]" />
                <span>{displayValue(patient.sugarLevel ?? patient.vitals?.blood_sugar, ' mg/dL')}</span>
              </div>
            </div>
          </div>
        </div>

        {/* Symptoms & Chronic Disease History */}
        <div className="pt-6 grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="p-4 rounded-xl bg-[#F6F3EF] border border-[#EEE9E3] space-y-1.5">
            <span className="text-xs font-bold uppercase tracking-wider text-[#A39B93] block">
              Presenting Symptoms
            </span>
            <p className="text-sm font-semibold text-[#292725]">
              {Array.isArray(patient.symptoms)
                ? patient.symptoms.join(', ')
                : patient.symptoms || 'None recorded'}
            </p>
          </div>

          <div className="p-4 rounded-xl bg-[#F6F3EF] border border-[#EEE9E3] space-y-1.5">
            <span className="text-xs font-bold uppercase tracking-wider text-[#A39B93] block">
              Previous Diseases / Medical History
            </span>
            <p className="text-sm font-semibold text-[#292725]">
              {Array.isArray(patient.previousDiseases) && patient.previousDiseases.length > 0
                ? patient.previousDiseases.join(', ')
                : 'No chronic diseases reported'}
            </p>
            {patient.customHistory && (
              <p className="text-xs text-[#817A73] mt-1">{patient.customHistory}</p>
            )}
          </div>
        </div>
      </div>

      {/* VISIT & CONSULTATION HISTORY */}
      <div className="bg-white rounded-3xl p-6 sm:p-8 border border-[#E7E0D9]/80 shadow-xs space-y-4">
        <div className="flex items-center justify-between pb-3 border-b border-[#EEE9E3]">
          <div className="flex items-center gap-2">
            <History className="w-5 h-5 text-[#C98263]" />
            <h3 className="text-base font-bold text-[#292725]">
              Longitudinal Visit History ({visits.length} recorded)
            </h3>
          </div>
          <Link
            to={`/patients/${patient.patientId}/history`}
            className="text-xs text-[#C98263] hover:text-[#B86F51] font-semibold"
          >
            Full Timeline View →
          </Link>
        </div>

        {historyLoading ? (
          <p className="text-xs text-[#817A73] py-4">Loading encounter history…</p>
        ) : historyError && visits.length === 0 ? (
          <p className="text-xs text-rose-700 py-4">{historyError}</p>
        ) : visits.length === 0 ? (
          <p className="text-xs text-[#A39B93] italic py-4">
            No previous records available for this patient.
          </p>
        ) : (
          <div className="space-y-3">
            {visits.map((v, i) => (
              <div
                key={v.visitId || i}
                className="p-4 rounded-2xl bg-[#F6F3EF] border border-[#E7E0D9]/70 space-y-2 text-xs"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-[#292725] text-sm">
                      Visit #{visits.length - i}
                    </span>
                    <span className="text-[#A39B93]">
                      {v.visitDate || v.arrival_time || v.created_at || 'Date not recorded'} {v.visitTime || ''}
                    </span>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-full font-semibold text-[10px] ${
                      v.status === 'Consulted'
                        ? 'bg-emerald-100 text-emerald-800'
                        : 'bg-amber-100 text-amber-800'
                    }`}
                  >
                    {v.status || v.encounter_status || 'Status not recorded'}
                  </span>
                </div>

                <p className="text-[#625B54]">
                  <strong>Symptoms:</strong>{' '}
                  {Array.isArray(v.symptoms) ? v.symptoms.join(', ') : (v.symptoms || 'Not recorded')}
                </p>

                {v.diagnosis && (
                  <p className="text-[#704631] bg-[#F5E8E0] p-2.5 rounded-xl border border-[#F5E8E0] font-medium">
                    <strong>Diagnosis:</strong> {v.diagnosis || v.consultation?.diagnosis}
                  </p>
                )}

                {v.doctorNotes && (
                  <p className="text-[#817A73] italic">
                    Notes: {v.doctorNotes || v.consultation?.doctor_notes}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
