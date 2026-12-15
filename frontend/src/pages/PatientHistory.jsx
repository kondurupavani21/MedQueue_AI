
import React, { useEffect, useMemo, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import api from '../services/api';
import {
  History,
  Calendar,
  Search,
  User,
  Phone,
  FileText,
  Stethoscope,
  Clock,
  Sparkles,
} from 'lucide-react';

function unwrapList(response) {
  if (Array.isArray(response)) return response;
  if (Array.isArray(response?.value)) return response.value;
  if (Array.isArray(response?.items)) return response.items;
  if (Array.isArray(response?.patients)) return response.patients;
  if (Array.isArray(response?.encounters)) return response.encounters;
  return [];
}

function formatDate(value) {
  if (!value) return 'Date not recorded';

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;

  return date.toLocaleDateString('en-IN', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

function formatTime(value) {
  if (!value) return '';

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';

  return date.toLocaleTimeString('en-IN', {
    hour: '2-digit',
    minute: '2-digit',
  });
}

function displayValue(value, suffix = '') {
  if (value === null || value === undefined || value === '') {
    return 'Not recorded';
  }
  return `${value}${suffix}`;
}

function mapEncounter(encounter) {
  const vitals = encounter?.vitals || {};

  const systolic = vitals.systolic_bp;
  const diastolic = vitals.diastolic_bp;

  const bloodPressure =
    systolic != null && diastolic != null
      ? `${systolic}/${diastolic}`
      : 'Not recorded';

  const symptoms = Array.isArray(encounter?.symptoms)
    ? encounter.symptoms.filter(Boolean)
    : [];

  return {
    visitId: encounter.encounter_id,
    encounterId: encounter.encounter_id,
    visitDate: formatDate(
      encounter.arrival_time || encounter.created_at
    ),
    visitTime: formatTime(
      encounter.arrival_time || encounter.created_at
    ),
    status: encounter.status,
    chiefComplaint: encounter.chief_complaint || 'Not recorded',
    symptoms,
    heartRate: displayValue(vitals.heart_rate),
    spo2: displayValue(vitals.spo2),
    bloodPressure,
    temperature: displayValue(vitals.temperature),
    respiratoryRate: displayValue(vitals.respiratory_rate),
    bloodSugar: displayValue(vitals.blood_sugar),
    painScore: displayValue(vitals.pain_score),
    missingnessIndicators: encounter.missingness_indicators || {},
    diagnosis: encounter.diagnosis || null,
    prescription: encounter.prescription || [],
    doctorNotes: encounter.doctor_notes || null,
    isEmergency: Boolean(encounter.is_emergency),
    escalationLevel: encounter.escalation_level || 'STANDARD',
    escalationReasons: encounter.escalation_reasons || [],
    actionRequired: encounter.action_required || null,
  };
}

function mapBackendPatient(patient) {
  return {
    patientId: patient.patient_code,
    patientName: patient.full_name,
    age: patient.age,
    gender: patient.gender,
    phoneNumber: patient.contact,
    totalEncounters: patient.total_encounters || 0,
    patientType: 'Existing Patient',
    backendPatient: true,
  };
}

export default function PatientHistory() {
  const { id } = useParams();
  const { patients: localPatients = [] } = useApp();

  const [search, setSearch] = useState('');
  const [backendPatients, setBackendPatients] = useState([]);
  const [selectedPatientId, setSelectedPatientId] = useState(id || null);
  const [selectedPatient, setSelectedPatient] = useState(null);
  const [visits, setVisits] = useState([]);
  const [loadingPatients, setLoadingPatients] = useState(true);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [error, setError] = useState('');

  // Search the backend patient directory.
  useEffect(() => {
    let cancelled = false;

    const timer = setTimeout(async () => {
      setLoadingPatients(true);
      setError('');

      try {
        const response = await api.searchPatients(search.trim());
        const records = unwrapList(response).map(mapBackendPatient);

        if (!cancelled) {
          setBackendPatients(records);
        }
      } catch (err) {
        console.error('Backend patient search failed:', err);

        if (!cancelled) {
          setBackendPatients([]);
          setError(
            'Could not retrieve patients from the backend. Local records are still available.'
          );
        }
      } finally {
        if (!cancelled) setLoadingPatients(false);
      }
    }, 250);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [search]);

  // Combine backend patients with local-only profiles.
  // Backend patient identity takes precedence for matching patient codes.
  const directoryPatients = useMemo(() => {
    const merged = new Map();

    backendPatients.forEach((patient) => {
      merged.set(String(patient.patientId), patient);
    });

    localPatients.forEach((patient) => {
      const patientId = String(patient.patientId || '');
      if (!patientId) return;

      if (!merged.has(patientId)) {
        merged.set(patientId, {
          ...patient,
          backendPatient: false,
        });
      }
    });

    const query = search.trim().toLowerCase();

    return Array.from(merged.values()).filter((patient) => {
      if (!query) return true;

      return (
        String(patient.patientName || '').toLowerCase().includes(query) ||
        String(patient.patientId || '').toLowerCase().includes(query) ||
        String(patient.phoneNumber || '').toLowerCase().includes(query)
      );
    });
  }, [backendPatients, localPatients, search]);

  // Keep the selected patient aligned with the directory.
  useEffect(() => {
    if (id) {
      setSelectedPatientId(id);
      return;
    }

    if (directoryPatients.length === 0) {
      setSelectedPatientId(null);
      return;
    }

    const selectedStillVisible = directoryPatients.some(
      (patient) => patient.patientId === selectedPatientId
    );

    if (!selectedPatientId || !selectedStillVisible) {
      setSelectedPatientId(directoryPatients[0].patientId);
    }
  }, [id, directoryPatients, selectedPatientId]);

  // Fetch the selected patient's canonical profile and all encounter records.
  useEffect(() => {
    if (!selectedPatientId) {
      setSelectedPatient(null);
      setVisits([]);
      return;
    }

    let cancelled = false;

    async function loadPatientHistory() {
      setLoadingHistory(true);

      try {
        const [profileResponse, encountersResponse] = await Promise.all([
          api.getPatient(selectedPatientId),
          api.getPatientEncounters(selectedPatientId),
        ]);

        if (cancelled) return;

        const localProfile = localPatients.find(
          (patient) =>
            String(patient.patientId) === String(selectedPatientId)
        );

        const profile = {
          ...localProfile,
          ...mapBackendPatient(profileResponse),
          patientId: profileResponse.patient_code,
          patientName: profileResponse.full_name,
          age: profileResponse.age,
          gender: profileResponse.gender,
          phoneNumber: profileResponse.contact,
          patientType: 'Existing Patient',
        };

        const encounterRecords = unwrapList(encountersResponse)
          .map(mapEncounter)
          .sort((a, b) => {
            const dateA = new Date(a.visitDate).getTime();
            const dateB = new Date(b.visitDate).getTime();
            return dateB - dateA;
          });

        setSelectedPatient(profile);
        setVisits(encounterRecords);
      } catch (err) {
        console.error('Could not load patient history:', err);

        if (!cancelled) {
          // Preserve local data if backend history cannot be retrieved.
          const localProfile = localPatients.find(
            (patient) =>
              String(patient.patientId) === String(selectedPatientId)
          );

          setSelectedPatient(localProfile || null);
          setVisits(
            (localProfile?.visits || []).map((visit) => ({
              ...visit,
              chiefComplaint: visit.chiefComplaint || 'Not recorded',
            }))
          );
          setError(
            'Backend history could not be loaded. Displaying available local records instead.'
          );
        }
      } finally {
        if (!cancelled) setLoadingHistory(false);
      }
    }

    loadPatientHistory();

    return () => {
      cancelled = true;
    };
  }, [selectedPatientId, localPatients]);

  const latestVisit = visits[0] || null;

  const currentSymptoms = latestVisit
    ? [
        ...(latestVisit.symptoms || []),
        ...(latestVisit.chiefComplaint &&
        latestVisit.chiefComplaint !== 'Not recorded'
          ? [latestVisit.chiefComplaint]
          : []),
      ].filter(Boolean)
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-[#292725] tracking-tight">
            Patient Longitudinal History
          </h2>
          <p className="text-xs text-[#817A73] mt-1">
            Patient profiles and encounter records retrieved from the backend.
          </p>
        </div>

        <Link
          to="/patients/register"
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#C98263] hover:bg-[#B86F51] text-white text-xs font-semibold shadow-xs transition self-start"
        >
          Register New Visit
        </Link>
      </div>

      {error && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Patient directory */}
        <div className="lg:col-span-4">
          <div className="bg-white rounded-2xl p-4 border border-[#E7E0D9] shadow-xs">
            <div className="relative mb-3">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-[#A39B93]" />
              <input
                type="text"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Filter by name, ID, phone..."
                className="w-full pl-9 pr-3 py-2 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263]"
              />
            </div>

            {loadingPatients && (
              <p className="text-xs text-[#A39B93] text-center py-4">
                Searching patient records...
              </p>
            )}

            <div className="max-h-[550px] overflow-y-auto space-y-1.5">
              {!loadingPatients && directoryPatients.length === 0 ? (
                <p className="text-xs text-center text-[#A39B93] py-6">
                  No matching patients found.
                </p>
              ) : (
                directoryPatients.map((patient) => (
                  <button
                    key={patient.patientId}
                    onClick={() => setSelectedPatientId(patient.patientId)}
                    className={`w-full text-left p-3 rounded-xl border transition ${
                      patient.patientId === selectedPatientId
                        ? 'bg-[#F5E8E0] border-[#E8D2C4] text-[#704631]'
                        : 'border-transparent hover:bg-[#F6F3EF] text-[#625B54]'
                    }`}
                  >
                    <p className="font-bold text-xs truncate">
                      {patient.patientName}
                    </p>
                    <div className="text-[11px] text-[#A39B93] font-mono mt-1">
                      {patient.patientId}
                    </div>
                    <div className="text-[11px] text-[#817A73] mt-1">
                      {patient.totalEncounters ?? patient.visits?.length ?? 0}{' '}
                      recorded visits
                    </div>
                  </button>
                ))
              )}
            </div>
          </div>
        </div>

        {/* Selected patient and timeline */}
        <div className="lg:col-span-8 space-y-6">
          {!selectedPatientId ? (
            <div className="bg-white rounded-3xl p-8 border border-[#E7E0D9] text-center">
              <User className="w-8 h-8 mx-auto text-[#D9D1C9] mb-2" />
              <p className="text-sm text-[#817A73]">
                Search for a patient or select one from the directory.
              </p>
            </div>
          ) : loadingHistory ? (
            <div className="bg-white rounded-3xl p-8 border border-[#E7E0D9] text-center">
              <p className="text-sm text-[#817A73]">
                Loading patient profile and encounter history...
              </p>
            </div>
          ) : selectedPatient ? (
            <>
              <div className="bg-white rounded-3xl p-6 border border-[#E7E0D9] shadow-xs">
                <div className="pb-4 border-b border-[#EEE9E3]">
                  <div className="flex flex-wrap items-center gap-2 mb-2">
                    <span className="font-mono text-xs font-bold bg-[#F5E8E0] text-[#B86F51] px-2 py-1 rounded">
                      {selectedPatient.patientId}
                    </span>
                    <span className="text-xs rounded-full px-2 py-1 bg-[#F5E8E0] text-[#B86F51]">
                      Backend patient record
                    </span>
                  </div>

                  <h3 className="text-xl font-bold text-[#292725]">
                    {selectedPatient.patientName}
                  </h3>

                  <p className="text-xs text-[#817A73] mt-1">
                    {displayValue(selectedPatient.age)} years ·{' '}
                    {selectedPatient.gender || 'Gender not recorded'} · Contact:{' '}
                    {selectedPatient.phoneNumber || 'Not recorded'}
                  </p>
                </div>

                <div className="pt-4 space-y-3">
                  <h4 className="text-[11px] font-bold uppercase tracking-wider text-[#A39B93]">
                    Latest Visit Snapshot
                  </h4>

                  {latestVisit ? (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                      <div className="rounded-xl bg-[#F6F3EF] p-3">
                        <span className="text-[#A39B93] block mb-1">
                          Chief Complaint
                        </span>
                        <strong className="text-[#292725]">
                          {latestVisit.chiefComplaint}
                        </strong>
                      </div>
                      <div className="rounded-xl bg-[#F6F3EF] p-3">
                        <span className="text-[#A39B93] block mb-1">
                          Encounter Status
                        </span>
                        <strong className="text-[#292725]">
                          {latestVisit.status || 'Not recorded'}
                        </strong>
                      </div>
                    </div>
                  ) : (
                    <p className="text-xs text-[#A39B93]">
                      No encounter records are available for this patient.
                    </p>
                  )}
                </div>
              </div>

              <div className="bg-white rounded-3xl p-6 sm:p-8 border border-[#E7E0D9] shadow-xs space-y-6">
                <div className="flex items-center gap-2 pb-3 border-b border-[#EEE9E3]">
                  <History className="w-5 h-5 text-[#C98263]" />
                  <h4 className="text-base font-bold text-[#292725]">
                    Previous Visits Timeline
                  </h4>
                  <span className="ml-auto text-xs text-[#A39B93]">
                    {visits.length} encounter(s)
                  </span>
                </div>

                {visits.length === 0 ? (
                  <p className="text-xs text-[#A39B93] text-center py-6">
                    No previous visits found.
                  </p>
                ) : (
                  <div className="relative pl-6 space-y-6 border-l-2 border-[#F5E8E0] ml-2">
                    {visits.map((visit, index) => (
                      <div
                        key={visit.encounterId || visit.visitId || index}
                        className="relative"
                      >
                        <div className="absolute -left-[31px] top-1.5 w-4 h-4 rounded-full bg-[#C98263] border-4 border-white" />

                        <div className="bg-[#F6F3EF] rounded-2xl p-5 border border-[#E7E0D9] space-y-3">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div>
                              <span className="font-bold text-[#292725] text-sm">
                                Visit #{visits.length - index}
                              </span>
                              <p className="text-xs text-[#A39B93] mt-1">
                                <Calendar className="w-3 h-3 inline mr-1" />
                                {visit.visitDate} {visit.visitTime}
                              </p>
                            </div>

                            <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-[#F5E8E0] text-[#85543E]">
                              {visit.status || 'Status not recorded'}
                            </span>
                          </div>

                          <div className="text-xs text-[#625B54] space-y-1">
                            <p>
                              <strong>Chief Complaint:</strong>{' '}
                              {visit.chiefComplaint}
                            </p>
                            <p>
                              <strong>Reported Symptoms:</strong>{' '}
                              {visit.symptoms?.length
                                ? visit.symptoms.join(', ')
                                : 'None recorded'}
                            </p>
                          </div>

                          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
                            <div className="bg-white rounded-lg p-2">
                              <span className="text-[#A39B93] block">Heart Rate</span>
                              <strong>{visit.heartRate} bpm</strong>
                            </div>
                            <div className="bg-white rounded-lg p-2">
                              <span className="text-[#A39B93] block">SpO2</span>
                              <strong>{visit.spo2}%</strong>
                            </div>
                            <div className="bg-white rounded-lg p-2">
                              <span className="text-[#A39B93] block">Blood Pressure</span>
                              <strong>{visit.bloodPressure}</strong>
                            </div>
                            <div className="bg-white rounded-lg p-2">
                              <span className="text-[#A39B93] block">Temperature</span>
                              <strong>{visit.temperature}</strong>
                            </div>
                            <div className="bg-white rounded-lg p-2">
                              <span className="text-[#A39B93] block">Respiratory Rate</span>
                              <strong>{visit.respiratoryRate}</strong>
                            </div>
                            <div className="bg-white rounded-lg p-2">
                              <span className="text-[#A39B93] block">Blood Sugar</span>
                              <strong>{visit.bloodSugar}</strong>
                            </div>
                          </div>

                          {visit.isEmergency && (
                            <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
                              <strong>Emergency escalation:</strong>{' '}
                              {visit.escalationLevel}
                              {visit.escalationReasons?.length > 0 && (
                                <ul className="list-disc pl-5 mt-1">
                                  {visit.escalationReasons.map((reason, i) => (
                                    <li key={i}>{reason}</li>
                                  ))}
                                </ul>
                              )}
                              {visit.actionRequired && (
                                <p className="mt-2">{visit.actionRequired}</p>
                              )}
                            </div>
                          )}

                          {visit.diagnosis && (
                            <div className="p-3 rounded-xl bg-[#F5E8E0] border border-[#F5E8E0] text-xs">
                              <strong className="text-[#704631] block mb-1">
                                Clinical Diagnosis
                              </strong>
                              <p className="text-[#85543E]">{visit.diagnosis}</p>
                            </div>
                          )}

                          {visit.prescription?.length > 0 && (
                            <div className="text-xs">
                              <strong className="block text-[#625B54] mb-2">
                                Prescribed Medications
                              </strong>
                              {visit.prescription.map((rx, rxIndex) => (
                                <div
                                  key={rxIndex}
                                  className="bg-white p-2 rounded-lg border border-[#E7E0D9] mb-1"
                                >
                                  {rx.medicine || 'Medicine not specified'} —{' '}
                                  {rx.dosage || 'Dosage not recorded'} —{' '}
                                  {rx.frequency || 'Frequency not recorded'}
                                </div>
                              ))}
                            </div>
                          )}

                          {visit.doctorNotes && (
                            <p className="text-xs text-[#817A73]">
                              <strong>Doctor Notes:</strong> {visit.doctorNotes}
                            </p>
                          )}

                          <p className="text-[10px] text-[#A39B93] font-mono">
                            Encounter ID: {visit.encounterId}
                          </p>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          ) : (
            <div className="bg-white rounded-3xl p-8 border border-[#E7E0D9] text-center">
              <p className="text-sm text-[#817A73]">
                Patient profile could not be loaded.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
