import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import { useAuth } from '../context/AuthContext';
import { SeverityBadge, PriorityScoreBadge, PatientTypeBadge } from '../components/common/Badge';
import EmptyState from '../components/common/EmptyState';
import {
  Stethoscope,
  UserCheck,
  Clock,
  HeartPulse,
  Wind,
  Droplet,
  Thermometer,
  FileText,
  CheckCircle2,
  ArrowRight,
  AlertTriangle,
  History,
  Activity,
  Calendar,
} from 'lucide-react';
import { calculateWaitingTime } from '../utils/timeUtils';
import PreviousRecordsAndAISummaryPanel from '../components/medical/PreviousRecordsAndAISummaryPanel';
import api from '../services/api';

export default function DoctorDashboard() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const {
    assignedDoctorPatient,
    currentPatient,
    sortedQueue,
    consultations,
    initiateCallPatient,
    patients,
  } = useApp();

  // If a patient was actively called and assigned, use that; otherwise fall back to top of queue for easy one-click call
  const activePatient = assignedDoctorPatient;

  // Backend encounter history is the source of truth for longitudinal visits.
  const [backendEncounters, setBackendEncounters] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState('');

  useEffect(() => {
    let cancelled = false;
    const loadEncounterHistory = async () => {
      if (!activePatient?.patientId) {
        setBackendEncounters([]);
        setHistoryError('');
        return;
      }
      setHistoryLoading(true);
      setHistoryError('');
      try {
        const response = await api.getPatientEncounters(activePatient.patientId);
        const records = Array.isArray(response)
          ? response
          : Array.isArray(response?.items)
            ? response.items
            : Array.isArray(response?.encounters)
              ? response.encounters
              : [];
        if (!cancelled) {
          setBackendEncounters(records.filter((record) =>
            String(record.encounter_id || record.encounterId || '') !== String(activePatient.encounterId || '')
          ));
        }
      } catch (error) {
        if (!cancelled) {
          setBackendEncounters([]);
          setHistoryError(error?.message || 'Unable to load backend encounter history.');
        }
      } finally {
        if (!cancelled) setHistoryLoading(false);
      }
    };
    loadEncounterHistory();
    return () => { cancelled = true; };
  }, [activePatient?.patientId, activePatient?.encounterId]);

  const formatRecorded = (value, suffix = '') =>
    value === null || value === undefined || value === ''
      ? 'Not recorded'
      : `${value}${suffix}`;

  const previousEncounters = backendEncounters;

  return (
    <div className="space-y-6">
      {/* Doctor Workspace Header */}
      <div className="bg-white rounded-3xl p-6 sm:p-7 border border-[#E7E0D9]/80 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <div className="w-14 h-14 rounded-2xl bg-[#F5E8E0] border border-[#F5E8E0] flex items-center justify-center text-[#C98263] shadow-2xs shrink-0">
            <Stethoscope className="w-7 h-7" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-xl sm:text-2xl font-black text-[#292725] tracking-tight">
                {user?.name || 'Dr. Attending Physician'}
              </h2>
              <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 text-xs font-semibold border border-emerald-200">
                Online Desk
              </span>
            </div>
            <p className="text-xs text-[#817A73] mt-1">
              Department: {user?.department || 'Outpatient Clinical Services'} • Attending Room 102
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <Link
            to="/waiting-room"
            target="_blank"
            className="px-3.5 py-2.5 rounded-xl bg-[#F5E8E0] border border-[#E8D2C4] text-[#85543E] hover:bg-[#F5E8E0] text-xs font-semibold flex items-center gap-1.5 transition shadow-2xs"
            title="Open OPD Waiting Room Public Display for patients"
          >
            <span>📺 Public Waiting Display</span>
          </Link>
          <Link
            to="/priority-queue"
            className="px-4 py-2.5 rounded-xl border border-[#E7E0D9] text-[#625B54] hover:bg-[#F6F3EF] text-xs font-semibold transition"
          >
            Review Waiting Queue ({sortedQueue.length})
          </Link>
        </div>
      </div>

      {/* CURRENTLY ASSIGNED PATIENT SECTION */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left 2 Cols: Active Consultation Desk */}
        <div className="lg:col-span-2 space-y-6">
          <div className="bg-white rounded-3xl p-6 sm:p-7 border border-[#E7E0D9]/80 shadow-xs">
            <div className="flex items-center justify-between pb-4 border-b border-[#EEE9E3] mb-5">
              <div className="flex items-center gap-2">
                <UserCheck className="w-5 h-5 text-[#C98263]" />
                <h3 className="text-base font-bold text-[#292725]">
                  Currently Assigned Patient
                </h3>
              </div>
              {activePatient && (
                <span className="text-xs font-mono font-bold bg-[#F5E8E0] text-[#B86F51] px-2.5 py-1 rounded-md border border-[#F5E8E0]">
                  Room Ready
                </span>
              )}
            </div>

            {!activePatient ? (
              <div className="text-center py-10 px-4 bg-[#F6F3EF] rounded-2xl border border-dashed border-[#E7E0D9]">
                <Stethoscope className="w-12 h-12 text-[#D9D1C9] mx-auto mb-3" />
                <h4 className="text-base font-bold text-[#625B54] mb-1">
                  No patient is currently assigned.
                </h4>
                <p className="text-xs text-[#A39B93] max-w-sm mx-auto mb-5">
                  Call the next patient from the waiting queue into the consultation room to begin clinical examination.
                </p>

                {currentPatient ? (
                  (currentPatient.emergencyRisk || currentPatient.escalationLevel === 'IMMEDIATE_ESCALATION') ? (
                    <div className="max-w-xl mx-auto rounded-xl border-2 border-rose-300 bg-rose-50 p-4 text-left" role="alert">
                      <div className="flex items-start gap-2">
                        <AlertTriangle className="w-5 h-5 text-rose-700 shrink-0" />
                        <div>
                          <p className="text-sm font-extrabold text-rose-900">Emergency escalation — routine OPD call blocked</p>
                          <p className="text-xs text-rose-800 mt-1">
                            {currentPatient.actionRequired || 'Follow the hospital emergency handover pathway immediately. Do not retain this encounter in routine OPD consultation.'}
                          </p>
                          {(currentPatient.escalationReasons || []).length > 0 && (
                            <ul className="list-disc pl-4 mt-2 text-xs text-rose-800">
                              {currentPatient.escalationReasons.map((reason, index) => <li key={index}>{reason}</li>)}
                            </ul>
                          )}
                        </div>
                      </div>
                    </div>
                  ) : (
                    <button
                      onClick={() => initiateCallPatient(currentPatient)}
                      className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-[#C98263] hover:bg-[#B86F51] text-white text-xs font-bold shadow-md shadow-blue-500/20 transition active:scale-95 cursor-pointer"
                    >
                      <UserCheck className="w-4 h-4" />
                      <span>Call Next Patient: {currentPatient.patientName} ({currentPatient.patientId})</span>
                    </button>
                  )
                ) : (
                  <Link
                    to="/patients/register"
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-[#E7E0D9] hover:bg-[#D9D1C9] text-[#292725] text-xs font-semibold transition"
                  >
                    Register New Patient
                  </Link>
                )}
              </div>
            ) : (
              <div className="space-y-6">
                {(activePatient.emergencyRisk || activePatient.escalationLevel === 'IMMEDIATE_ESCALATION') && (
                  <div className="rounded-2xl border-2 border-rose-300 bg-rose-50 p-4" role="alert">
                    <div className="flex items-start gap-3">
                      <AlertTriangle className="w-6 h-6 text-rose-700 shrink-0" />
                      <div>
                        <h3 className="text-sm font-extrabold text-rose-900">Emergency escalation required</h3>
                        <p className="text-xs text-rose-800 mt-1">
                          {activePatient.actionRequired || 'This encounter must not proceed through routine OPD consultation. Follow the hospital emergency handover pathway.'}
                        </p>
                        {(activePatient.escalationReasons || []).length > 0 && (
                          <ul className="list-disc pl-4 mt-2 text-xs text-rose-800">
                            {activePatient.escalationReasons.map((reason, index) => <li key={index}>{reason}</li>)}
                          </ul>
                        )}
                      </div>
                    </div>
                  </div>
                )}

                {/* Active Patient Details Banner */}
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-5 rounded-2xl bg-[#F5E8E0]/50 border border-[#F5E8E0]">
                  <div>
                    <div className="flex items-center gap-2 mb-1.5">
                      <span className="font-mono text-xs font-bold bg-[#E8D2C4]/80 text-[#85543E] px-2 py-0.5 rounded">
                        {activePatient.patientId}
                      </span>
                      <PatientTypeBadge type={activePatient.patientType} />
                      <SeverityBadge severity={activePatient.severity} />
                    </div>
                    <h4 className="text-xl font-extrabold text-[#292725] tracking-tight">
                      {activePatient.patientName}
                    </h4>
                    <p className="text-xs text-[#625B54] mt-1">
                      {activePatient.age} years old • {activePatient.gender || 'N/A'} • Contact: {activePatient.phoneNumber || 'N/A'}
                    </p>
                  </div>

                  <div className="text-right sm:border-l sm:border-[#E8D2C4] sm:pl-5">
                    <span className="text-[10px] uppercase font-bold text-[#A39B93] block mb-0.5">
                      Priority Score
                    </span>
                    <PriorityScoreBadge score={activePatient.priorityScore} />
                  </div>
                </div>

                {/* Presenting Symptoms & Vitals */}
                <div className="space-y-3">
                  <h5 className="text-xs font-bold uppercase tracking-wider text-[#A39B93]">
                    Clinical Intake Information
                  </h5>
                  <div className="p-4 rounded-xl bg-[#F6F3EF] border border-[#EEE9E3] space-y-3">
                    <div>
                      <span className="text-xs font-semibold text-[#817A73]">Reported Symptoms:</span>
                      <p className="text-sm font-bold text-[#292725] mt-0.5">
                        {Array.isArray(activePatient.symptoms)
                          ? activePatient.symptoms.join(', ')
                          : activePatient.symptoms || 'None specified'}
                      </p>
                    </div>

                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-2 border-t border-[#E7E0D9]/60 text-xs">
                      <div>
                        <span className="text-[#A39B93] block text-[10px]">Pulse</span>
                        <strong className="text-[#292725]">{formatRecorded(activePatient.heartRate, ' bpm')}</strong>
                      </div>
                      <div>
                        <span className="text-[#A39B93] block text-[10px]">SpO2</span>
                        <strong className="text-[#292725]">{formatRecorded(activePatient.spo2, '%')}</strong>
                      </div>
                      <div>
                        <span className="text-[#A39B93] block text-[10px]">Blood Pressure</span>
                        <strong className="text-[#292725]">{activePatient.bloodPressure || 'Not recorded'}</strong>
                      </div>
                      <div>
                        <span className="text-[#A39B93] block text-[10px]">Temperature</span>
                        <strong className="text-[#292725]">{formatRecorded(activePatient.temperature, '°F')}</strong>
                      </div>
                    </div>
                  </div>
                </div>

                {/* Previous backend encounters (excluding this active encounter) */}
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h5 className="text-xs font-bold uppercase tracking-wider text-[#A39B93]">
                      Previous Backend Encounters ({previousEncounters.length})
                    </h5>
                    <Link
                      to={`/patients/${activePatient.patientId}/history`}
                      className="text-xs text-[#C98263] hover:text-[#B86F51] font-semibold"
                    >
                      Full Record →
                    </Link>
                  </div>

                  {historyLoading ? (
                    <p className="text-xs text-[#A39B93] bg-[#F6F3EF] p-3 rounded-xl">Loading encounter history…</p>
                  ) : historyError ? (
                    <p className="text-xs text-amber-700 bg-amber-50 p-3 rounded-xl">{historyError}</p>
                  ) : previousEncounters.length === 0 ? (
                    <p className="text-xs text-[#A39B93] italic bg-[#F6F3EF] p-3 rounded-xl">
                      No earlier backend encounters found for this patient.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {previousEncounters.slice(0, 3).map((visit, i) => (
                        <div key={visit.encounter_id || visit.encounterId || i} className="p-3 rounded-xl bg-[#F6F3EF] border border-[#E7E0D9]/60 text-xs">
                          <div className="flex justify-between gap-2 font-semibold text-[#292725] mb-1">
                            <span>{visit.chief_complaint || 'Encounter complaint not recorded'}</span>
                            <span className="text-[#A39B93] shrink-0">{visit.created_at || visit.encounter_date || visit.visit_date || 'Date not recorded'}</span>
                          </div>
                          <div className="text-[#817A73]">
                            {visit.visit_type || 'Visit type not recorded'} · Status: {visit.status || 'Not recorded'}
                          </div>
                          <div className="text-[#817A73] mt-1">
                            Encounter: {visit.encounter_id || visit.encounterId || 'ID not available'}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Action CTA to open Consultation Form */}
                <div className="pt-3 border-t border-[#EEE9E3] flex items-center justify-end gap-3">
                  <button
                    onClick={() => initiateCallPatient(activePatient)}
                    className="px-4 py-2.5 rounded-xl border border-[#E7E0D9] text-[#625B54] hover:bg-[#EEE9E3] text-xs font-semibold cursor-pointer"
                  >
                    Recall / Check Presence
                  </button>

                  <Link
                    to={`/consultation/${encodeURIComponent(activePatient.backendEntryId || activePatient.entryId || activePatient.queueEntryId || activePatient.encounterId || activePatient.patientId)}`}
                    className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-sm shadow-md shadow-emerald-600/20 transition active:scale-95 cursor-pointer"
                  >
                    <Stethoscope className="w-4 h-4" />
                    <span>Start Consultation</span>
                  </Link>
                </div>

                {/* Embedded Previous Medical Records & AI Clinical Summary Panel */}
                <div className="pt-2">
                  <PreviousRecordsAndAISummaryPanel
                    patientCode={activePatient.patientId}
                    encounterId={activePatient.encounterId || activePatient.encounter_id || activePatient.encounterID}
                    patientData={activePatient}
                    canVerify={true}
                  />
                </div>
              </div>
            )}
          </div>
        </div>


        {/* Right 1 Col: Upcoming Patients in Queue Peek */}
        <div className="lg:col-span-1 space-y-6">
          <div className="bg-white rounded-3xl p-6 border border-[#E7E0D9]/80 shadow-xs">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h4 className="text-sm font-bold text-[#292725]">
                  Waiting Queue Peek
                </h4>
                <p className="text-xs text-[#A39B93]">Next patients in line</p>
              </div>
              <span className="text-xs font-mono font-bold px-2 py-0.5 rounded-full bg-[#F5E8E0] text-[#B86F51]">
                {sortedQueue.length} Waiting
              </span>
            </div>

            {sortedQueue.length === 0 ? (
              <p className="text-xs text-center text-[#A39B93] py-8">
                No patients currently waiting.
              </p>
            ) : (
              <div className="space-y-2.5">
                {sortedQueue.slice(0, 4).map((p, i) => (
                  <div
                    key={p.backendEntryId || p.entryId || p.queueEntryId || p.encounterId || p.patientId}
                    className="p-3 rounded-xl bg-[#F6F3EF] hover:bg-[#F5E8E0]/50 border border-[#EEE9E3] transition flex items-center justify-between gap-2 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="font-mono text-[10px] text-[#A39B93] font-bold">
                          #{i + 1}
                        </span>
                        <strong className="text-[#292725] truncate block">
                          {p.patientName}
                        </strong>
                      </div>
                      <div className="text-[11px] text-[#A39B93] flex items-center gap-2 mt-0.5">
                        <span>{p.patientId}</span>
                        <span>•</span>
                        <span>{calculateWaitingTime(p.queueEntryTime)}</span>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <SeverityBadge severity={p.severity} size="sm" />
                      <button
                        onClick={() => initiateCallPatient(p)}
                        className="px-2.5 py-1 rounded-lg bg-[#C98263] text-white font-semibold text-[11px] hover:bg-[#B86F51] transition cursor-pointer"
                      >
                        Call
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="mt-4 pt-3 border-t border-[#EEE9E3] text-center">
              <Link
                to="/priority-queue"
                className="text-xs font-semibold text-[#C98263] hover:text-[#B86F51]"
              >
                View Full Queue →
              </Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
