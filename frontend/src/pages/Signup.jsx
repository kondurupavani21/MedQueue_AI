import React from 'react';
import { Link } from 'react-router-dom';
import { HeartPulse, ShieldCheck, ArrowLeft } from 'lucide-react';

export default function Signup() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-[#F6F3EF] p-4">
      <section className="w-full max-w-md rounded-3xl border border-[#E7E0D9] bg-white p-8 text-center shadow-[0_12px_36px_rgba(41,39,37,.09)]">
        <div className="mb-5 inline-flex h-16 w-16 items-center justify-center rounded-2xl bg-[#C98263] text-white">
          <HeartPulse className="h-8 w-8" />
        </div>

        <h1 className="text-2xl font-black text-[#292725]">
          MEDQUEUE <span className="text-[#B86F51]">AI</span>
        </h1>

        <div className="mb-4 mt-6 flex justify-center">
          <div className="rounded-2xl border border-[#F0D9AA] bg-[#FFF6D9] p-3 text-[#8A6500]">
            <ShieldCheck className="h-9 w-9" />
          </div>
        </div>

        <h2 className="text-xl font-bold text-[#292725]">
          Staff Registration Restricted
        </h2>

        <p className="mt-3 text-sm leading-6 text-[#817A73]">
          New staff accounts must be created by an authorized system
          administrator. Public self-registration is currently disabled.
        </p>

        <Link
          to="/login"
          className="mt-7 inline-flex items-center justify-center gap-2 rounded-xl bg-[#C98263] px-6 py-3 text-sm font-semibold text-white transition hover:bg-[#B86F51]"
        >
          <ArrowLeft className="h-4 w-4" />
          Return to Sign In
        </Link>
      </section>
    </main>
  );
}
