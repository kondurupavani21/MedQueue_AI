import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowLeft,
  Clock3,
  DoorOpen,
  LoaderCircle,
  RefreshCw,
  Search,
  ShieldCheck,
  Ticket,
  Users,
} from 'lucide-react';
import api from '../services/api';

const STATUS_META = {
  WAITING: {
    label: 'Waiting',
    description: 'Please remain in the waiting area. Your queue status will update automatically.',
    className: 'border-[#E8D2A8] bg-[#FFF6D9] text-[#8A6500]',
  },
  CALLED: {
    label: 'Called',
    description: 'Your token has been called. Please proceed to the assigned room.',
    className: 'border-[#E8D2C4] bg-[#F5E8E0] text-[#85543E]',
  },
  IN_CONSULTATION: {
    label: 'In Consultation',
    description: 'Your consultation is currently in progress.',
    className: 'border-[#D9D1C9] bg-[#EEE9E3] text-[#625B54]',
  },
  COMPLETED: {
    label: 'Completed',
    description: 'Your queue visit has been marked as completed.',
    className: 'border-[#B9DDC5] bg-[#DDF2E5] text-[#246B45]',
  },
};

function formatStatus(status) {
  return STATUS_META[String(status || '').toUpperCase()] || {
    label: String(status || 'Status unavailable').replaceAll('_', ' '),
    description: 'Please contact the reception desk if you need assistance.',
    className: 'border-[#E7E0D9] bg-[#EEEAE5] text-[#625B54]',
  };
}

