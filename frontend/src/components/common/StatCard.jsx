import React from 'react';

export default function StatCard({
  title,
  value,
  subtitle,
  icon: Icon,
  variant = 'blue',
  badgeText,
}) {
  // Brand styling replaces the old blue variant. Clinical/status variants
  // remain distinct where they communicate operational meaning.
  const variants = {
    blue: {
      bg: 'bg-[#F5E8E0]',
      text: 'text-[#985F46]',
      border: 'border-[#E8D2C4]',
      badge: 'bg-[#F5E8E0] text-[#85543E]',
      glow: 'group-hover:border-[#D9B39E]',
    },
    amber: {
      bg: 'bg-[#FFF0D5]',
      text: 'text-[#985500]',
      border: 'border-[#F0D9AA]',
      badge: 'bg-[#FFF0D5] text-[#855000]',
      glow: 'group-hover:border-[#E7C98F]',
    },
    rose: {
      bg: 'bg-[#FCE3E1]',
      text: 'text-[#B42318]',
      border: 'border-[#F2C7C3]',
      badge: 'bg-[#FCE3E1] text-[#A51F16]',
      glow: 'group-hover:border-[#E8B0AB]',
    },
    emerald: {
      bg: 'bg-[#DDF2E5]',
      text: 'text-[#246B45]',
      border: 'border-[#C5E3D0]',
      badge: 'bg-[#DDF2E5] text-[#246B45]',
      glow: 'group-hover:border-[#A9D5BA]',
    },
  };

  const style = variants[variant] || variants.blue;

  return (
    <article
      className={`group rounded-2xl border border-[#E7E0D9] bg-white p-5 shadow-[0_1px_3px_rgba(41,39,37,.05)] transition-all duration-200 hover:shadow-[0_8px_24px_rgba(41,39,37,.07)] ${style.glow}`}
    >
      <div className="mb-3 flex items-center justify-between">
        <div className={`rounded-xl border p-3 ${style.bg} ${style.border}`}>
          {Icon && <Icon className={`h-6 w-6 ${style.text}`} aria-hidden="true" />}
        </div>
        {badgeText && (
          <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${style.badge}`}>
            {badgeText}
          </span>
        )}
      </div>

      <div className="space-y-1">
        <p className="text-xs font-semibold uppercase tracking-wider text-[#817A73]">
          {title}
        </p>
        <div className="flex items-baseline gap-2">
          <span className="font-sans text-3xl font-bold tracking-tight text-[#292725]">
            {value}
          </span>
        </div>
        {subtitle && (
          <p className="mt-0.5 text-xs font-normal text-[#817A73]">
            {subtitle}
          </p>
        )}
      </div>
    </article>
  );
}
