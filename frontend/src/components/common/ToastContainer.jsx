import React from 'react';
import { useApp } from '../../context/AppContext';
import { CheckCircle2, AlertCircle, Info, X } from 'lucide-react';

export default function ToastContainer() {
  const { toasts, removeToast } = useApp();

  if (!toasts || toasts.length === 0) return null;

  return (
    <div
      className="pointer-events-none fixed bottom-5 right-5 z-50 flex w-[calc(100%-2.5rem)] max-w-md flex-col gap-2.5"
      aria-live="polite"
      aria-atomic="false"
    >
      {toasts.map((toast) => {
        let style = 'border-[#C5E3D0] bg-[#F0F8F2] text-[#246B45]';
        let Icon = CheckCircle2;
        let iconStyle = 'text-[#246B45]';

        if (toast.type === 'error') {
          style = 'border-[#F2C7C3] bg-[#FCE3E1] text-[#A51F16]';
          Icon = AlertCircle;
          iconStyle = 'text-[#B42318]';
        } else if (toast.type === 'info') {
          style = 'border-[#E8D2C4] bg-[#F5E8E0] text-[#85543E]';
          Icon = Info;
          iconStyle = 'text-[#985F46]';
        }

        return (
          <div
            key={toast.id}
            className={`pointer-events-auto flex items-center justify-between gap-3 rounded-xl border p-3.5 shadow-[0_8px_24px_rgba(41,39,37,.1)] backdrop-blur-sm transition-all duration-300 animate-in fade-in slide-in-from-bottom-3 ${style}`}
            role="status"
          >
            <div className="flex min-w-0 items-center gap-3">
              <Icon className={`h-5 w-5 shrink-0 ${iconStyle}`} aria-hidden="true" />
              <p className="text-sm font-medium leading-snug">{toast.message}</p>
            </div>
            <button
              type="button"
              onClick={() => removeToast(toast.id)}
              className="shrink-0 rounded-lg p-1 text-[#817A73] transition hover:bg-black/5 hover:text-[#292725]"
              aria-label="Dismiss notification"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
