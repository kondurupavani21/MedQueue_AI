import React, { createContext, useContext, useState, useEffect, useMemo, useCallback } from 'react';
import {
  getPatients,
  savePatients,
  saveOrUpdatePatient,
  getQueue,
  saveQueue,
  addToQueue,
  removeFromQueue,
  getConsultations,
  saveConsultation as persistConsultation,
} from '../utils/storage';
import { getTodayDateString, formatDisplayDate } from '../utils/timeUtils';
import { sortQueue, calculateQueueSeverityCounts } from '../utils/queueUtils';
import { evaluateEmergencyIntake } from '../utils/emergencyScreening';
import api from '../services/api';

const AppContext = createContext(null);

export function AppProvider({ children }) {
  const [patients, setPatients] = useState([]);
  const [queue, setQueue] = useState([]);
  const [consultations, setConsultations] = useState([]);
  // Authoritative statistics retrieved from the FastAPI backend
  const [backendDailyStats, setBackendDailyStats] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [timeTick, setTimeTick] = useState(0); // Forces re-render for live waiting times

  // Patient Calling / Modal state
  const [callModalOpen, setCallModalOpen] = useState(false);
  const [patientInCall, setPatientInCall] = useState(null);
  const [assignedDoctorPatient, setAssignedDoctorPatient] = useState(null);

  // Sync state from storage
  const refreshFromStorage = useCallback(() => {
    setPatients(getPatients());
    setQueue(getQueue());
    setConsultations(getConsultations());
  }, []);

  // Backend queue is authoritative for active visits. Patient profiles and visit
  // history remain untouched; only the active queue projection is reconciled.
  const syncBackendQueue = useCallback(async () => {
    try {
      const response = await api.getQueue();
      const backendItems = Array.isArray(response)
        ? response
        : Array.isArray(response?.items)
          ? response.items
          : Array.isArray(response?.queue)
            ? response.queue
            : null;
      // An unrecognized response is not permission to clear local queue data.
      if (!backendItems) return;

      const activeStatuses = new Set(['WAITING', 'CALLED', 'IN_CONSULTATION']);
      const activeBackendItems = backendItems.filter((item) =>
        item?.entry_id && item?.patient_code &&
        activeStatuses.has(String(item.queue_status || item.status || '').toUpperCase())
      );
      const localQueue = getQueue();
      // Keep a one-time recovery copy before replacing stale active queue rows.
      if (!localStorage.getItem('medqueue_queue_pre_backend_sync_backup')) {
        localStorage.setItem('medqueue_queue_pre_backend_sync_backup', JSON.stringify({
          createdAt: new Date().toISOString(), queue: localQueue,
        }));
      }
      const localPatients = getPatients();
      const reconciledQueue = await Promise.all(activeBackendItems.map(async (item) => {
        const status = String(item.queue_status || item.status).toUpperCase();
        const patientCode = String(item.patient_code);
        const entryId = String(item.entry_id);
        const encounterId = item.encounter_id ? String(item.encounter_id) : null;

        // A queue ID can only match when the patient code also agrees.
        let localItem = localQueue.find((candidate) =>
          String(candidate.patientId || '') === patientCode &&
          (candidate.backendEntryId === entryId || candidate.entryId === entryId || candidate.queueEntryId === entryId)
        );
        if (!localItem && encounterId) {
          localItem = localQueue.find((candidate) =>
            String(candidate.patientId || '') === patientCode && candidate.encounterId === encounterId
          );
        }
        const profile = localPatients.find((candidate) =>
          String(candidate.patientId || '') === patientCode
        );

        // Clinical measurements must come from this queue row's exact encounter.
        // If that lookup fails, keep measurements null rather than reusing another visit.
        let encounter = null;
        let encounterFetchError = false;
        if (encounterId) {
          try {
            const response = await api.getEncounter(encounterId);
            encounter = response?.encounter || response?.data || response || null;
          } catch (error) {
            encounterFetchError = true;
            console.error(`Could not load encounter ${encounterId}:`, error);
          }
        } else {
          encounterFetchError = true;
        }

        const vitals = encounter?.vitals || encounter?.vital_signs || {};
        const numberOrNull = (value) => {
          if (value === null || value === undefined || value === '') return null;
          const parsed = Number(value);
          return Number.isFinite(parsed) ? parsed : null;
        };
        const systolic = numberOrNull(vitals.systolic_bp ?? vitals.systolicBP);
        const diastolic = numberOrNull(vitals.diastolic_bp ?? vitals.diastolicBP);
        const bloodPressure = systolic !== null && diastolic !== null
          ? `${systolic}/${diastolic}`
          : null;

        const priority = Number(item.recommended_priority) || 3;
        const derivedSeverity = item.is_emergency || priority <= 2
          ? 'HIGH' : priority === 3 ? 'MEDIUM' : 'LOW';
        const derivedScore = item.is_emergency || priority === 1
          ? 85 : priority === 2 ? 72 : priority === 3 ? 45 : 25;
        const encounterSymptoms = encounter?.symptoms;
        const symptoms = Array.isArray(encounterSymptoms)
          ? encounterSymptoms
          : (encounter?.chief_complaint ? [encounter.chief_complaint] : []);

        return {
          // Preserve non-clinical local workflow metadata only.
          localQueueId: localItem?.localQueueId,
          clinicianOverride: Boolean(localItem?.clinicianOverride),
          clinicianOverrideReason: localItem?.clinicianOverrideReason,
          assignedRoom: localItem?.assignedRoom,
          calledAt: localItem?.calledAt,
          skippedCount: localItem?.skippedCount || 0,

          patientId: patientCode,
          patientCode,
          encounterId,
          backendEntryId: entryId,
          entryId,
          tokenNumber: item.token_number ?? null,
          patientName: item.patient_name || profile?.patientName || localItem?.patientName || 'Patient',
          age: profile?.age ?? null,
          gender: profile?.gender ?? null,
          phoneNumber: profile?.phoneNumber ?? null,
          patientType: String(encounter?.visit_type || item.visit_type || '').toUpperCase() === 'RETURNING'
            ? 'Existing Patient'
            : String(encounter?.visit_type || item.visit_type || '').toUpperCase() === 'NEW'
              ? 'New Patient'
              : 'Outpatient',

          // Exact-encounter clinical data; absent/unavailable values remain null.
          chiefComplaint: encounter?.chief_complaint || '',
          symptoms,
          temperature: numberOrNull(vitals.temperature),
          heartRate: numberOrNull(vitals.heart_rate ?? vitals.heartRate),
          respiratoryRate: numberOrNull(vitals.respiratory_rate ?? vitals.respiratoryRate),
          bloodPressure,
          systolicBP: systolic,
          diastolicBP: diastolic,
          spo2: numberOrNull(vitals.spo2),
          sugarLevel: numberOrNull(vitals.blood_sugar ?? vitals.bloodSugar),
          painScore: numberOrNull(vitals.pain_score ?? vitals.painScore),
          avpu: encounter?.avpu ?? null,
          mentalStatus: encounter?.mental_status ?? encounter?.mentalStatus ?? null,
          symptomDuration: encounter?.symptom_duration ?? null,
          clinicalDataUnavailable: encounterFetchError,
          encounterStatus: encounter?.status || null,

          priorityScore: localItem?.clinicianOverride
            ? localItem.priorityScore
            : derivedScore,
          severity: localItem?.clinicianOverride
            ? localItem.severity
            : derivedSeverity,
          emergencyRisk: Boolean(item.is_emergency),
          queueEntryTime: item.arrival_time || new Date().toISOString(),
          registrationDate: localItem?.registrationDate || getTodayDateString(),
          registrationTime: localItem?.registrationTime || new Date().toLocaleTimeString('en-US', {
            hour: '2-digit', minute: '2-digit',
          }),
          status: status === 'CALLED' ? 'Called' : status === 'IN_CONSULTATION' ? 'In Consultation' : 'Waiting',
        };
      }));
      saveQueue(reconciledQueue);
      setQueue(reconciledQueue);
    } catch (error) {
      // If the backend is unavailable, leave the existing local queue untouched.
      console.error('Backend queue synchronization failed; local queue retained:', error);
    }
  }, []);
  // Fetch authoritative daily statistics from the backend
const refreshBackendDailyStats = useCallback(async () => {
  try {
    const response = await api.getDailyStats();

    if (!response || typeof response !== 'object') {
      throw new Error('Invalid daily statistics response.');
    }

    setBackendDailyStats(response);
  } catch (error) {
    console.error(
      'Could not refresh backend daily statistics:',
      error
    );

    // Keep the last successful response instead of replacing it with zeros.
  }
}, []);

  useEffect(() => {
  refreshFromStorage();
  syncBackendQueue();
  refreshBackendDailyStats();

    const handleStorageChange = () => {
      refreshFromStorage();
    };

    window.addEventListener('storage', handleStorageChange);
    window.addEventListener('medqueue_storage_change', handleStorageChange);

    // Live waiting-time ticker (updates every 15s) and periodically checks backend queue sync
    const interval = setInterval(() => {
  setTimeTick((t) => t + 1);
  syncBackendQueue();
  refreshBackendDailyStats();
  }, 15000);


    return () => {
      window.removeEventListener('storage', handleStorageChange);
      window.removeEventListener('medqueue_storage_change', handleStorageChange);
      clearInterval(interval);
    };
 }, [
  refreshFromStorage,
  syncBackendQueue,
  refreshBackendDailyStats,
]);
  

  // Toast Notification System
  const addToast = useCallback((message, type = 'success') => {
    const id = `toast_${Date.now()}_${Math.random().toString(36).substr(2, 5)}`;
    setToasts((prev) => [...prev, { id, message, type }]);

    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4500);
  }, []);

  const removeToast = useCallback((id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  // Today's Date in user local timezone
  const todayDateString = useMemo(() => getTodayDateString(), [timeTick]);
  const formattedTodayDate = useMemo(() => formatDisplayDate(new Date()), [timeTick]);

  // Sorted active queue (Highest priority first)
  const sortedQueue = useMemo(() => {
    return sortQueue(queue, 'priority');
  }, [queue, timeTick]);

  // Current Patient (Front of Queue) and Next Patient
  const currentPatient = useMemo(() => {
    return sortedQueue.length > 0 ? sortedQueue[0] : null;
  }, [sortedQueue]);

  const nextPatient = useMemo(() => {
    return sortedQueue.length > 1 ? sortedQueue[1] : null;
  }, [sortedQueue]);

  // Queue Severity Breakdown
  const queueSeverityCounts = useMemo(() => {
    return calculateQueueSeverityCounts(queue);
  }, [queue]);

  // Daily Statistics — backend is authoritative
const dailyStats = useMemo(() => {
  // Retain local calculations as a fallback if the backend
  // has not yet returned a successful response.
  const todayPatients = patients.filter(
    (p) => p.registrationDate === todayDateString
  );

  const waitingToday = queue.filter(
    (q) =>
      q.registrationDate === todayDateString &&
      ['WAITING', 'CALLED', 'IN CONSULTATION'].includes(
        String(q.status || '').toUpperCase()
      )
  );

  const emergencyCount = waitingToday.filter(
    (q) =>
      ['HIGH', 'CRITICAL'].includes(
        String(q.severity).toUpperCase()
      ) ||
      (Number(q.priorityScore) || 0) >= 80
  ).length;

  const todayConsultations = consultations.filter((c) => {
    const cDate =
      c.consultationDate ||
      (c.timestamp ? c.timestamp.split('T')[0] : '');

    return cDate === todayDateString;
  });

  const localStats = {
    total: todayPatients.length,
    waiting: waitingToday.length,
    emergency: emergencyCount,
    consulted: todayConsultations.length,
  };

  if (!backendDailyStats) {
    return {
      ...localStats,
      source: 'LOCAL_FALLBACK',
      displayDate: formattedTodayDate,
      dateString: todayDateString,
    };
  }

  return {
    total: Number(
      backendDailyStats.total_patients_today ?? localStats.total
    ),
    waiting: Number(
      backendDailyStats.waiting_count ?? localStats.waiting
    ),
    emergency: Number(
      backendDailyStats.emergency_count ?? localStats.emergency
    ),
    consulted: Number(
      backendDailyStats.consulted_today_count ?? localStats.consulted
    ),
    source: 'BACKEND',
    displayDate: formattedTodayDate,
    dateString: backendDailyStats.date || todayDateString,
  };
}, [
  patients,
  queue,
  consultations,
  backendDailyStats,
  todayDateString,
  formattedTodayDate,
]);
  
  // Register or Add Visit for Patient
  const registerPatientRecord = useCallback(async (patientData, triageResult) => {
    const registrationTimestamp = new Date().toISOString();
    const registrationDate = getTodayDateString();
    const registrationTime = new Date().toLocaleTimeString('en-US', {
      hour: '2-digit',
      minute: '2-digit',
      hour12: true,
    });

    const toNullableNumber = (value) => {
      if (value === null || value === undefined || String(value).trim() === '') {
        return null;
      }

      const parsed = Number(value);
      return Number.isFinite(parsed) ? parsed : null;
    };

    if (!triageResult) {
      throw new Error('Triage assessment is missing.');
    }

    const bpParts = String(patientData.bloodPressure || '').split('/');
    const sbp =
      toNullableNumber(patientData.systolicBP) ??
      toNullableNumber(bpParts[0]);

    const dbp =
      toNullableNumber(patientData.diastolicBP) ??
      toNullableNumber(bpParts[1]);

    const temperature = toNullableNumber(patientData.temperature);
    const heartRate = toNullableNumber(patientData.heartRate);
    const spo2 = toNullableNumber(patientData.spo2);
    const bloodSugar = toNullableNumber(patientData.sugarLevel);
    const respiratoryRate = toNullableNumber(patientData.respiratoryRate);
    const painScore = toNullableNumber(patientData.painScore);

    const avpu = patientData.avpu || null;
    const mentalStatus = patientData.mentalStatus || null;

    // Independent emergency screening using CURRENT visit data only.
    const screening = evaluateEmergencyIntake(
      {
        spo2,
        systolicBP: sbp,
        diastolicBP: dbp,
        heartRate,
        respiratoryRate,
        temperature,
        bloodSugar,
        avpu,
        mentalStatus,
      },
      patientData.symptoms || [],
      patientData.chiefComplaint ||
        (patientData.symptoms || []).join(', ')
    );

    const isEmergency =
      screening.isEmergency || triageResult.emergencyRisk === 'YES';

    const hasHighPriorityWarning =
      screening.escalationLevel === 'HIGH_PRIORITY';

    const effectiveSeverity =
      isEmergency || hasHighPriorityWarning
        ? 'HIGH'
        : triageResult.severity;

    const isReturning =
      patientData.patientType === 'Existing Patient';

    // Returning patients must use a confirmed existing backend identity.
    let patientCode = patientData.patientId;

    if (isReturning && (!patientCode || !String(patientCode).trim())) {
      throw new Error(
        'Returning patient has no verified patient code. Select an existing patient first.'
      );
    }

    const registrationRequestId = patientData.registrationRequestId;
    if (!registrationRequestId || String(registrationRequestId).length < 8) {
      throw new Error('Registration request ID is missing. Please retry from the registration form.');
    }

    const visitId =
      `V_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;

    const localQueueId =
      `LQ_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;

    // Register only genuinely new patients.
    // Never create a duplicate profile for a returning patient.
    if (!isReturning) {
      const regResp = await api.registerPatient({
        registrationRequestId,
        patientName: patientData.patientName,
        age: patientData.age,
        gender: patientData.gender,
        bloodGroup: patientData.bloodGroup || null,
        phoneNumber: patientData.phoneNumber,
      });

      patientCode = regResp?.patient_code;

      if (!patientCode) {
        throw new Error('Backend did not return a patient code.');
      }
    }

    // Every visit gets its own encounter.
    const encResp = await api.createEncounter({
      request_id: registrationRequestId,
      patient_code: patientCode,
      department: 'General Medicine',
      visit_type: isReturning ? 'RETURNING' : 'NEW',
      chief_complaint:
        patientData.chiefComplaint ||
        (patientData.symptoms || []).join(', ') ||
        'Outpatient Clinical Intake',
      complaint_category: patientData.complaintCategory || 'General',
      symptom_duration: patientData.symptomDuration || 'Unknown',
      symptoms: patientData.symptoms || [],
      avpu,
      mental_status: mentalStatus,
      vitals: {
        temperature,
        heart_rate: heartRate,
        respiratory_rate: respiratoryRate,
        systolic_bp: sbp,
        diastolic_bp: dbp,
        spo2,
        blood_sugar: bloodSugar,
        pain_score: painScore,
      },
    });

    const encounterId = encResp?.encounter_id;

    if (!encounterId) {
      throw new Error('Backend did not return an encounter ID.');
    }

    const initialPriority =
      isEmergency
        ? 1
        : effectiveSeverity === 'HIGH'
          ? 2
          : 3;

    // Enqueue the specific encounter, not merely the patient profile.
    const qResp = await api.enqueuePatient({
      patient_code: patientCode,
      encounter_id: encounterId,
      department: 'General Medicine',
      initial_priority: initialPriority,
    });

    if (!qResp?.entry_id) {
      throw new Error(
        `Encounter ${encounterId} was created, but queue registration failed.`
      );
    }

    const visitRecord = {
      visitId,
      encounterId,
      backendEntryId: qResp.entry_id,
      visitDate: registrationDate,
      visitTime: registrationTime,
      timestamp: registrationTimestamp,
      symptoms: patientData.symptoms || [],
      temperature,
      heartRate,
      bloodPressure: patientData.bloodPressure || null,
      spo2,
      respiratoryRate,
      avpu,
      mentalStatus,
      chiefComplaint: patientData.chiefComplaint || '',
      complaintCategory: patientData.complaintCategory || '',
      symptomDuration: patientData.symptomDuration || '',
      sugarLevel: bloodSugar,
      painScore,
      priorityScore: triageResult.priorityScore,
      severity: effectiveSeverity,
      emergencyRisk: isEmergency,
      escalationLevel: screening.escalationLevel,
      escalationReasons: screening.reasons,
      actionRequired: screening.actionRequired,
      factors: triageResult.factors,
      status: isEmergency ? 'Escalated Emergency' : 'Waiting',
    };

    const fullPatient = {
      ...patientData,
      patientId: patientCode,
      temperature,
      heartRate,
      spo2,
      respiratoryRate,
      sugarLevel: bloodSugar,
      painScore,
      registrationDate,
      registrationTime,
      registrationTimestamp,
      currentPriority: visitRecord.priorityScore,
      currentSeverity: effectiveSeverity,
      emergencyRisk: isEmergency,
      escalationReasons: screening.reasons,
      visits: [...(patientData.visits || []), visitRecord],
    };

    const queueItem = {
      localQueueId,
      patientId: patientCode,
      encounterId,
      backendEntryId: qResp.entry_id,
      entryId: qResp.entry_id,
      tokenNumber: qResp.token_number,
      patientName: fullPatient.patientName,
      age: fullPatient.age,
      gender: fullPatient.gender,
      phoneNumber: fullPatient.phoneNumber,
      patientType: fullPatient.patientType,
      symptoms: fullPatient.symptoms || [],
      chiefComplaint: fullPatient.chiefComplaint || '',
      temperature,
      heartRate,
      bloodPressure: fullPatient.bloodPressure || null,
      spo2,
      respiratoryRate,
      avpu,
      mentalStatus,
      sugarLevel: bloodSugar,
      priorityScore: visitRecord.priorityScore,
      severity: effectiveSeverity,
      emergencyRisk: isEmergency,
      escalationReasons: screening.reasons,
      queueEntryTime: registrationTimestamp,
      registrationDate,
      registrationTime,
      status: isEmergency ? 'Escalated Emergency' : 'Waiting',
      skippedCount: 0,
    };

    // Save locally only after the backend has created the queue entry.
    saveOrUpdatePatient(fullPatient);
    addToQueue(queueItem);
    refreshFromStorage();

    return {
      patient: fullPatient,
      queueItem,
      patientCode,
      encounterId,
      entryId: qResp.entry_id,
    };
  }, [refreshFromStorage]);

  const initiateCallPatient = useCallback(async (patient, roomNumber = 'OPD Room 1') => {
    if (!patient) return;

    // Frontend guard improves usability; backend independently enforces this rule.
   if (patient.emergencyRisk || patient.isEmergency || patient.escalationLevel === 'IMMEDIATE_ESCALATION') {
     addToast(
       patient.actionRequired ||
         'Routine OPD call blocked. Follow the immediate emergency escalation and handover pathway.',
       'error'
     );
     return;
   }

   const queueIdentity =
      patient.backendEntryId ||
      patient.entryId ||
      patient.queueEntryId;

    if (!queueIdentity) {
      addToast(
        'Cannot call this patient: the queue entry ID is missing. Refresh the queue and try again.',
        'error'
      );
      return;
    }

    // Confirm the exact entry exists locally before calling the backend.
    const currentQ = getQueue();
    const targetIndex = currentQ.findIndex((item) =>
      item.backendEntryId === queueIdentity ||
      item.entryId === queueIdentity ||
      item.queueEntryId === queueIdentity
    );

    if (targetIndex === -1) {
      addToast('This queue entry is no longer in the local queue. Refresh the queue.', 'error');
      return;
    }

    // Backend is authoritative: do not announce or mark locally if the call fails.
    let backendResponse;
    try {
      backendResponse = await api.callPatient(queueIdentity, roomNumber);
    } catch (error) {
      console.error('Backend patient call failed:', error);
      addToast(
        error?.message || 'The backend could not call this queue entry. No local queue changes were made.',
        'error'
      );
      return;
    }

    const calledAt = new Date().toISOString();
    const updatedQ = getQueue().map((item) => {
      const isTarget =
        item.backendEntryId === queueIdentity ||
        item.entryId === queueIdentity ||
        item.queueEntryId === queueIdentity;
      return isTarget
        ? { ...item, status: 'CALLED', assignedRoom: roomNumber, calledAt }
        : item;
    });
    saveQueue(updatedQ);
    refreshFromStorage();

    const resolvedName = backendResponse?.patient_name || patient.patientName || 'Patient';
    const resolvedToken =
      backendResponse?.token_display ||
      (patient.tokenNumber ? `Token ${patient.tokenNumber}` : `Token ${patient.patientId || ''}`);
    const resolvedRoom = backendResponse?.assigned_room || roomNumber;
    const resolvedDoctor = backendResponse?.called_by || 'Consulting Physician';
    const cleanId = String(patient.patientId || '').replace(/^Token\s*/i, '');
    const roomTelugu = resolvedRoom
      .replace('OPD Room', 'ఓపీడీ రూమ్')
      .replace('Consultation Room', 'కన్సల్టేషన్ రూమ్')
      .replace('Room', 'రూమ్');

    const announcementEvent = {
      event_id: `EVT_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
      token_number: backendResponse?.token_number ?? patient.tokenNumber ?? null,
      token_display: resolvedToken,
      patient_code: backendResponse?.patient_code || patient.patientId,
      patient_name: resolvedName,
      patient_initials: resolvedName.split(' ').map((part) => part[0]).filter(Boolean).join('. ') + '.',
      room_number: resolvedRoom,
      department: patient.department || 'General Medicine',
      doctor_name: resolvedDoctor,
      timestamp: calledAt,
      speech_text_en: `${resolvedToken}. Patient ${resolvedName}, please proceed to ${resolvedRoom}.`,
      speech_text_te: `టోకెన్ ${cleanId}. ${resolvedName} గారు, దయచేసి ${roomTelugu} కి వెళ్లండి.`,
    };

    localStorage.setItem('medqueue_current_announcement', JSON.stringify(announcementEvent));
    try {
      const recentCalls = JSON.parse(localStorage.getItem('medqueue_recent_calls') || '[]');
      const updatedRecent = [
        announcementEvent,
        ...recentCalls.filter((item) => item.event_id !== announcementEvent.event_id),
      ].slice(0, 10);
      localStorage.setItem('medqueue_recent_calls', JSON.stringify(updatedRecent));
    } catch (_) {
      // Announcement history is optional; the backend call has already succeeded.
    }

    window.dispatchEvent(new CustomEvent('medqueue_announcement', { detail: announcementEvent }));
    window.dispatchEvent(new Event('storage'));

    setPatientInCall({
      ...patient,
      patientName: resolvedName,
      displayName: resolvedName,
      displayToken: resolvedToken,
      assignedRoom: resolvedRoom,
    });
    setCallModalOpen(true);
    addToast(`Called ${resolvedToken} (${resolvedName}) to ${resolvedRoom}.`, 'info');
  }, [refreshFromStorage, addToast]);

  
const confirmPatientPresent = useCallback(async (navigateFn) => {
  if (!patientInCall) return;

  const targetPatient = patientInCall;

  // Use only a verified backend queue-entry ID.
  const queueIdentity =
    targetPatient.backendEntryId ||
    targetPatient.entryId ||
    targetPatient.queueEntryId;

  if (!queueIdentity) {
    addToast(
      'Cannot start consultation: verified backend queue entry ID is missing.',
      'error'
    );
    return;
  }

  try {
    // Synchronize the backend before opening the consultation form.
    await api.startConsultation(queueIdentity);

    setAssignedDoctorPatient(targetPatient);
    setCallModalOpen(false);
    setPatientInCall(null);

    addToast(
      `Patient ${targetPatient.patientName} verified and consultation started.`,
      'success'
    );

    if (navigateFn) {
      navigateFn(`/consultation/${encodeURIComponent(queueIdentity)}`);
    }
  } catch (error) {
    console.error('Could not start consultation:', error);
    addToast(
      error?.message ||
        'Could not start consultation. The patient remains in the queue.',
      'error'
    );
  }
}, [patientInCall, addToast]);

  const skipPatient = useCallback((target) => {
    const currentQ = getQueue();
    const targetIdentity = typeof target === 'object' && target
      ? (target.backendEntryId || target.entryId || target.queueEntryId || target.encounterId)
      : String(target || '');
    let targetIdx = targetIdentity
      ? currentQ.findIndex((item) => item.backendEntryId === targetIdentity ||
          item.entryId === targetIdentity || item.queueEntryId === targetIdentity ||
          item.encounterId === targetIdentity)
      : -1;

    // Legacy callers may pass patientId, but only accept it if exactly one
    // active queue item belongs to that patient.
    if (targetIdx === -1 && typeof target === 'string') {
      const matches = currentQ.map((item, index) => ({ item, index }))
        .filter(({ item }) => item.patientId === target);
      if (matches.length === 1) targetIdx = matches[0].index;
    }
    if (targetIdx === -1) {
      addToast('Cannot skip this patient: an exact queue entry could not be identified.', 'error');
      return;
    }
    const patient = currentQ[targetIdx];
    const identity = patient.backendEntryId || patient.entryId || patient.queueEntryId || patient.encounterId;
    if (!identity) {
      addToast('Cannot skip this patient: the queue entry ID is missing.', 'error');
      return;
    }
    const remaining = currentQ.filter((item) =>
      (item.backendEntryId || item.entryId || item.queueEntryId || item.encounterId) !== identity
    );
    const newInsertIdx = Math.min(remaining.length, targetIdx + 2);
    remaining.splice(newInsertIdx, 0, {
      ...patient, skippedCount: (patient.skippedCount || 0) + 1, status: 'Skipped',
    });
    saveQueue(remaining);
    refreshFromStorage();
    setCallModalOpen(false);
    setPatientInCall(null);
    addToast('Patient skipped in the local queue. Backend queue status is unchanged.', 'info');
  }, [refreshFromStorage, addToast]);

  // Complete Consultation Flow
  // Completion is tied to one queue entry/encounter, never to the patient profile alone.
  const completeConsultation = useCallback(async (consultationData) => {
    if (!consultationData?.patientId) {
      addToast('Cannot complete consultation: patient identity is missing.', 'error');
      return null;
    }

    const currentQ = getQueue();
    const assigned = assignedDoctorPatient || {};
    const requestedIdentity =
      consultationData.backendEntryId ||
      consultationData.entryId ||
      consultationData.queueEntryId ||
      consultationData.encounterId ||
      assigned.backendEntryId ||
      assigned.entryId ||
      assigned.queueEntryId ||
      assigned.encounterId;

    let targetQItem = null;

    if (requestedIdentity) {
      targetQItem = currentQ.find((q) =>
        q.backendEntryId === requestedIdentity ||
        q.entryId === requestedIdentity ||
        q.queueEntryId === requestedIdentity ||
        q.encounterId === requestedIdentity
      ) || null;
    } else {
      const patientMatches = currentQ.filter(
        (q) => q.patientId === consultationData.patientId
      );

      // A patient can have multiple active visits. Never guess which one to close.
      if (patientMatches.length === 1) {
        [targetQItem] = patientMatches;
      } else if (patientMatches.length > 1) {
        addToast(
          'Cannot complete consultation: this patient has multiple queue entries. The active encounter ID is required.',
          'error'
        );
        return null;
      }
    }

    if (!targetQItem) {
      addToast(
        'Cannot complete consultation: the matching active queue entry was not found. Refresh the queue and try again.',
        'error'
      );
      return null;
    }

    const backendEntryId =
      targetQItem.backendEntryId ||
      targetQItem.entryId ||
      targetQItem.queueEntryId;

    // Completion must be confirmed by the backend for this exact queue entry.
    
// Consultation completion must be tied to the exact backend encounter and queue entry.
if (!backendEntryId) {
  addToast(
    'Cannot complete consultation: the verified backend queue entry ID is missing.',
    'error'
  );
  return null;
}

const encounterId =
  targetQItem.encounterId || consultationData.encounterId;

if (!encounterId) {
  addToast(
    'Cannot complete consultation: the backend encounter ID is missing.',
    'error'
  );
  return null;
}

// Map frontend consultation fields to the backend ConsultationRecordCreate schema.
const backendConsultationPayload = {
  queue_entry_id: backendEntryId,
  doctor_name: consultationData.doctorName || 'Attending Physician',
  diagnosis: String(consultationData.diagnosis || '').trim(),
  prescription: (consultationData.prescription || [])
    .filter((item) => item.medicine && item.medicine.trim())
    .map((item) => ({
      medicine: item.medicine.trim(),
      dosage: item.dosage || null,
      frequency: item.frequency || null,
      duration: item.duration || null,
      instructions: item.instructions || null,
    })),
  doctor_notes: consultationData.doctorNotes || null,
  follow_up_date: consultationData.followUpDate || null,
};

// Save documentation and complete the backend queue through ONE endpoint.
try {
  const backendResult = await api.submitConsultation(
    encounterId,
    backendConsultationPayload
  );

  if (backendResult?.status !== 'COMPLETED') {
    throw new Error(
      'Backend did not confirm encounter completion. Local queue was not changed.'
    );
  }
} catch (error) {
  console.error('Backend consultation persistence failed:', error);
  addToast(
    error?.message ||
      'Consultation could not be saved. The local queue remains unchanged.',
    'error'
  );
  return null;
}


    const completedTimestamp = new Date().toISOString();
    const today = getTodayDateString();

    const record = {
      id: `C_${Date.now()}`,
      consultationId: `CON-${Date.now().toString().slice(-6)}`,
      patientId: consultationData.patientId,
      patientName: consultationData.patientName || targetQItem.patientName || 'Patient',
      encounterId: targetQItem.encounterId || consultationData.encounterId || null,
      backendEntryId: backendEntryId || null,
      doctorName: consultationData.doctorName || 'Attending Physician',
      consultationDate: today,
      timestamp: completedTimestamp,
      diagnosis: consultationData.diagnosis,
      prescription: consultationData.prescription || [],
      doctorNotes: consultationData.doctorNotes,
      followUpDate: consultationData.followUpDate || '',
      vitalsSummary: consultationData.vitalsSummary || {},
    };

    // Persist the consultation only after the backend completion succeeds.
    persistConsultation(record);

    // Remove exactly this queue entry; other visits for the same patient stay active.
    removeFromQueue(targetQItem);

    // Update only the local visit matching this encounter/queue entry.
    const allPatients = getPatients();
    const updatedPatients = allPatients.map((p) => {
      const hasExactVisit = (p.visits || []).some((visit) =>
        (record.encounterId && visit.encounterId === record.encounterId) ||
        (backendEntryId && (visit.backendEntryId === backendEntryId || visit.entryId === backendEntryId))
      );
      const isCanonicalPatient = String(p.patientId || '') === String(targetQItem.patientId || '');
      if (!isCanonicalPatient && !hasExactVisit) return p;

      const updatedVisits = (p.visits || []).map((visit) => {
        const matchesVisit =
          (record.encounterId && visit.encounterId === record.encounterId) ||
          (backendEntryId &&
            (visit.backendEntryId === backendEntryId ||
              visit.entryId === backendEntryId));

        if (!matchesVisit) return visit;

        return {
          ...visit,
          status: 'Consulted',
          consultationId: record.consultationId,
          diagnosis: record.diagnosis,
          doctorNotes: record.doctorNotes,
          prescription: record.prescription,
        };
      });

      return {
        ...p,
        visits: updatedVisits,
        lastConsultationDate: today,
      };
    });
    savePatients(updatedPatients);

    // Clear the assigned patient only when it refers to this exact queue visit.
    const assignedIdentity =
      assigned.backendEntryId ||
      assigned.entryId ||
      assigned.queueEntryId ||
      assigned.encounterId;
    const completedIdentity = backendEntryId || record.encounterId;

    if (
      assigned.patientId === consultationData.patientId &&
      (!assignedIdentity || assignedIdentity === completedIdentity)
    ) {
      setAssignedDoctorPatient(null);
    }

    refreshFromStorage();
    addToast('Consultation completed and queue updated successfully.', 'success');
    return record;
  }, [assignedDoctorPatient, refreshFromStorage, addToast]);

  return (
    <AppContext.Provider
      value={{
        patients,
        queue,
        sortedQueue,
        consultations,
        dailyStats,
        currentPatient,
        nextPatient,
        queueSeverityCounts,
        timeTick,
        toasts,
        addToast,
        removeToast,
        registerPatientRecord,
        callModalOpen,
        patientInCall,
        setCallModalOpen,
        initiateCallPatient,
        confirmPatientPresent,
        skipPatient,
        assignedDoctorPatient,
        setAssignedDoctorPatient,
        completeConsultation,
        refreshFromStorage,
      }}
    >
      {children}
    </AppContext.Provider>
  );
}

export function useApp() {
  const context = useContext(AppContext);
  if (!context) {
    throw new Error('useApp must be used within an AppProvider');
  }
  return context;
}
