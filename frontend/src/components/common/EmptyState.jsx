import React from 'react';
import { Users, PlusCircle } from 'lucide-react';
import { Link } from 'react-router-dom';

export default function EmptyState({
  icon: Icon = Users,
  title = 'No records found',
  description = 'There are no active records in the system currently.',
  actionText,
  actionLink,
  onAction,
}) {
  const actionClass =
    'inline-flex items-center gap-2 rounded-xl bg-[#C98263] px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-[#B86F51] active:scale-[.98]';

  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-[#D9D1C9] bg-white p-8 text-center sm:p-12">
      <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-[#E8D2C4] bg-[#F5E8E0] text-[#985F46]">
        <Icon className="h-7 w-7" aria-hidden="true" />
      </div>
      <h4 className="mb-1 text-base font-bold text-[#292725]">{title}</h4>
      <p className="mb-5 max-w-sm text-sm leading-relaxed text-[#817A73]">
        {description}
      </p>

      {actionText && actionLink && (
        <Link to={actionLink} className={actionClass}>
          <PlusCircle className="h-4 w-4" />
          {actionText}
        </Link>
      )}

      {actionText && onAction && !actionLink && (
        <button type="button" onClick={onAction} className={actionClass}>
          <PlusCircle className="h-4 w-4" />
          {actionText}
        </button>
      )}
    </div>
  );
}
