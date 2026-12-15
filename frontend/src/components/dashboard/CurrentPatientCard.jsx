import React from 'react';
import { useApp } from '../../context/AppContext';
import { SeverityBadge, PriorityScoreBadge, PatientTypeBadge } from '../common/Badge';
import { User, Clock, Stethoscope, ClipboardList } from 'lucide-react';
import { calculateWaitingTime } from '../../utils/timeUtils';

function displayValue(value, fallback = 'Not recorded') {
  return value !== null && value !== undefined && String(value).trim() !== ''
    ? value
    : fallback;
}

function getSymptoms(symptoms) {
  if (Array.isArray(symptoms)) {
    const values = symptoms.map((item) => String(item).trim()).filter(Boolean);
    return values.length ? values.join(', ') : 'Not recorded';
  }

  return typeof symptoms === 'string' && symptoms.trim()
    ? symptoms.trim()
    : 'Not recorded';
}

export default function CurrentPatientCard() {
  const { currentPatient, initiateCallPatient } = useApp();

  if (!currentPatient) {
    return (
      <section className="flex h-full min-h-[260px] flex-col items-center justify-center rounded-2xl border border-[#E7E0D9] bg-white p-6 text-center shadow-[0_1px_3px_rgba(41,39,37,.05)]">
        <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-[#EEEAE5] text-[#817A73]">
          <User className="h-6 w-6" />
        </div>
        <h4 className="mb-1 text-base font-semibold text-[#292725]">
          No patient currently assigned
        </h4>
        <p className="max-w-xs text-xs leading-relaxed text-[#817A73]">
          There is no patient in the current consultation slot. Patients in the active queue will remain visible in the priority queue.
        </p>
      </section>
    );
  }

  const waitTime = currentPatient.queueEntryTime
    ? calculateWaitingTime(currentPatient.queueEntryTime)
    : 'Not available';

  const patientName = displayValue(currentPatient.patientName, 'Unnamed patient');
  const patientId = displayValue(currentPatient.patientId, 'ID unavailable');
  const age = currentPatient.age !== null && currentPatient.age !== undefined && currentPatient.age !== ''
    ? `${currentPatient.age} yrs`
    : 'Age not recorded';
  const gender = displayValue(currentPatient.gender, 'Not recorded');
  const symptoms = getSymptoms(currentPatient.symptoms);

  return (
    <section className="relative flex h-full flex-col justify-between overflow-hidden rounded-2xl border border-[#E7E0D9] bg-white p-5 shadow-[0_1px_3px_rgba(41,39,37,.05)] transition-shadow hover:shadow-[0_8px_24px_rgba(41,39,37,.07)] sm:p-6">
      <div className="absolute inset-x-0 top-0 h-1 bg-[#C98263]" />

      <div>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-md border border-[#E7E0D9] bg-[#F6F3EF] px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-[#625B54]">
            <Stethoscope className="h-3 w-3 text-[#985F46]" />
            Current consultation
          </span>
          <PatientTypeBadge type={currentPatient.patientType} />
        </div>

        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="break-words text-xl font-semibold tracking-tight text-[#292725]">
              {patientName}
            </h3>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-[#817A73]">
              <span className="rounded-md bg-[#F6F3EF] px-2 py-1 font-mono font-semibold text-[#625B54]">
                {patientId}
              </span>
              <span>{age}</span>
              <span aria-hidden="true">·</span>
              <span>{gender}</span>
            </div>
          </div>

          <div className="flex flex-col items-start gap-1.5 sm:items-end">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[#817A73]">
              Clinical severity
            </span>
            <SeverityBadge severity={currentPatient.severity} />
          </div>
        </div>

        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#E7E0D9] bg-[#F6F3EF] p-3">
          <div>
            <span className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-[#817A73]">
              Priority score
            </span>
            <PriorityScoreBadge score={currentPatient.priorityScore} />
          </div>
          <div className="min-w-0 flex-1 sm:max-w-[58%]">
            <span className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-[#817A73]">
              Waiting time
            </span>
            <div className="flex items-center gap-1.5 text-sm font-semibold text-[#625B54]">
              <Clock className="h-4 w-4 shrink-0 text-[#985F46]" />
              <span>{waitTime}</span>
            </div>
          </div>
        </div>

        <div className="rounded-xl border border-[#E7E0D9] p-3.5">
          <div className="mb-2 flex items-center gap-2">
            <ClipboardList className="h-4 w-4 text-[#985F46]" />
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[#817A73]">
              Presenting symptoms
            </span>
          </div>
          <p className="break-words text-sm leading-relaxed text-[#292725]">
            {symptoms}
          </p>
        </div>
      </div>

      <button
        type="button"
        onClick={() => initiateCallPatient(currentPatient)}
        className="mt-5 flex w-full items-center justify-center gap-2 rounded-xl bg-[#C98263] px-4 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-[#B86F51] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C98263] focus-visible:ring-offset-2 active:scale-[0.99]"
      >
        <Stethoscope className="h-4 w-4" />
        <span>Call Patient</span>
      </button>
    </section>
  );
}
