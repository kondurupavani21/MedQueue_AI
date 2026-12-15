import React from 'react';
import { Link } from 'react-router-dom';
import { useApp } from '../../context/AppContext';
import { SeverityBadge, PatientTypeBadge } from '../common/Badge';
import { ArrowRight, UserPlus, Users, ListOrdered } from 'lucide-react';

function displayValue(value, fallback = 'Not recorded') {
  return value !== null && value !== undefined && String(value).trim() !== ''
    ? value
    : fallback;
}

export default function NextPatientCard() {
  const { nextPatient } = useApp();

  if (!nextPatient) {
    return (
      <section className="flex h-full min-h-[220px] flex-col items-center justify-center rounded-2xl border border-[#E7E0D9] bg-white p-6 text-center shadow-[0_1px_3px_rgba(41,39,37,.05)]">
        <div className="mb-2.5 flex h-10 w-10 items-center justify-center rounded-xl bg-[#EEEAE5] text-[#817A73]">
          <Users className="h-5 w-5" />
        </div>
        <h4 className="mb-1 text-sm font-semibold text-[#292725]">
          No next patient available
        </h4>
        <p className="mb-3 max-w-xs text-xs leading-relaxed text-[#817A73]">
          There is no second patient currently assigned in the queue preview.
        </p>
        <Link
          to="/patients/register"
          className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-semibold text-[#985F46] transition hover:bg-[#F5E8E0] hover:text-[#B86F51] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C98263]"
        >
          <UserPlus className="h-3.5 w-3.5" />
          <span>Register a patient</span>
        </Link>
      </section>
    );
  }

  return (
    <section className="flex h-full flex-col justify-between rounded-2xl border border-[#E7E0D9] bg-white p-5 shadow-[0_1px_3px_rgba(41,39,37,.05)] transition-shadow hover:shadow-[0_8px_24px_rgba(41,39,37,.07)] sm:p-6">
      <div>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1.5 rounded-md border border-[#E7E0D9] bg-[#F6F3EF] px-2 py-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-[#625B54]">
              <ListOrdered className="h-3 w-3 text-[#985F46]" />
              Queue preview
            </span>
            <PatientTypeBadge type={nextPatient.patientType} />
          </div>
          <SeverityBadge severity={nextPatient.severity} size="sm" />
        </div>

        <div className="mt-3 min-w-0">
          <h4 className="break-words text-lg font-semibold tracking-tight text-[#292725]">
            {displayValue(nextPatient.patientName, 'Unnamed patient')}
          </h4>
          <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-[#817A73]">
            <span className="font-mono font-medium text-[#625B54]">
              {displayValue(nextPatient.patientId, 'ID unavailable')}
            </span>
            <span aria-hidden="true">·</span>
            <span>
              {nextPatient.age !== null && nextPatient.age !== undefined && nextPatient.age !== ''
                ? `${nextPatient.age} years`
                : 'Age not recorded'}
            </span>
          </div>
        </div>
      </div>

      <div className="mt-4 flex items-center justify-between gap-3 border-t border-[#E7E0D9] pt-4">
        <span className="text-xs text-[#817A73]">
          Next patient in preview
        </span>
        <Link
          to="/priority-queue"
          className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-semibold text-[#985F46] transition hover:bg-[#F5E8E0] hover:text-[#B86F51] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C98263]"
        >
          <span>View queue</span>
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>
    </section>
  );
}
