import React, { useState } from 'react';
import { useLocation, Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { useApp } from '../../context/AppContext';
import {
  Menu,
  Bell,
  Calendar,
  UserPlus,
  Activity,
  ChevronRight,
} from 'lucide-react';

const PAGE_TITLES = {
  '/dashboard': { title: 'Triage Dashboard', subtitle: 'Live Patient Prioritization & OP Queue' },
  '/patients/register': { title: 'Patient Registration', subtitle: 'OP Ticket & Clinical Intake' },
  '/priority-queue': { title: 'Live Priority Queue', subtitle: 'Real-time Outpatient Waiting List' },
  '/patients/history': { title: 'Patient Medical History', subtitle: 'Longitudinal Patient Visit Archives' },
  '/doctor': { title: 'Doctor Consultation Desk', subtitle: 'Attending Physician Workspace' },
  '/consultation': { title: 'Clinical Consultation', subtitle: 'Diagnosis, Prescriptions & Notes' },
  '/profile': { title: 'Staff Profile', subtitle: 'Account & Clinical Credentials' },
};

const severityStyles = {
  CRITICAL: 'bg-[#FCE3E1] text-[#B42318]',
  HIGH: 'bg-[#FFF0D5] text-[#985500]',
  MEDIUM: 'bg-[#FFF6D9] text-[#8A6500]',
  LOW: 'bg-[#DDF2E5] text-[#246B45]',
};

function getSeverityLabel(severity) {
  return typeof severity === 'string' && severity.trim()
    ? severity.trim().toUpperCase()
    : 'Not assessed';
}

function getPriorityLabel(score) {
  return typeof score === 'number' && Number.isFinite(score)
    ? `${score}/100`
    : 'Not available';
}

export default function Header({ onOpenMobile }) {
  const location = useLocation();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { dailyStats, queue } = useApp();
  const [showNotifications, setShowNotifications] = useState(false);

  let currentMeta = PAGE_TITLES[location.pathname];
  if (!currentMeta) {
    if (location.pathname.startsWith('/priority/')) {
      currentMeta = { title: 'AI Priority Assessment', subtitle: 'Patient Triage Evaluation' };
    } else if (location.pathname.startsWith('/consultation/')) {
      currentMeta = { title: 'Active Consultation', subtitle: 'Clinical Examination & Prescription' };
    } else if (location.pathname.includes('/history')) {
      currentMeta = { title: 'Patient Visit History', subtitle: 'Previous Records & Consultations' };
    } else if (location.pathname.startsWith('/patients/')) {
      currentMeta = { title: 'Patient Medical Details', subtitle: 'Patient Profile & Clinical Summary' };
    } else {
      currentMeta = { title: 'MedQueue AI', subtitle: 'Outpatient Care Operations' };
    }
  }

  const activeQueue = Array.isArray(queue) ? queue : [];

  return (
    <header className="sticky top-0 z-30 flex items-center justify-between gap-3 border-b border-[#E7E0D9] bg-[#F6F3EF]/95 px-4 py-3 backdrop-blur-md sm:px-7 lg:px-8">
      <div className="flex min-w-0 items-center gap-3.5">
        <button
          type="button"
          onClick={onOpenMobile}
          className="rounded-xl p-2 text-[#625B54] transition hover:bg-[#EEE9E3] hover:text-[#292725] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C98263] lg:hidden"
          aria-label="Open navigation menu"
        >
          <Menu className="h-5 w-5" />
        </button>

        <div className="min-w-0">
          <h1 className="truncate text-lg font-semibold leading-tight tracking-[-0.02em] text-[#292725] sm:text-xl">
            {currentMeta.title}
          </h1>
          <p className="mt-1 hidden truncate text-xs font-medium text-[#817A73] sm:block">
            {currentMeta.subtitle}
          </p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-1.5 sm:gap-3">
        <div className="hidden items-center gap-2 rounded-xl border border-[#E7E0D9] bg-white px-3 py-2 text-xs font-medium text-[#625B54] md:flex">
          <Calendar className="h-3.5 w-3.5 text-[#C98263]" />
          <span>{dailyStats?.displayDate || 'Today'}</span>
        </div>

        {location.pathname !== '/patients/register' && (
          <Link
            to="/patients/register"
            className="hidden items-center gap-2 rounded-xl bg-[#C98263] px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-[#B86F51] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C98263] focus-visible:ring-offset-2 sm:inline-flex"
          >
            <UserPlus className="h-3.5 w-3.5" />
            <span>New Patient</span>
          </Link>
        )}

        <div className="relative">
          <button
            type="button"
            onClick={() => setShowNotifications((visible) => !visible)}
            className="relative rounded-xl p-2.5 text-[#625B54] transition hover:bg-[#EEE9E3] hover:text-[#292725] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C98263]"
            aria-label={`Active queue: ${activeQueue.length} patients`}
            aria-expanded={showNotifications}
            aria-haspopup="true"
          >
            <Bell className="h-5 w-5" />
            {activeQueue.length > 0 && (
              <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full border-2 border-[#F6F3EF] bg-[#C98263]" />
            )}
          </button>

          {showNotifications && (
            <div
              className="absolute right-0 z-50 mt-2 w-[min(20rem,calc(100vw-2rem))] overflow-hidden rounded-2xl border border-[#E7E0D9] bg-white shadow-[0_8px_24px_rgba(41,39,37,.10)]"
              onMouseLeave={() => setShowNotifications(false)}
            >
              <div className="flex items-center justify-between border-b border-[#E7E0D9] px-4 py-3">
                <div>
                  <p className="text-xs font-semibold text-[#292725]">Active queue</p>
                  <p className="mt-0.5 text-[11px] text-[#817A73]">Current outpatient waiting list</p>
                </div>
                <span className="rounded-full bg-[#F5E8E0] px-2.5 py-1 text-[11px] font-semibold tabular-nums text-[#985F46]">
                  {activeQueue.length} patients
                </span>
              </div>

              <div className="max-h-72 space-y-1 overflow-y-auto p-2">
                {activeQueue.length === 0 ? (
                  <p className="px-3 py-7 text-center text-xs text-[#817A73]">
                    There are no active queue entries.
                  </p>
                ) : (
                  activeQueue.slice(0, 4).map((item, index) => {
                    const severity = getSeverityLabel(item?.severity);
                    const severityClass = severityStyles[severity] || 'bg-[#EEEAE5] text-[#625B54]';
                    const priority = getPriorityLabel(item?.priorityScore);
                    const identity = item?.entryId || item?.queueEntryId || item?.id ||
                      `${item?.patientId || 'patient'}-${index}`;

                    return (
                      <button
                        type="button"
                        key={identity}
                        onClick={() => {
                          setShowNotifications(false);
                          navigate('/priority-queue');
                        }}
                        className="flex w-full items-start gap-3 rounded-xl p-2.5 text-left transition hover:bg-[#F6F3EF] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#C98263]"
                      >
                        <span className="mt-0.5 rounded-lg bg-[#F5E8E0] p-1.5 text-[#985F46]">
                          <Activity className="h-3.5 w-3.5" />
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="flex items-center justify-between gap-2">
                            <span className="truncate text-xs font-semibold text-[#292725]">
                              {item?.patientName || 'Unnamed patient'}
                            </span>
                            <span className="shrink-0 font-mono text-[10px] text-[#A39B93]">
                              {item?.patientId || '—'}
                            </span>
                          </span>
                          <span className="mt-1 flex flex-wrap items-center gap-1.5">
                            <span className="text-[11px] text-[#817A73]">Priority: {priority}</span>
                            <span className={`rounded-md px-1.5 py-0.5 text-[10px] font-semibold ${severityClass}`}>
                              {severity}
                            </span>
                          </span>
                        </span>
                      </button>
                    );
                  })
                )}
              </div>

              <div className="border-t border-[#E7E0D9] p-3">
                <Link
                  to="/priority-queue"
                  onClick={() => setShowNotifications(false)}
                  className="flex items-center justify-center gap-1 text-xs font-semibold text-[#985F46] transition hover:text-[#B86F51]"
                >
                  View full priority queue
                  <ChevronRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </div>
          )}
        </div>

        <Link
          to="/profile"
          className="flex items-center gap-2 rounded-xl border border-[#E7E0D9] bg-white py-1.5 pl-1.5 pr-2.5 transition hover:bg-[#F0EBE5] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C98263] sm:gap-2.5 sm:pr-3"
          aria-label="Open staff profile"
        >
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#F5E8E0] text-xs font-bold text-[#985F46]">
            {user?.name ? user.name.charAt(0).toUpperCase() : 'U'}
          </span>
          <span className="hidden max-w-36 text-left sm:block">
            <span className="block truncate text-xs font-semibold leading-tight text-[#292725]">
              {user?.name || 'Staff'}
            </span>
            <span className="mt-0.5 block truncate text-[10px] leading-tight text-[#817A73]">
              {user?.role || 'Staff'}
            </span>
          </span>
        </Link>
      </div>
    </header>
  );
}
