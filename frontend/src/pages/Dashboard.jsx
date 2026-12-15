import React from 'react';
import { Link } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import StatCard from '../components/common/StatCard';
import CurrentPatientCard from '../components/dashboard/CurrentPatientCard';
import NextPatientCard from '../components/dashboard/NextPatientCard';
import QueueSeverityOverview from '../components/dashboard/QueueSeverityOverview';
import EmptyState from '../components/common/EmptyState';
import { SeverityBadge, PriorityScoreBadge } from '../components/common/Badge';
import {
  Users,
  Clock,
  Activity,
  CheckCircle2,
  UserPlus,
  ArrowRight,
  Calendar,
  Stethoscope,
} from 'lucide-react';
import { calculateWaitingTime } from '../utils/timeUtils';

function displayValue(value, fallback = '—') {
  return value !== null && value !== undefined && String(value).trim() !== ''
    ? value
    : fallback;
}

function getQueueEntryKey(patient, index) {
  return patient?.entryId ||
    patient?.queueEntryId ||
    patient?.id ||
    `${patient?.patientId || 'queue-entry'}-${index}`;
}

export default function Dashboard() {
  const {
    dailyStats,
    sortedQueue = [],
    consultations = [],
    initiateCallPatient,
  } = useApp();

  const queueItems = Array.isArray(sortedQueue) ? sortedQueue : [];
  const completedConsultations = Array.isArray(consultations) ? consultations : [];

  return (
    <div className="space-y-6">
      {/* Welcome and primary actions */}
      <section className="relative overflow-hidden rounded-2xl border border-[#E7E0D9] bg-[#EEE9E3] p-5 sm:p-7">
        <div className="pointer-events-none absolute -bottom-12 -right-8 opacity-[0.06]">
          <Stethoscope className="h-56 w-56 text-[#625B54]" />
        </div>

        <div className="relative z-10 flex flex-col justify-between gap-5 md:flex-row md:items-center">
          <div className="max-w-2xl">
            <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-[#D9D1C9] bg-white/70 px-3 py-1 text-xs font-semibold text-[#625B54]">
              <Calendar className="h-3.5 w-3.5 text-[#985F46]" />
              <span>Today · {displayValue(dailyStats?.displayDate, 'Date unavailable')}</span>
            </div>
            <h2 className="text-2xl font-semibold tracking-tight text-[#292725] sm:text-3xl">
              Outpatient care overview
            </h2>
            <p className="mt-2 max-w-xl text-sm leading-relaxed text-[#625B54]">
              Review the active patient queue, current consultation and daily outpatient activity.
              Clinical decisions remain with the treating team.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <Link
              to="/patients/register"
              className="inline-flex items-center gap-2 rounded-xl bg-[#C98263] px-4 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-[#B86F51] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C98263] focus-visible:ring-offset-2"
            >
              <UserPlus className="h-4 w-4" />
              <span>Register patient</span>
            </Link>
            <Link
              to="/priority-queue"
              className="inline-flex items-center gap-2 rounded-xl border border-[#D9D1C9] bg-white px-4 py-3 text-sm font-semibold text-[#625B54] transition hover:bg-[#F6F3EF] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C98263]"
            >
              <span>View live queue</span>
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </section>

      {/* Daily operational metrics */}
      <section aria-label="Daily outpatient statistics" className="grid grid-cols-1 gap-4 sm:grid-cols-2 sm:gap-5 lg:grid-cols-4">
        <StatCard
          title="Total Patients"
          value={displayValue(dailyStats?.total, '—')}
          subtitle={`Registered today (${displayValue(dailyStats?.displayDate, 'date unavailable')})`}
          icon={Users}
          variant="blue"
          badgeText="Today"
        />
        <StatCard
          title="Waiting Patients"
          value={displayValue(dailyStats?.waiting, '—')}
          subtitle="Currently active in the triage queue"
          icon={Clock}
          variant="amber"
          badgeText="In Queue"
        />
        <StatCard
          title="Priority Review"
          value={displayValue(dailyStats?.emergency, '—')}
          subtitle="High severity or elevated priority score"
          icon={Activity}
          variant="rose"
          badgeText="Review"
        />
        <StatCard
          title="Consulted Patients"
          value={displayValue(dailyStats?.consulted, '—')}
          subtitle="Consultations completed today"
          icon={CheckCircle2}
          variant="emerald"
          badgeText="Completed"
        />
      </section>

      {/* Current consultation, next queue preview and severity distribution */}
      <section aria-label="Patient and queue overview" className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <div className="min-w-0">
          <CurrentPatientCard />
        </div>
        <div className="min-w-0">
          <NextPatientCard />
        </div>
        <div className="min-w-0">
          <QueueSeverityOverview />
        </div>
      </section>

      {/* Queue preview and completed consultations */}
      <section className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <div className="min-w-0 rounded-2xl border border-[#E7E0D9] bg-white p-5 shadow-[0_1px_3px_rgba(41,39,37,.05)] sm:p-6 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between gap-3">
            <div>
              <h3 className="text-base font-semibold text-[#292725]">Active priority queue</h3>
              <p className="mt-0.5 text-xs text-[#817A73]">
                Current queue preview · first five entries
              </p>
            </div>
            <Link
              to="/priority-queue"
              className="inline-flex shrink-0 items-center gap-1 rounded-lg px-2 py-1 text-xs font-semibold text-[#985F46] transition hover:bg-[#F5E8E0] hover:text-[#B86F51] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C98263]"
            >
              <span>Full queue</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          {queueItems.length === 0 ? (
            <EmptyState
              icon={Clock}
              title="No patients currently waiting."
              description="The active waiting list is empty. Register a patient to begin."
              actionText="Register First Patient"
              actionLink="/patients/register"
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[620px] text-left text-xs">
                <thead>
                  <tr className="border-b border-[#E7E0D9] text-[10px] font-semibold uppercase tracking-wider text-[#817A73]">
                    <th className="pb-3 pl-2 pr-3">View</th>
                    <th className="pb-3 pr-3">Patient</th>
                    <th className="pb-3 pr-3">Severity</th>
                    <th className="pb-3 pr-3">Priority score</th>
                    <th className="pb-3 pr-3">Waiting</th>
                    <th className="pb-3 pr-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EEE9E3]">
                  {queueItems.slice(0, 5).map((patient, index) => (
                    <tr
                      key={getQueueEntryKey(patient, index)}
                      className="transition hover:bg-[#F6F3EF]/70"
                    >
                      <td className="py-3.5 pl-2 pr-3 font-mono font-semibold text-[#A39B93]">
                        {index + 1}
                      </td>
                      <td className="py-3.5 pr-3">
                        <div className="text-sm font-semibold text-[#292725]">
                          {displayValue(patient?.patientName, 'Unnamed patient')}
                        </div>
                        <div className="mt-0.5 font-mono text-[11px] text-[#817A73]">
                          {displayValue(patient?.patientId, 'ID unavailable')}
                          {' · '}
                          {patient?.age !== null && patient?.age !== undefined && patient?.age !== ''
                            ? `${patient.age} yrs`
                            : 'Age not recorded'}
                        </div>
                      </td>
                      <td className="py-3.5 pr-3">
                        <SeverityBadge severity={patient?.severity} size="sm" />
                      </td>
                      <td className="py-3.5 pr-3">
                        <PriorityScoreBadge score={patient?.priorityScore} />
                      </td>
                      <td className="py-3.5 pr-3 font-medium text-[#625B54]">
                        {patient?.queueEntryTime
                          ? calculateWaitingTime(patient.queueEntryTime)
                          : 'Not available'}
                      </td>
                      <td className="py-3.5 pr-2 text-right">
                        <button
                          type="button"
                          onClick={() => initiateCallPatient(patient)}
                          className="rounded-lg border border-[#E8D2C4] bg-[#F5E8E0] px-3 py-1.5 text-xs font-semibold text-[#985F46] transition hover:bg-[#C98263] hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C98263]"
                        >
                          Call
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="flex min-w-0 flex-col justify-between rounded-2xl border border-[#E7E0D9] bg-white p-5 shadow-[0_1px_3px_rgba(41,39,37,.05)] sm:p-6">
          <div>
            <div className="mb-4 flex items-center justify-between gap-2">
              <div>
                <h3 className="text-base font-semibold text-[#292725]">Today's consultations</h3>
                <p className="mt-0.5 text-xs text-[#817A73]">Completed doctor visits</p>
              </div>
              <span className="shrink-0 rounded-full border border-[#C5E3D0] bg-[#DDF2E5] px-2.5 py-1 font-mono text-xs font-semibold text-[#246B45]">
                {displayValue(dailyStats?.consulted, '—')} done
              </span>
            </div>

            {completedConsultations.length === 0 ? (
              <div className="py-10 text-center">
                <CheckCircle2 className="mx-auto mb-2 h-9 w-9 text-[#C5BDB5]" />
                <p className="text-xs font-semibold text-[#625B54]">
                  No consultations completed yet today.
                </p>
                <p className="mt-1 text-[11px] text-[#A39B93]">
                  Completed consultations will appear here.
                </p>
              </div>
            ) : (
              <div className="max-h-72 space-y-3 overflow-y-auto pr-1">
                {completedConsultations.slice(0, 4).map((consultation, index) => (
                  <div
                    key={
                      consultation?.id ||
                      consultation?.consultationId ||
                      consultation?.encounterId ||
                      `${consultation?.patientId || 'consultation'}-${index}`
                    }
                    className="rounded-xl border border-[#E7E0D9] bg-[#F6F3EF]/70 p-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-xs font-semibold text-[#292725]">
                        {displayValue(consultation?.patientName, 'Unnamed patient')}
                      </span>
                      <span className="shrink-0 rounded-md bg-[#DDF2E5] px-1.5 py-0.5 text-[10px] font-semibold text-[#246B45]">
                        Completed
                      </span>
                    </div>
                    <p className="mt-1 line-clamp-2 text-[11px] text-[#625B54]">
                      <span className="font-medium text-[#817A73]">Diagnosis: </span>
                      {displayValue(consultation?.diagnosis, 'Not recorded')}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-1 text-[10px] text-[#817A73]">
                      <span>By: {displayValue(consultation?.doctorName, 'Not recorded')}</span>
                      <span className="font-mono">
                        {displayValue(consultation?.consultationId || consultation?.encounterId)}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <Link
            to="/doctor"
            className="mt-4 inline-flex w-full items-center justify-center rounded-xl border border-[#E7E0D9] px-4 py-2.5 text-xs font-semibold text-[#625B54] transition hover:bg-[#F6F3EF] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C98263]"
          >
            Open doctor desk
          </Link>
        </div>
      </section>
    </div>
  );
}
