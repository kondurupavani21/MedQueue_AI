import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Sparkles,
  FileText,
  Stethoscope,
  HeartPulse,
  Activity,
  History,
  AlertTriangle,
  ShieldAlert,
  ShieldCheck,
  CheckCircle2,
  Clock,
  RotateCcw,
  Check,
  X,
  Eye,
  Download,
  AlertCircle,
  Building2,
  User,
  Pill,
  ExternalLink,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import api from '../../services/api';
import MedicalDocumentUpload from './MedicalDocumentUpload';

export default function PreviousRecordsAndAISummaryPanel({
  patientCode,
  encounterId = null,
  patientData = {},
  canVerify = true,
  onSummaryUpdated = null,
  onUseDiagnosis = null,
}) {
  const [activeTab, setActiveTab] = useState('summary'); // 'summary', 'documents', 'consultations'

  // Summary State
  const [summary, setSummary] = useState(null);
  const [isLoadingSummary, setIsLoadingSummary] = useState(false);
  const [summaryError, setSummaryError] = useState('');
  const [reviewStatus, setReviewStatus] = useState('PENDING_REVIEW');
  const [doctorNotes, setDoctorNotes] = useState('');
  const [isReviewing, setIsReviewing] = useState(false);
  const [isRegenerating, setIsRegenerating] = useState(false);

  // Previous Consultations State
  const [previousConsultations, setPreviousConsultations] = useState([]);
  const [isLoadingConsultations, setIsLoadingConsultations] = useState(false);
  const [previousConsultationsError, setPreviousConsultationsError] = useState('');
  const [previousHospitalEncounters, setPreviousHospitalEncounters] = useState([]);
  const [isLoadingHospitalEncounters, setIsLoadingHospitalEncounters] = useState(false);
  const [hospitalEncountersError, setHospitalEncountersError] = useState('');

  // Verified longitudinal history is fetched directly, independently of AI summary generation.
  const [verifiedHistory, setVerifiedHistory] = useState(null);
  const [isLoadingVerifiedHistory, setIsLoadingVerifiedHistory] = useState(false);
  const [verifiedHistoryError, setVerifiedHistoryError] = useState('');

  const encId = encounterId || patientData?.encounter_id || patientData?.encounterId || null;
  const activeVisitDate = patientData?.arrival_time || patientData?.created_at || null;
  const loadGeneration = useRef(0);

  // All loaders are generation-guarded: responses from a previous patient/visit
  // are ignored after the active identity changes or the component unmounts.
  const isCurrentLoad = useCallback((generation) => generation === loadGeneration.current, []);

  const loadSummary = useCallback(async (generation = loadGeneration.current) => {
    if (!encId) {
      if (isCurrentLoad(generation)) {
        setSummary(null);
        setSummaryError('No encounter ID is available for this visit.');
        setIsLoadingSummary(false);
      }
      return;
    }
    if (isCurrentLoad(generation)) {
      setIsLoadingSummary(true);
      setSummaryError('');
    }
    try {
      const res = await api.getClinicalSummary(encId);
      if (!isCurrentLoad(generation)) return;
      setSummary(res || null);
      setReviewStatus(res?.doctor_review_status || 'PENDING_REVIEW');
      setDoctorNotes(res?.doctor_notes || '');
      setSummaryError('');
    } catch (err) {
      if (!isCurrentLoad(generation)) return;
      setSummary(null);
      setSummaryError(err?.message || 'No saved clinical summary is available yet.');
    } finally {
      if (isCurrentLoad(generation)) setIsLoadingSummary(false);
    }
  }, [encId]);

  const loadPreviousConsultations = useCallback(async (generation = loadGeneration.current) => {
    if (!patientCode) {
      if (isCurrentLoad(generation)) {
        setPreviousConsultations([]);
        setPreviousConsultationsError('Patient ID is unavailable; external records were not queried.');
        setIsLoadingConsultations(false);
      }
      return;
    }
    if (isCurrentLoad(generation)) {
      setIsLoadingConsultations(true);
      setPreviousConsultationsError('');
    }
    try {
      const res = await api.getPatientPreviousConsultations(patientCode);
      if (!isCurrentLoad(generation)) return;
      setPreviousConsultations(Array.isArray(res) ? res : []);
    } catch (err) {
      if (!isCurrentLoad(generation)) return;
      setPreviousConsultations([]);
      setPreviousConsultationsError(err?.message || 'External consultation history could not be retrieved.');
    } finally {
      if (isCurrentLoad(generation)) setIsLoadingConsultations(false);
    }
  }, [patientCode]);

  const loadPreviousHospitalEncounters = useCallback(async (generation = loadGeneration.current) => {
    if (!patientCode || !encId) {
      if (isCurrentLoad(generation)) {
        setPreviousHospitalEncounters([]);
        setHospitalEncountersError(!patientCode
          ? 'Patient ID is unavailable; visit history was not queried.'
          : 'Active encounter ID is unavailable; prior-visit filtering cannot be performed.');
        setIsLoadingHospitalEncounters(false);
      }
      return;
    }
    if (isCurrentLoad(generation)) {
      setIsLoadingHospitalEncounters(true);
      setHospitalEncountersError('');
    }
    try {
      const res = await api.getPatientEncounters(patientCode);
      if (!isCurrentLoad(generation)) return;
      const records = Array.isArray(res) ? res : [];
      const activeEncounter = records.find((item) => item?.encounter_id === encId);
      const activeDate = activeEncounter?.arrival_time || activeVisitDate;
      const activeMs = activeDate ? Date.parse(activeDate) : NaN;
      const prior = records.filter((item) => {
        if (!item?.encounter_id || item.encounter_id === encId) return false;
        const recordDate = item.arrival_time || item.created_at;
        const recordMs = recordDate ? Date.parse(recordDate) : NaN;
        // Unknown dates are excluded conservatively; later visits must not appear
        // as history while an earlier encounter is being reviewed.
        return Number.isFinite(activeMs) && Number.isFinite(recordMs) && recordMs < activeMs;
      });
      setPreviousHospitalEncounters(prior);
    } catch (err) {
      if (!isCurrentLoad(generation)) return;
      setPreviousHospitalEncounters([]);
      setHospitalEncountersError(err?.message || 'In-hospital encounter history could not be retrieved.');
    } finally {
      if (isCurrentLoad(generation)) setIsLoadingHospitalEncounters(false);
    }
  }, [patientCode, encId, activeVisitDate]);

  const loadVerifiedHistory = useCallback(async (generation = loadGeneration.current) => {
    if (!patientCode) {
      if (isCurrentLoad(generation)) {
        setVerifiedHistory(null);
        setVerifiedHistoryError('Patient ID is unavailable; verified history was not queried.');
        setIsLoadingVerifiedHistory(false);
      }
      return;
    }
    if (isCurrentLoad(generation)) {
      setIsLoadingVerifiedHistory(true);
      setVerifiedHistoryError('');
    }
    try {
      const res = await api.getPatientHistory(patientCode);
      if (!isCurrentLoad(generation)) return;
      setVerifiedHistory(res || null);
    } catch (err) {
      if (!isCurrentLoad(generation)) return;
      setVerifiedHistory(null);
      setVerifiedHistoryError(err?.message || 'Verified medical history could not be retrieved.');
    } finally {
      if (isCurrentLoad(generation)) setIsLoadingVerifiedHistory(false);
    }
  }, [patientCode]);

  useEffect(() => {
    const generation = ++loadGeneration.current;
    loadSummary(generation);
    loadPreviousConsultations(generation);
    loadPreviousHospitalEncounters(generation);
    loadVerifiedHistory(generation);
    return () => {
      if (loadGeneration.current === generation) loadGeneration.current += 1;
    };
  }, [loadSummary, loadPreviousConsultations, loadPreviousHospitalEncounters, loadVerifiedHistory]);

  // Generate / regenerate the summary through the backend only.
  const handleGenerateSummary = async () => {
    if (!encId) {
      setSummaryError('Cannot generate a clinical summary because the encounter ID is missing.');
      return;
    }

    const generation = loadGeneration.current;
    setIsRegenerating(true);
    setSummaryError('');
    try {
      const res = await api.generateClinicalSummary(encId);
      if (!isCurrentLoad(generation)) return;
      setSummary(res || null);
      setReviewStatus(res?.doctor_review_status || 'PENDING_REVIEW');
      setDoctorNotes(res?.doctor_notes || '');
      if (onSummaryUpdated && res) onSummaryUpdated(res);
    } catch (err) {
      if (isCurrentLoad(generation)) {
        setSummaryError(err?.message || 'Clinical summary generation failed.');
      }
    } finally {
      if (isCurrentLoad(generation)) setIsRegenerating(false);
    }
  };

  // Persist the clinician's review before changing the displayed review status.
  const handleReview = async (newStatus) => {
    if (!encId || !summary) {
      setSummaryError('Cannot submit a review until a saved clinical summary is loaded.');
      return;
    }
    if (!canVerify) {
      setSummaryError('Your current access does not permit clinical summary review.');
      return;
    }

    const generation = loadGeneration.current;
    setIsReviewing(true);
    setSummaryError('');
    try {
      const res = await api.reviewClinicalSummary(encId, newStatus, doctorNotes);
      if (!isCurrentLoad(generation)) return;
      setSummary(res || { ...summary, doctor_review_status: newStatus, doctor_notes: doctorNotes });
      setReviewStatus(res?.doctor_review_status || newStatus);
      setDoctorNotes(res?.doctor_notes ?? doctorNotes);
      if (onSummaryUpdated && res) onSummaryUpdated(res);
    } catch (err) {
      if (isCurrentLoad(generation)) {
        setSummaryError(err?.message || 'The clinical summary review could not be saved.');
      }
    } finally {
      if (isCurrentLoad(generation)) setIsReviewing(false);
    }
  };

  return (
    <div className="bg-white rounded-3xl border border-[#E7E0D9]/90 shadow-xs overflow-hidden space-y-0">
      {/* Panel Header */}
      <div className="p-6 bg-gradient-to-r from-[#292725] via-indigo-950 to-[#292725] text-white flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-12 h-12 rounded-2xl bg-[#C98263]/20 border border-[#C98263]/30 flex items-center justify-center text-[#D9B39E] shrink-0">
            <Sparkles className="w-6 h-6 animate-pulse" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-base font-extrabold text-white tracking-tight">
                Previous Medical Records & AI Clinical Summary
              </h3>
              <span className="px-2 py-0.5 rounded-full bg-[#F5E8E0]/20 text-[#D9B39E] border border-[#F5E8E0]/40 text-[10px] font-bold uppercase tracking-wider">
                Decision Support
              </span>
            </div>
            <p className="text-xs text-[#A39B93] mt-0.5">
              Multi-source synthesis of patient-reported consultations, OCR records, current intake, and evidence citations.
            </p>
          </div>
        </div>

        {/* Tab Switcher */}
        <div className="flex items-center gap-1.5 bg-slate-950/60 p-1 rounded-xl border border-[#292725] self-start">
          <button
            type="button"
            onClick={() => setActiveTab('summary')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition cursor-pointer flex items-center gap-1.5 ${
              activeTab === 'summary'
                ? 'bg-[#C98263] text-white shadow-xs'
                : 'text-[#A39B93] hover:text-white'
            }`}
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>AI Summary</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('documents')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition cursor-pointer flex items-center gap-1.5 ${
              activeTab === 'documents'
                ? 'bg-[#C98263] text-white shadow-xs'
                : 'text-[#A39B93] hover:text-white'
            }`}
          >
            <FileText className="w-3.5 h-3.5" />
            <span>Documents</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('consultations')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition cursor-pointer flex items-center gap-1.5 ${
              activeTab === 'consultations'
                ? 'bg-[#C98263] text-white shadow-xs'
                : 'text-[#A39B93] hover:text-white'
            }`}
          >
            <Stethoscope className="w-3.5 h-3.5" />
            <span>Past Records ({previousConsultations.length + previousHospitalEncounters.length})</span>
          </button>
        </div>
      </div>

      {/* Panel Content Body */}
      <div className="p-6 space-y-6">
        {summaryError && (
          <div role="alert" className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">
            <div className="flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <p>{summaryError}</p>
            </div>
          </div>
        )}

        {isLoadingSummary && activeTab === 'summary' && (
          <p role="status" className="text-xs text-[#817A73]">
            Loading saved clinical summary…
          </p>
        )}

        {/* TAB 1: AI SUMMARY (7 STRUCTURED CLINICAL SECTIONS) */}
        {activeTab === 'summary' && (
          <div className="space-y-6">
            {/* Verified longitudinal history is displayed independently of AI output. */}
            <section className="rounded-2xl border border-[#E7E0D9] bg-white p-4 space-y-3">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <h4 className="text-sm font-bold text-[#292725]">Verified Patient History</h4>
                  <p className="text-[11px] text-[#817A73]">
                    Clinician-verified records linked to Patient ID {patientCode || 'Unavailable'}.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={loadVerifiedHistory}
                  disabled={isLoadingVerifiedHistory || !patientCode}
                  className="text-xs font-semibold text-[#C98263] hover:text-[#B86F51] disabled:opacity-50"
                >
                  <RotateCcw className={`inline w-3 h-3 mr-1 ${isLoadingVerifiedHistory ? 'animate-spin' : ''}`} />
                  Refresh
                </button>
              </div>

              {isLoadingVerifiedHistory ? (
                <p role="status" className="text-xs text-[#817A73]">Loading verified history…</p>
              ) : verifiedHistoryError ? (
                <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
                  {verifiedHistoryError}
                </p>
              ) : (
                <>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                    <div className="rounded-xl bg-[#F6F3EF] p-3">
                      <strong className="block text-[#625B54] mb-1">Verified Conditions</strong>
                      {(verifiedHistory?.verified_conditions || []).length ? (
                        <ul className="list-disc list-inside space-y-1 text-[#292725]">
                          {verifiedHistory.verified_conditions.map((item, index) => <li key={`condition-${index}`}>{item}</li>)}
                        </ul>
                      ) : <span className="text-[#817A73]">No verified conditions recorded.</span>}
                    </div>
                    <div className="rounded-xl bg-[#F6F3EF] p-3">
                      <strong className="block text-[#625B54] mb-1">Active Verified Medications</strong>
                      {(verifiedHistory?.history_items || []).filter(
                        (item) => item.record_type === 'MEDICATION' && item.status === 'ACTIVE'
                      ).length ? (
                        <ul className="list-disc list-inside space-y-1 text-[#292725]">
                          {verifiedHistory.history_items
                            .filter((item) => item.record_type === 'MEDICATION' && item.status === 'ACTIVE')
                            .map((item) => (
                              <li key={item.history_id}>
                                {item.medication_name || 'Medication not named'}
                                {item.diagnosed_date ? ` · recorded ${item.diagnosed_date}` : ''}
                              </li>
                            ))}
                        </ul>
                      ) : <span className="text-[#817A73]">No active verified medications recorded.</span>}
                    </div>
                    <div className="rounded-xl bg-[#F6F3EF] p-3">
                      <strong className="block text-[#625B54] mb-1">Known Allergies</strong>
                      {(verifiedHistory?.known_allergies || []).length ? (
                        <ul className="list-disc list-inside space-y-1 text-[#292725]">
                          {verifiedHistory.known_allergies.map((item, index) => <li key={`allergy-${index}`}>{item}</li>)}
                        </ul>
                      ) : <span className="text-[#817A73]">No verified allergy entries recorded; confirm directly with the patient.</span>}
                    </div>
                  </div>

                  {(verifiedHistory?.history_items || []).length > 0 && (
                    <details className="rounded-xl border border-[#E7E0D9] p-3">
                      <summary className="cursor-pointer text-xs font-semibold text-[#625B54]">
                        View verified history provenance ({verifiedHistory.history_items.length} records)
                      </summary>
                      <div className="mt-3 space-y-2">
                        {verifiedHistory.history_items.map((item) => (
                          <div key={item.history_id} className="flex flex-wrap justify-between gap-2 border-t border-[#EEE9E3] pt-2 text-[11px]">
                            <span className="text-[#292725]">
                              <strong>{item.condition_name || item.medication_name || item.allergen || item.record_type}</strong>
                              {' · '}{item.record_type} · {item.status}
                            </span>
                            <span className="text-[#817A73]">
                              {item.source_type || 'Source not recorded'}
                              {item.source_document_id ? ` · ${item.source_document_id}` : ''}
                              {item.verified_at ? ` · verified ${String(item.verified_at).slice(0, 10)}` : ''}
                            </span>
                          </div>
                        ))}
                      </div>
                    </details>
                  )}

                  {verifiedHistory?.has_unverified_documents && (
                    <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                      {verifiedHistory.unverified_document_count || 'Some'} document(s) are awaiting clinician verification. Their extracted contents are not included as verified history.
                    </p>
                  )}
                </>
              )}
            </section>
            {/* Staleness Warning Banner */}
            {summary?.is_stale && (
              <div className="p-4 rounded-2xl bg-amber-50 border border-amber-300 flex items-center justify-between gap-3 text-amber-900 animate-in fade-in">
                <div className="flex items-center gap-2.5">
                  <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0" />
                  <div>
                    <strong className="text-xs block">Summary Outdated (Stale Source Records)</strong>
                    <span className="text-[11px] text-amber-800">
                      {summary.stale_reason || 'New documents or previous consultation notes were updated after this summary was generated.'}
                    </span>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={handleGenerateSummary}
                  disabled={isRegenerating || !encId}
                  className="px-3.5 py-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold transition flex items-center gap-1.5 shrink-0 cursor-pointer"
                >
                  <RotateCcw className={`w-3.5 h-3.5 ${isRegenerating ? 'animate-spin' : ''}`} />
                  <span>Regenerate Summary</span>
                </button>
              </div>
            )}

            {/* If no summary generated yet */}
            {!summary ? (
              <div className="text-center py-10 px-4 bg-[#F6F3EF]/70 rounded-2xl border border-dashed border-[#D9D1C9]">
                <Sparkles className="w-10 h-10 text-[#C98263] mx-auto mb-2" />
                <h4 className="text-sm font-bold text-[#292725]">
                  AI Clinical Decision Support Summary
                </h4>
                <p className="text-xs text-[#817A73] max-w-md mx-auto mb-4 mt-1">
                  Synthesize the patient's current symptoms, intake vitals, previous external consultations, and uploaded documents into a grounded 7-domain clinical summary.
                </p>
                <button
                  type="button"
                  onClick={handleGenerateSummary}
                  disabled={isRegenerating || !encId}
                  className="px-5 py-2.5 rounded-xl bg-gradient-to-r from-[#C98263] to-[#C98263] hover:from-[#B86F51] hover:to-[#B86F51] text-white font-bold text-xs shadow-md shadow-blue-500/20 transition cursor-pointer flex items-center gap-2 mx-auto disabled:opacity-50"
                >
                  <Sparkles className="w-4 h-4" />
                  <span>{isRegenerating ? 'Synthesizing EHR Records...' : 'Generate AI Clinical Summary'}</span>
                </button>
              </div>
            ) : (
              <div className="space-y-6">
                {/* Generation & Provider Header Bar */}
                <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[#E7E0D9]">
                  <div className="flex items-center gap-2 text-xs">
                    <span className="font-semibold text-[#817A73]">Engine:</span>
                    <span className="font-mono font-bold text-[#B86F51] bg-[#F5E8E0] px-2 py-0.5 rounded">
                      {summary.provider_used}
                    </span>
                    <span className="text-[#D9D1C9]">•</span>
                    <span className="text-[#817A73]">Mode:</span>
                    <span className="font-bold text-[#625B54]">{summary.generation_mode}</span>
                  </div>

                  <button
                    type="button"
                    onClick={handleGenerateSummary}
                    disabled={isRegenerating || !encId}
                    className="text-xs text-[#C98263] hover:text-[#B86F51] font-semibold flex items-center gap-1 cursor-pointer"
                  >
                    <RotateCcw className={`w-3 h-3 ${isRegenerating ? 'animate-spin' : ''}`} />
                    <span>Regenerate Summary</span>
                  </button>
                </div>

                {/* 7 STRUCTURED CLINICAL SECTIONS */}
                <div className="space-y-4">
                  {/* SECTION A: Current Presentation */}
                  <div className="p-4 rounded-2xl bg-[#F6F3EF] border border-[#E7E0D9] space-y-2">
                    <div className="flex items-center gap-2 text-xs font-bold text-[#292725] pb-1 border-b border-[#E7E0D9]/80">
                      <Activity className="w-4 h-4 text-[#C98263]" />
                      <span>Section A: Current Presentation & Objective Vitals</span>
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs pt-1">
                      <div>
                        <span className="text-[11px] font-semibold text-[#A39B93] block">Presenting Complaint</span>
                        <p className="font-bold text-[#292725]">
                          {summary.section_a_current_presentation?.chief_complaint || summary.chief_complaint_synopsis}
                        </p>
                        <span className="text-[11px] text-[#817A73] block mt-0.5">
                          Duration: {summary.section_a_current_presentation?.symptom_duration || 'Not recorded'}
                        </span>
                      </div>
                      <div>
                        <span className="text-[11px] font-semibold text-[#A39B93] block">Vitals Objective Assessment</span>
                        <p className="text-[#292725] font-medium">
                          {summary.section_a_current_presentation?.vital_signs_summary || summary.vitals_objective_assessment}
                        </p>
                      </div>
                    </div>
                    {summary.section_a_current_presentation?.missing_measurements?.length > 0 && (
                      <div className="text-[11px] text-amber-700 font-semibold pt-1">
                        ⚠️ Important Missing Measurements: {summary.section_a_current_presentation.missing_measurements.join(', ')}
                      </div>
                    )}
                  </div>

                  {/* SECTION B: Previous Consultations */}
                  <div className="p-4 rounded-2xl bg-[#F6F3EF] border border-[#E7E0D9] space-y-2">
                    <div className="flex items-center gap-2 text-xs font-bold text-[#292725] pb-1 border-b border-[#E7E0D9]/80">
                      <Building2 className="w-4 h-4 text-[#C98263]" />
                      <span>Section B: Previous Consultations & Hospital Visits ({summary.section_b_previous_consultations?.length || 0})</span>
                    </div>
                    {(!summary.section_b_previous_consultations || summary.section_b_previous_consultations.length === 0) ? (
                      <p className="text-xs text-[#A39B93] italic pt-1">
                        No previous hospital or external consultation records are available in the generated summary.
                      </p>
                    ) : (
                      <div className="space-y-2 pt-1 text-xs">
                        {summary.section_b_previous_consultations.map((pcon, idx) => (
                          <div key={idx} className="p-3 rounded-xl bg-white border border-[#E7E0D9]/80 space-y-1">
                            <div className="flex flex-wrap items-center justify-between font-bold text-[#292725]">
                              <span>{pcon.facility_or_doctor}</span>
                              <span className="flex items-center gap-2">
                                <span className="px-2 py-0.5 rounded bg-[#F5E8E0] text-[#85543E] text-[9px] font-bold">
                                  {pcon.source_type === 'IN_HOSPITAL_ENCOUNTER' ? 'IN-HOSPITAL' : 'EXTERNAL / REPORTED'}
                                </span>
                                <span className="text-[#A39B93] font-mono text-[11px]">{pcon.consultation_date || 'Date Unspecified'}</span>
                              </span>
                            </div>
                            <div className="text-[#625B54] flex flex-wrap items-center justify-between gap-2">
                              <div>
                                <span>Documented Dx: <strong>{pcon.documented_diagnosis || 'Not specified'}</strong></span> • <span>Rx: {pcon.treatment_recorded}</span>
                              </div>
                              {onUseDiagnosis && pcon.documented_diagnosis && (
                                <button
                                  type="button"
                                  onClick={() => onUseDiagnosis(pcon.documented_diagnosis)}
                                  className="px-2 py-0.5 rounded bg-[#F5E8E0] hover:bg-[#F5E8E0] text-[#B86F51] text-[10px] font-semibold transition cursor-pointer"
                                  title="Copy into primary diagnosis field"
                                >
                                  + Use as Dx
                                </button>
                              )}
                            </div>
                            <div className="flex items-center gap-2 pt-0.5 text-[11px]">
                              <span className="font-semibold text-[#817A73]">Reported Response:</span>
                              <span className={`px-2 py-0.5 rounded font-bold uppercase ${
                                pcon.reported_response === 'IMPROVED'
                                  ? 'bg-emerald-100 text-emerald-800'
                                  : pcon.reported_response === 'WORSENED'
                                  ? 'bg-rose-100 text-rose-800'
                                  : 'bg-amber-100 text-amber-800'
                              }`}>
                                {pcon.reported_response}
                              </span>
                              <span className="text-[#A39B93] font-mono">[{pcon.source_type}]</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* SECTION C: Previous Investigations (Labs & Imaging) */}
                  <div className="p-4 rounded-2xl bg-[#F6F3EF] border border-[#E7E0D9] space-y-2">
                    <div className="flex items-center gap-2 text-xs font-bold text-[#292725] pb-1 border-b border-[#E7E0D9]/80">
                      <FileText className="w-4 h-4 text-[#C98263]" />
                      <span>Section C: Previous Investigations & Imaging ({summary.section_c_previous_investigations?.length || 0})</span>
                    </div>
                    {(!summary.section_c_previous_investigations || summary.section_c_previous_investigations.length === 0) ? (
                      <p className="text-xs text-[#A39B93] italic pt-1">
                        No previous lab reports or imaging studies documented in attached records.
                      </p>
                    ) : (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1 text-xs">
                        {summary.section_c_previous_investigations.map((inv, idx) => (
                          <div key={idx} className={`p-3 rounded-xl border ${inv.is_abnormal ? 'bg-rose-50/50 border-rose-200' : 'bg-white border-[#E7E0D9]'}`}>
                            <div className="flex justify-between items-center mb-1">
                              <strong className="text-[#292725]">{inv.test_name}</strong>
                              {inv.source_document_id && (
                                <span className="font-mono text-[10px] text-[#C98263]">{inv.source_document_id}</span>
                              )}
                            </div>
                            <div className="text-[#625B54] font-bold">
                              Result: {inv.result}
                            </div>
                            {inv.reference_range && (
                              <div className="text-[11px] text-[#A39B93] mt-0.5">
                                Ref Range: {inv.reference_range} {inv.units || ''}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* SECTION D: Relevant Medical History */}
                  <div className="p-4 rounded-2xl bg-[#F6F3EF] border border-[#E7E0D9] space-y-2">
                    <div className="flex items-center gap-2 text-xs font-bold text-[#292725] pb-1 border-b border-[#E7E0D9]/80">
                      <History className="w-4 h-4 text-[#C98263]" />
                      <span>Section D: Relevant Medical History & Medications</span>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs pt-1">
                      <div>
                        <span className="text-[11px] font-semibold text-[#A39B93] block mb-1">Verified Conditions:</span>
                        <ul className="list-disc list-inside space-y-0.5 text-[#625B54] font-medium">
                          {(summary.section_d_relevant_medical_history?.verified_conditions || summary.verified_comorbidities_context || []).map((c, i) => (
                            <li key={i}>{c}</li>
                          ))}
                        </ul>
                      </div>
                      <div>
                        <span className="text-[11px] font-semibold text-[#A39B93] block mb-1">Clinician-Verified Current Medications:</span>
                        <ul className="list-disc list-inside space-y-0.5 text-[#625B54] font-medium">
                          {(summary.section_d_relevant_medical_history?.active_medications || ['No clinician-verified current medications recorded']).map((m, i) => (
                            <li key={i}>{m}</li>
                          ))}
                        </ul>
                        {(summary.section_d_relevant_medical_history?.historical_or_unverified_medication_candidates || []).length > 0 && (
                          <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50/70 p-3">
                            <span className="text-[11px] font-bold text-amber-900 block mb-1">Historical / Unverified Prescription Candidates — Not Current Medication</span>
                            <ul className="list-disc list-inside space-y-1 text-amber-950">
                              {summary.section_d_relevant_medical_history.historical_or_unverified_medication_candidates.map((m, i) => (
                                <li key={`${m.source_document_id || 'doc'}-${i}`}>
                                  <strong>{m.medicine_name}</strong>{m.details ? ` · ${m.details}` : ''}
                                  {' — '}{m.document_date || 'Date unknown'}; {m.verification_status || 'PENDING_REVIEW'}
                                  {m.source_document_id ? `; ${m.source_document_id}` : ''}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* SECTION E: Clinical Timeline */}
                  <div className="p-4 rounded-2xl bg-[#F6F3EF] border border-[#E7E0D9] space-y-2">
                    <div className="flex items-center gap-2 text-xs font-bold text-[#292725] pb-1 border-b border-[#E7E0D9]/80">
                      <Clock className="w-4 h-4 text-amber-600" />
                      <span>Section E: Chronological Clinical Timeline</span>
                    </div>
                    <div className="relative pl-5 space-y-3 border-l-2 border-[#E8D2C4] ml-2 pt-2 text-xs">
                      {(summary.section_e_clinical_timeline || []).map((evt, i) => (
                        <div key={i} className="relative">
                          <div className="absolute -left-[25px] top-1 w-3 h-3 rounded-full bg-[#C98263] border-2 border-white" />
                          <div className="flex items-center gap-2 font-mono text-[11px] text-[#817A73]">
                            <span>{evt.event_date || 'Date Unknown'}</span>
                            <span className="px-1.5 py-0.2 rounded bg-[#E7E0D9] text-[#625B54] font-bold uppercase text-[9px]">
                              {evt.event_type}
                            </span>
                          </div>
                          <p className="text-[#292725] font-semibold mt-0.5">{evt.description}</p>
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* SECTION F: Important Uncertainties & Missing Information */}
                  <div className="p-4 rounded-2xl bg-amber-50/60 border border-amber-200 space-y-2">
                    <div className="flex items-center gap-2 text-xs font-bold text-amber-900 pb-1 border-b border-amber-200">
                      <AlertTriangle className="w-4 h-4 text-amber-600" />
                      <span>Section F: Important Clinical Uncertainties & Missing Information</span>
                    </div>
                    <ul className="list-disc list-inside space-y-1 text-xs text-amber-950 font-medium pt-1">
                      {(summary.section_f_important_uncertainties || []).map((u, i) => (
                        <li key={i}>{u}</li>
                      ))}
                    </ul>
                  </div>

                  {/* SECTION G: Traceable Source References */}
                  <div className="p-4 rounded-2xl bg-[#F6F3EF] border border-[#E7E0D9] space-y-2">
                    <div className="flex items-center gap-2 text-xs font-bold text-[#292725] pb-1 border-b border-[#E7E0D9]/80">
                      <ExternalLink className="w-4 h-4 text-[#C98263]" />
                      <span>Section G: Traceable Source References ({summary.grounded_citations?.length || summary.section_g_source_references?.length || 0})</span>
                    </div>
                    <div className="flex flex-wrap gap-2 pt-1">
                      {(summary.grounded_citations || summary.section_g_source_references || []).map((cite, i) => (
                        <div key={i} className="p-2 rounded-xl bg-white border border-[#E7E0D9] text-[11px] text-[#625B54]">
                          <strong className="block text-[#292725] font-mono">[{cite.source_type}] {cite.source_reference}</strong>
                          <span className="text-[#817A73]">{cite.claim}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>

                {/* DOCTOR REVIEW CHECKPOINT (SECTION 5) */}
                <div className="p-5 rounded-2xl bg-[#F5E8E0]/50 border border-[#E8D2C4] space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <ShieldCheck className="w-4 h-4 text-[#B86F51]" />
                      <h4 className="text-xs font-bold text-indigo-950">
                        Doctor Review & Verification Checkpoint
                      </h4>
                    </div>
                    <span className={`px-2.5 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider ${
                      reviewStatus === 'ACCEPTED'
                        ? 'bg-emerald-100 text-emerald-800 border border-emerald-300'
                        : reviewStatus === 'REJECTED'
                        ? 'bg-rose-100 text-rose-800 border border-rose-300'
                        : 'bg-amber-100 text-amber-800 border border-amber-300'
                    }`}>
                      {reviewStatus}
                    </span>
                  </div>

                  <p className="text-[11px] text-[#625B54]">
                    Clinical Governance Checkpoint: Doctors verify or edit the structured summary before final consultation sign-off.
                  </p>

                  <textarea
                    rows="2"
                    value={doctorNotes}
                    onChange={(e) => setDoctorNotes(e.target.value)}
                    placeholder="Doctor verification notes or corrections to AI summary..."
                    className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] bg-white focus:outline-hidden focus:border-[#C98263]"
                  />

                  <div className="flex justify-end gap-2 pt-1">
                    <button
                      type="button"
                      disabled={isReviewing || !canVerify || !summary}
                      onClick={() => handleReview('REJECTED')}
                      className="px-4 py-2 rounded-xl bg-rose-50 text-rose-700 hover:bg-rose-100 border border-rose-200 text-xs font-semibold cursor-pointer"
                    >
                      Reject Summary
                    </button>
                    <button
                      type="button"
                      disabled={isReviewing || !canVerify || !summary}
                      onClick={() => handleReview('EDITED')}
                      className="px-4 py-2 rounded-xl bg-[#E7E0D9] hover:bg-[#D9D1C9] text-[#292725] text-xs font-semibold cursor-pointer"
                    >
                      Save with Notes
                    </button>
                    <button
                      type="button"
                      disabled={isReviewing || !canVerify || !summary}
                      onClick={() => handleReview('ACCEPTED')}
                      className="px-5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-md shadow-emerald-600/20 cursor-pointer flex items-center gap-1.5"
                    >
                      <Check className="w-4 h-4" />
                      <span>Accept Clinical Summary</span>
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {/* TAB 2: ATTACHED DOCUMENTS & OCR */}
        {activeTab === 'documents' && (
          <MedicalDocumentUpload
            key={patientCode || 'no-patient'}
            patientCode={patientCode}
            encounterId={encId}
            canVerify={canVerify}
            readOnly={false}
            onDocumentUploaded={async () => {
              await Promise.all([loadSummary(), loadPreviousConsultations(), loadPreviousHospitalEncounters()]);
            }}
            onDocumentVerified={async () => {
              await Promise.all([loadSummary(), loadPreviousConsultations(), loadPreviousHospitalEncounters()]);
            }}
          />
        )}

        {/* TAB 3: PAST EXTERNAL CONSULTATIONS LIST */}
        {activeTab === 'consultations' && (
          <div className="space-y-4 text-xs">
            <div className="flex items-center justify-between pb-2 border-b border-[#EEE9E3]">
              <span className="font-bold text-[#292725]">
                External / Patient-Reported Consultations ({previousConsultations.length})
              </span>
              <button
                type="button"
                onClick={loadPreviousConsultations}
                className="text-xs text-[#C98263] hover:text-[#B86F51] font-semibold flex items-center gap-1 cursor-pointer"
              >
                <RotateCcw className="w-3 h-3" />
                <span>Refresh</span>
              </button>
            </div>

            {isLoadingConsultations ? (
              <p role="status" className="text-[#817A73]">Loading external consultation history…</p>
            ) : previousConsultationsError ? (
              <div role="alert" className="p-3 rounded-xl border border-rose-200 bg-rose-50 text-rose-800 text-xs">
                External history unavailable: {previousConsultationsError}
              </div>
            ) : previousConsultations.length === 0 ? (
              <div className="text-center py-8 bg-[#F6F3EF] rounded-xl border border-dashed border-[#E7E0D9] text-[#A39B93]">
                No previous external consultations documented.
              </div>
            ) : (
              <div className="space-y-3">
                {previousConsultations.map((pcon) => (
                  <div key={pcon.consultation_id} className="p-4 rounded-xl bg-[#F6F3EF] border border-[#E7E0D9] space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <strong className="text-[#292725] text-sm">
                          {pcon.facility_name || 'External Medical Facility'}
                        </strong>
                        {pcon.doctor_name && (
                          <span className="text-[#817A73] font-medium">({pcon.doctor_name})</span>
                        )}
                        <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-[#F5E8E0] text-[#85543E]">
                          {pcon.source_provenance || 'PATIENT_REPORTED'}
                        </span>
                      </div>
                      <span className="text-[#A39B93] font-mono text-[11px]">
                        {pcon.consultation_date || 'Date Unknown'}
                      </span>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[#625B54] pt-1">
                      <div>
                        <span className="text-[11px] font-semibold text-[#A39B93] block">Previous Diagnosis:</span>
                        <p className="font-semibold">{pcon.previous_diagnosis || 'Not documented'}</p>
                      </div>
                      <div>
                        <span className="text-[11px] font-semibold text-[#A39B93] block">Treatment & Medicines:</span>
                        <p>{pcon.treatment_prescribed || pcon.medicines_taken?.join(', ') || 'None recorded'}</p>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[#E7E0D9]/70 text-[11px]">
                      <div className="flex items-center gap-2">
                        <span className="text-[#817A73]">Reported Response:</span>
                        <span className={`px-2 py-0.5 rounded font-bold uppercase ${
                          pcon.treatment_response === 'IMPROVED'
                            ? 'bg-emerald-100 text-emerald-800'
                            : pcon.treatment_response === 'WORSENED'
                            ? 'bg-rose-100 text-rose-800'
                            : 'bg-amber-100 text-amber-800'
                        }`}>
                          {pcon.treatment_response}
                        </span>
                      </div>

                      {canVerify && !pcon.is_verified && (
                        <button
                          type="button"
                          onClick={async () => {
                            await api.updatePreviousConsultation(pcon.consultation_id, { is_verified: true });
                            await loadPreviousConsultations();
                          }}
                          className="px-3 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-semibold transition cursor-pointer"
                        >
                          ✓ Confirm Verified
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="pt-4 border-t border-[#EEE9E3] space-y-3">
              <div className="flex items-center justify-between gap-2">
                <span className="font-bold text-[#292725]">
                  Previous MedQueue AI Hospital Visits ({previousHospitalEncounters.length})
                </span>
                <button
                  type="button"
                  onClick={loadPreviousHospitalEncounters}
                  className="text-xs text-[#C98263] hover:text-[#B86F51] font-semibold flex items-center gap-1 cursor-pointer"
                >
                  <RotateCcw className="w-3 h-3" />
                  <span>Refresh</span>
                </button>
              </div>
              {isLoadingHospitalEncounters ? (
                <p role="status" className="text-[#817A73]">Loading in-hospital visit history…</p>
              ) : hospitalEncountersError ? (
                <div role="alert" className="p-3 rounded-xl border border-rose-200 bg-rose-50 text-rose-800 text-xs">
                  In-hospital history unavailable: {hospitalEncountersError}
                </div>
              ) : previousHospitalEncounters.length === 0 ? (
                <div className="text-center py-6 bg-[#F6F3EF] rounded-xl border border-dashed border-[#E7E0D9] text-[#A39B93]">
                  No previous in-hospital visits found for this patient.
                </div>
              ) : (
                <div className="space-y-3">
                  {previousHospitalEncounters.map((visit) => (
                    <div key={visit.encounter_id} className="p-4 rounded-xl bg-[#F6F3EF] border border-[#E7E0D9] space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <strong className="text-[#292725] text-sm">
                          {visit.department || 'Hospital visit'}
                        </strong>
                        <span className="text-[#A39B93] font-mono text-[11px]">
                          {(visit.arrival_time || visit.created_at || '').toString().slice(0, 10) || 'Date Unknown'}
                        </span>
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[#625B54]">
                        <div>
                          <span className="text-[11px] font-semibold text-[#A39B93] block">Chief Complaint</span>
                          <p>{visit.chief_complaint || 'Not recorded'}</p>
                        </div>
                        <div>
                          <span className="text-[11px] font-semibold text-[#A39B93] block">Consultation Diagnosis</span>
                          <p>{visit.consultation?.diagnosis || 'No completed diagnosis recorded'}</p>
                        </div>
                        <div>
                          <span className="text-[11px] font-semibold text-[#A39B93] block">Doctor Notes</span>
                          <p>{visit.consultation?.doctor_notes || 'Not recorded'}</p>
                        </div>
                        <div>
                          <span className="text-[11px] font-semibold text-[#A39B93] block">Visit Status</span>
                          <p className="font-semibold">{visit.status || 'Not recorded'}</p>
                        </div>
                      </div>
                      {Array.isArray(visit.consultation?.prescription) && visit.consultation.prescription.length > 0 && (
                        <div className="pt-2 border-t border-[#E7E0D9]">
                          <span className="text-[11px] font-semibold text-[#A39B93] block">Historical Prescription (not confirmed as current medication)</span>
                          <ul className="list-disc list-inside text-[#625B54]">
                            {visit.consultation.prescription.map((item, index) => (
                              <li key={`${visit.encounter_id}-rx-${index}`}>
                                {[item.medicine || item.medicine_name || item.medication_name || item.name, item.dosage, item.frequency, item.duration].filter(Boolean).join(' · ') || 'Prescription item'}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                      <p className="text-[10px] text-[#A39B93]">Encounter reference: {visit.encounter_id}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