export default function PatientQueueTracking() {
  const [patientId, setPatientId] = useState('');
  const [searchedId, setSearchedId] = useState('');
  const [tracking, setTracking] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [lastUpdated, setLastUpdated] = useState(null);
  const requestInFlight = useRef(false);

  const loadTracking = useCallback(async (id, showLoader = false) => {
    if (!id || requestInFlight.current) return;
    requestInFlight.current = true;
    if (showLoader) setLoading(true);
    try {
      const result = await api.getPatientQueueTracking(id);
      setTracking(result);
      setError('');
      setLastUpdated(new Date());
    } catch (err) {
      if (showLoader) {
        setTracking(null);
        setError(
          err.message?.includes('404')
            ? 'No queue record was found for this Patient ID today. Please check the ID or contact reception.'
            : (err.message || 'Unable to retrieve your queue status. Please try again.')
        );
      }
    } finally {
      requestInFlight.current = false;
      if (showLoader) setLoading(false);
    }
  }, []);

  const handleSubmit = async (event) => {
    event.preventDefault();
    const normalizedId = patientId.trim().toUpperCase();
    if (!normalizedId) {
      setError('Please enter your Patient ID.');
      return;
    }
    setSearchedId(normalizedId);
    setTracking(null);
    setError('');
    await loadTracking(normalizedId, true);
  };

  useEffect(() => {
    if (!searchedId) return undefined;
    const intervalId = window.setInterval(() => {
      loadTracking(searchedId, false);
    }, 10000);
    return () => window.clearInterval(intervalId);
  }, [searchedId, loadTracking]);

  const status = tracking ? formatStatus(tracking.queue_status) : null;
  const isWaiting = String(tracking?.queue_status || '').toUpperCase() === 'WAITING';
  const showRoom = ['CALLED', 'IN_CONSULTATION'].includes(
    String(tracking?.queue_status || '').toUpperCase()
  );

  return (
    <main className="min-h-screen bg-[#F6F3EF] px-4 py-8 sm:py-12">
      <div className="mx-auto w-full max-w-xl">
        <header className="mb-7 text-center">
          <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-[#C98263] text-white shadow-[0_8px_22px_rgba(185,111,81,.22)]">
            <Ticket className="h-7 w-7" />
          </div>
          <h1 className="text-2xl font-black tracking-tight text-[#292725]">Patient Queue Tracking</h1>
          <p className="mt-2 text-sm text-[#817A73]">
            View your token and current queue status.
          </p>
        </header>

        <section className="rounded-3xl border border-[#E7E0D9] bg-white p-5 shadow-[0_12px_36px_rgba(41,39,37,.08)] sm:p-7">
          <form onSubmit={handleSubmit} className="space-y-3">
            <label htmlFor="patient-tracking-id" className="block text-sm font-semibold text-[#625B54]">
              Patient ID
            </label>
            <div className="relative">
              <Ticket className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#A39B93]" />
              <input
                id="patient-tracking-id"
                type="text"
                value={patientId}
                onChange={(event) => setPatientId(event.target.value)}
                placeholder="e.g. P1001"
                autoComplete="off"
                autoCapitalize="characters"
                maxLength={32}
                required
                className="w-full rounded-xl border border-[#D9D1C9] py-3 pl-10 pr-4 text-sm font-medium uppercase text-[#292725] placeholder:normal-case placeholder:text-[#A39B93] focus:border-[#C98263] focus:outline-none focus:ring-3 focus:ring-[#C98263]/15"
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#C98263] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[#B86F51] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {loading ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
              {loading ? 'Checking queue...' : 'View My Queue'}
            </button>
          </form>

          {error && (
            <div role="alert" className="mt-5 rounded-xl border border-[#F2C7C3] bg-[#FCE3E1] p-3 text-sm text-[#A51F16]">
              {error}
            </div>
          )}

          {tracking && (
            <div className="mt-6 border-t border-[#E7E0D9] pt-6">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-[#817A73]">Your token</p>
                  <p className="mt-1 text-3xl font-black tracking-tight text-[#292725]">
                    {tracking.token_number || '—'}
                  </p>
                </div>
                <span className={`inline-flex rounded-full border px-3 py-1.5 text-xs font-bold ${status.className}`}>
                  {status.label}
                </span>
              </div>

              <p className="mt-4 rounded-xl bg-[#F6F3EF] p-3 text-sm leading-relaxed text-[#625B54]">
                {status.description}
              </p>

              <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
                {isWaiting && (
                  <>
                    <div className="rounded-xl border border-[#E7E0D9] p-4">
                      <div className="flex items-center gap-2 text-[#817A73]">
                        <Users className="h-4 w-4" />
                        <span className="text-xs font-medium">Your queue position</span>
                      </div>
                      <p className="mt-2 text-2xl font-bold tabular-nums text-[#292725]">
                        {tracking.current_position ?? '—'}
                      </p>
                    </div>
                    <div className="rounded-xl border border-[#E7E0D9] p-4">
                      <div className="flex items-center gap-2 text-[#817A73]">
                        <Clock3 className="h-4 w-4" />
                        <span className="text-xs font-medium">Patients ahead</span>
                      </div>
                      <p className="mt-2 text-2xl font-bold tabular-nums text-[#292725]">
                        {tracking.patients_ahead ?? 0}
                      </p>
                    </div>
                  </>
                )}
                {tracking.department && (
                  <div className="rounded-xl border border-[#E7E0D9] p-4">
                    <p className="text-xs font-medium text-[#817A73]">Department</p>
                    <p className="mt-2 text-sm font-semibold text-[#292725]">{tracking.department}</p>
                  </div>
                )}
                {showRoom && tracking.assigned_room && (
                  <div className="rounded-xl border border-[#E7E0D9] p-4">
                    <div className="flex items-center gap-2 text-[#817A73]">
                      <DoorOpen className="h-4 w-4" />
                      <span className="text-xs font-medium">Assigned room</span>
                    </div>
                    <p className="mt-2 text-sm font-semibold text-[#292725]">{tracking.assigned_room}</p>
                  </div>
                )}
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#817A73]">
                <span className="inline-flex items-center gap-1.5">
                  <RefreshCw className="h-3 w-3" />
                  Automatically refreshes every 10 seconds
                </span>
                {lastUpdated && <span>Updated {lastUpdated.toLocaleTimeString()}</span>}
              </div>
            </div>
          )}
        </section>

        <div className="mt-5 flex items-start gap-2 rounded-xl border border-[#E7E0D9] bg-white/70 p-3 text-xs leading-relaxed text-[#817A73]">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[#B86F51]" />
          <p>This page displays only the queue information associated with the Patient ID entered. It does not show medical records or other patients' details.</p>
        </div>

        <div className="mt-6 text-center">
          <Link to="/login" className="inline-flex items-center gap-2 text-sm font-semibold text-[#985F46] transition hover:text-[#704631]">
            <ArrowLeft className="h-4 w-4" />
            Back to Login
          </Link>
        </div>
        <footer className="mt-6 text-center text-[11px] text-[#A39B93]">
          MedQueue AI • Patient Queue Portal
        </footer>
      </div>
    </main>
  );
}
