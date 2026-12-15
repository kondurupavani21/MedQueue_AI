import React from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../../context/AppContext';
import { UserCheck, AlertTriangle, Stethoscope, X } from 'lucide-react';
import { SeverityBadge, PriorityScoreBadge } from './Badge';

export default function CallPatientModal() {
  const {
    callModalOpen,
    setCallModalOpen,
    patientInCall,
    confirmPatientPresent,
    skipPatient,
    initiateCallPatient,
  } = useApp();
  const navigate = useNavigate();

  if (!callModalOpen || !patientInCall) return null;

  const handleYes = () => confirmPatientPresent(navigate);
  const handleNo = () => skipPatient(patientInCall.patientId);
  const handleRepeatChime = () => {
    if (initiateCallPatient) initiateCallPatient(patientInCall);
  };

  const tokenDisplay = patientInCall.displayToken ||
    (patientInCall.patientId?.startsWith('P')
      ? `Token ${patientInCall.patientId}`
      : `Token P${patientInCall.patientId || '1001'}`);
  const patientDisplayName = patientInCall.displayName || patientInCall.patientName;
  const assignedRoom = patientInCall.assignedRoom || 'OPD Room 1';

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#292725]/55 p-4 backdrop-blur-[3px] transition-opacity animate-in fade-in"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) setCallModalOpen(false);
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="call-patient-title"
        className="w-full max-w-md overflow-hidden rounded-2xl border border-[#E7E0D9] bg-white shadow-[0_20px_60px_rgba(41,39,37,.2)] animate-in zoom-in-95"
      >
        <header className="flex items-center justify-between bg-[#EEE9E3] px-6 py-4">
          <div className="flex items-center gap-2.5">
            <div className="rounded-lg border border-[#D9D1C9] bg-white p-2 text-[#985F46]">
              <Stethoscope className="h-5 w-5" />
            </div>
            <div>
              <h3 id="call-patient-title" className="text-lg font-semibold text-[#292725]">
                Calling Patient
              </h3>
              <p className="text-xs text-[#817A73]">
                Broadcast sent to OPD Waiting Display
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setCallModalOpen(false)}
            className="rounded-lg p-1.5 text-[#817A73] transition hover:bg-white hover:text-[#292725]"
            aria-label="Close dialog"
          >
            <X className="h-5 w-5" />
          </button>
        </header>

        <div className="p-6">
          <div className="mb-5 text-center">
            <div className="relative mb-2 inline-flex h-14 w-14 items-center justify-center rounded-full border border-[#E8D2C4] bg-[#F5E8E0] text-[#985F46]">
              <UserCheck className="h-7 w-7" />
              <span className="absolute -right-1 -top-1 flex h-3 w-3">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#246B45] opacity-40" />
                <span className="relative inline-flex h-3 w-3 rounded-full border-2 border-white bg-[#246B45]" />
              </span>
            </div>
            <h4 className="mb-0.5 text-xl font-bold text-[#292725]">
              Is the patient present?
            </h4>
            <p className="text-xs text-[#817A73]">
              Announcing on the public board for <strong className="text-[#625B54]">{assignedRoom}</strong>.
            </p>
          </div>

          <div className="mb-4 rounded-xl border border-[#E7E0D9] bg-[#F6F3EF] p-4">
            <div className="mb-2 flex items-start justify-between gap-3">
              <div className="min-w-0">
                <span className="rounded bg-[#F5E8E0] px-2 py-0.5 font-mono text-xs font-bold text-[#85543E]">
                  {tokenDisplay}
                </span>
                <h5 className="mt-1 truncate text-lg font-bold text-[#292725]">
                  {patientDisplayName}
                </h5>
              </div>
              <SeverityBadge severity={patientInCall.severity} size="sm" />
            </div>

            <div className="mt-2.5 grid grid-cols-2 gap-2 border-t border-[#E7E0D9] pt-2.5 text-xs text-[#625B54]">
              <div>
                <span className="text-[#817A73]">Age / Gender:</span>{' '}
                <span className="font-medium text-[#292725]">
                  {patientInCall.age ?? '—'} yrs • {patientInCall.gender || 'N/A'}
                </span>
              </div>
              <div>
                <span className="text-[#817A73]">Priority:</span>{' '}
                <PriorityScoreBadge score={patientInCall.priorityScore} />
              </div>
              <div className="col-span-2 mt-1 flex items-center justify-between gap-2 text-[11px]">
                <span>
                  Proceed to: <strong className="text-[#292725]">{assignedRoom}</strong>
                </span>
                <button
                  type="button"
                  onClick={handleRepeatChime}
                  className="shrink-0 font-semibold text-[#985F46] underline-offset-2 hover:text-[#B86F51] hover:underline"
                  title="Re-broadcast token announcement chime"
                >
                  Re-announce chime
                </button>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <button
              type="button"
              onClick={handleNo}
              className="flex items-center justify-center gap-2 rounded-xl border border-[#D9D1C9] px-4 py-2.5 font-semibold text-[#625B54] transition hover:bg-[#F6F3EF] active:scale-[.98]"
            >
              <AlertTriangle className="h-4 w-4 text-[#985500]" />
              No (Skip)
            </button>
            <button
              type="button"
              onClick={handleYes}
              className="flex items-center justify-center gap-2 rounded-xl bg-[#C98263] px-4 py-2.5 font-semibold text-white shadow-sm transition hover:bg-[#B86F51] active:scale-[.98]"
            >
              <UserCheck className="h-4 w-4" />
              Yes (Present)
            </button>
          </div>
          <p className="mt-3 text-center text-[11px] text-[#817A73]">
            Confirming attendance begins the clinical consultation workflow.
          </p>
        </div>
      </section>
    </div>
  );
}
