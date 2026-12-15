import React from 'react';
import { useApp } from '../../context/AppContext';
import { Activity, AlertTriangle, CheckCircle2, CircleHelp } from 'lucide-react';

function safeCount(value) {
  const count = Number(value);
  return Number.isFinite(count) && count >= 0 ? Math.floor(count) : 0;
}

export default function QueueSeverityOverview() {
  const { queueSeverityCounts } = useApp();

  const high = safeCount(queueSeverityCounts?.high);
  const medium = safeCount(queueSeverityCounts?.medium);
  const low = safeCount(queueSeverityCounts?.low);
  const total = safeCount(queueSeverityCounts?.total);

  // Percentages are based on the three available severity buckets.
  // This avoids implying that they necessarily cover every active entry.
  const classifiedTotal = high + medium + low;
  const unclassified = Math.max(0, total - classifiedTotal);
  const percentage = (count) =>
    classifiedTotal > 0 ? Math.round((count / classifiedTotal) * 100) : 0;

  const highPct = percentage(high);
  const mediumPct = percentage(medium);
  const lowPct = percentage(low);

  const segments = [
    { key: 'high', count: high, color: 'bg-[#D97757]', label: 'HIGH' },
    { key: 'medium', count: medium, color: 'bg-[#D6A64B]', label: 'MEDIUM' },
    { key: 'low', count: low, color: 'bg-[#6B9B7B]', label: 'LOW' },
  ];

  return (
    <section className="flex h-full flex-col justify-between rounded-2xl border border-[#E7E0D9] bg-white p-5 shadow-[0_1px_3px_rgba(41,39,37,.05)] sm:p-6">
      <div>
        <div className="mb-5 flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-[#E7E0D9] bg-[#F6F3EF] text-[#985F46]">
              <Activity className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <h4 className="text-sm font-semibold text-[#292725]">Queue overview</h4>
              <p className="mt-0.5 text-xs text-[#817A73]">Clinical severity distribution</p>
            </div>
          </div>
          <span className="shrink-0 rounded-full border border-[#E7E0D9] bg-[#F6F3EF] px-2.5 py-1 font-mono text-xs font-semibold tabular-nums text-[#625B54]">
            {total} active
          </span>
        </div>

        <div
          className="mb-5 flex h-3 w-full overflow-hidden rounded-full border border-[#E7E0D9] bg-[#EEEAE5] p-0.5"
          role="img"
          aria-label={`Severity distribution among ${classifiedTotal} classified patients: ${high} high, ${medium} medium, ${low} low`}
        >
          {classifiedTotal === 0 ? (
            <div className="h-full w-full rounded-full bg-[#EEEAE5]" />
          ) : (
            segments.map((segment) =>
              segment.count > 0 ? (
                <div
                  key={segment.key}
                  className={`h-full ${segment.color} ${segment.key === 'high' ? 'rounded-l-full' : ''} ${segment.key === 'low' && unclassified === 0 ? 'rounded-r-full' : ''}`}
                  style={{ width: `${(segment.count / classifiedTotal) * 100}%` }}
                  title={`${segment.label}: ${segment.count} (${percentage(segment.count)}% of classified)`}
                />
              ) : null
            )
          )}
        </div>

        <div className="space-y-2.5">
          <div className="flex items-center justify-between gap-3 rounded-xl border border-[#F0D7AE] bg-[#FFF0D5]/60 p-3">
            <div className="flex items-center gap-2.5">
              <AlertTriangle className="h-4 w-4 shrink-0 text-[#985500]" />
              <span className="text-xs font-semibold text-[#76501B]">HIGH severity</span>
            </div>
            <div className="flex items-baseline gap-2">
              <span className="text-sm font-bold tabular-nums text-[#985500]">{high}</span>
              <span className="font-mono text-[10px] text-[#A87937]">({highPct}%)</span>
            </div>
          </div>

          <div className="flex items-center justify-between gap-3 rounded-xl border border-[#EADFAE] bg-[#FFF6D9]/60 p-3">
            <div className="flex items-center gap-2.5">
              <Activity className="h-4 w-4 shrink-0 text-[#8A6500]" />
              <span className="text-xs font-semibold text-[#725600]">MEDIUM severity</span>
            </div>
            <div className="flex items-baseline gap-2">
              <span className="text-sm font-bold tabular-nums text-[#8A6500]">{medium}</span>
              <span className="font-mono text-[10px] text-[#A18A39]">({mediumPct}%)</span>
            </div>
          </div>

          <div className="flex items-center justify-between gap-3 rounded-xl border border-[#C5E3D0] bg-[#DDF2E5]/60 p-3">
            <div className="flex items-center gap-2.5">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-[#246B45]" />
              <span className="text-xs font-semibold text-[#246B45]">LOW severity</span>
            </div>
            <div className="flex items-baseline gap-2">
              <span className="text-sm font-bold tabular-nums text-[#246B45]">{low}</span>
              <span className="font-mono text-[10px] text-[#54856A]">({lowPct}%)</span>
            </div>
          </div>

          {unclassified > 0 && (
            <div className="flex items-center justify-between gap-3 rounded-xl border border-[#E7E0D9] bg-[#EEEAE5]/70 p-3">
              <div className="flex items-center gap-2.5">
                <CircleHelp className="h-4 w-4 shrink-0 text-[#625B54]" />
                <span className="text-xs font-semibold text-[#625B54]">Severity unavailable</span>
              </div>
              <span className="text-sm font-bold tabular-nums text-[#625B54]">{unclassified}</span>
            </div>
          )}
        </div>

        <p className="mt-3 text-[10px] leading-relaxed text-[#817A73]">
          Percentages use patients represented in the three available severity categories.
          {unclassified > 0 ? ' Patients without a category are shown separately.' : ''}
        </p>
      </div>

      <p className="mt-4 border-t border-[#E7E0D9] pt-3 text-center text-[11px] text-[#817A73]">
        Queue counts reflect the latest application state.
      </p>
    </section>
  );
}
