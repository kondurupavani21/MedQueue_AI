import React from 'react';
import { ShieldAlert, ShieldCheck, CircleHelp } from 'lucide-react';

const severityStyles = {
  CRITICAL: 'border-[#E9B7B3] bg-[#FCE3E1] text-[#B42318]',
  HIGH: 'border-[#F0D7AE] bg-[#FFF0D5] text-[#985500]',
  MEDIUM: 'border-[#EADFAE] bg-[#FFF6D9] text-[#8A6500]',
  LOW: 'border-[#C5E3D0] bg-[#DDF2E5] text-[#246B45]',
};

const unavailableStyle = 'border-[#E7E0D9] bg-[#EEEAE5] text-[#625B54]';

function normalizeStatus(value) {
  if (typeof value !== 'string') return '';
  return value.trim().toUpperCase();
}

export function SeverityBadge({ severity, size = 'md' }) {
  const status = normalizeStatus(severity);
  const isKnown = Object.prototype.hasOwnProperty.call(severityStyles, status);
  const label = isKnown ? status : 'NOT ASSESSED';
  const sizeClasses = size === 'sm'
    ? 'px-2 py-0.5 text-[11px]'
    : 'px-2.5 py-1 text-xs';

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border font-semibold ${
        isKnown ? severityStyles[status] : unavailableStyle
      } ${sizeClasses}`}
      aria-label={`Clinical severity: ${label}`}
    >
      <span
        className={`h-1.5 w-1.5 shrink-0 rounded-full ${
          isKnown
            ? status === 'CRITICAL' || status === 'HIGH'
              ? 'bg-current'
              : 'bg-current'
            : 'bg-[#817A73]'
        }`}
      />
      {label}
    </span>
  );
}

export function PriorityScoreBadge({ score }) {
  const hasScore = score !== null && score !== undefined && score !== '';
  const num = hasScore ? Number(score) : NaN;
  const isValid = Number.isFinite(num) && num >= 0 && num <= 100;

  if (!isValid) {
    return (
      <span
        className={`inline-flex items-center rounded-md border px-2.5 py-1 font-mono text-xs font-semibold ${unavailableStyle}`}
        aria-label="Priority score not available"
      >
        Not available
      </span>
    );
  }

  let style = 'border-[#C5E3D0] bg-[#DDF2E5] text-[#246B45]';
  if (num >= 80) style = 'border-[#E9B7B3] bg-[#FCE3E1] text-[#B42318]';
  else if (num >= 50) style = 'border-[#F0D7AE] bg-[#FFF0D5] text-[#985500]';

  return (
    <span
      className={`inline-flex items-center rounded-md border px-2.5 py-1 font-mono text-xs font-semibold tabular-nums ${style}`}
      aria-label={`Priority score ${num} out of 100`}
    >
      {num}/100
    </span>
  );
}

export function EmergencyRiskBadge({ emergencyRisk }) {
  const isEmergency = emergencyRisk === true || normalizeStatus(emergencyRisk) === 'YES';
  const isNotEmergency = emergencyRisk === false || normalizeStatus(emergencyRisk) === 'NO';

  if (isEmergency) {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full border border-[#E9B7B3] bg-[#FCE3E1] px-3 py-1 text-xs font-semibold text-[#B42318]"
        aria-label="Emergency screening: positive"
      >
        <ShieldAlert className="h-3.5 w-3.5" />
        EMERGENCY SCREEN POSITIVE
      </span>
    );
  }

  if (isNotEmergency) {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full border border-[#C5E3D0] bg-[#DDF2E5] px-3 py-1 text-xs font-semibold text-[#246B45]"
        aria-label="Emergency screening: negative"
      >
        <ShieldCheck className="h-3.5 w-3.5" />
        NO EMERGENCY FLAGS IDENTIFIED
      </span>
    );
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium ${unavailableStyle}`}
      aria-label="Emergency screening: not assessed"
    >
      <CircleHelp className="h-3.5 w-3.5" />
      EMERGENCY SCREEN NOT ASSESSED
    </span>
  );
}

export function PatientTypeBadge({ type }) {
  const normalized = normalizeStatus(type);
  const isExisting = normalized.includes('EXISTING') || normalized.includes('RETURNING');
  const isNew = normalized === 'NEW' || normalized.includes('NEW PATIENT') || normalized.includes('NEW VISIT');

  let label = 'Patient type unavailable';
  let style = unavailableStyle;

  if (isExisting) {
    label = 'Existing Patient';
    style = 'border-[#D9D1C9] bg-[#EEE9E3] text-[#625B54]';
  } else if (isNew) {
    label = 'New Visit';
    style = 'border-[#E8D2C4] bg-[#F5E8E0] text-[#985F46]';
  }

  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${style}`}>
      {label}
    </span>
  );
}
