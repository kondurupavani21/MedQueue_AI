import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import {
  HeartPulse,
  Mail,
  Lock,
  Eye,
  EyeOff,
  AlertCircle,
  ArrowRight,
  Users,
  Ticket,
} from 'lucide-react';

export default function Login() {
  const navigate = useNavigate();
  const { login, isAuthenticated, loading } = useAuth();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);

  React.useEffect(() => {
    if (!loading && isAuthenticated) {
      navigate('/dashboard', { replace: true });
    }
  }, [isAuthenticated, loading, navigate]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');

    if (!email.trim() || !password) {
      setError('Please fill in both email and password.');
      return;
    }

    setIsSubmitting(true);

    try {
      const result = await login(email.trim(), password);

      if (result.success) {
        navigate('/dashboard', { replace: true });
      } else {
        setError(result.error || 'Invalid credentials.');
      }
    } catch (err) {
      setError(err.message || 'Unable to connect to the authentication server.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <main className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[#F6F3EF] p-4">
      <div className="pointer-events-none absolute -left-28 -top-28 h-80 w-80 rounded-full bg-[#E8D2C4]/45 blur-3xl" />
      <div className="pointer-events-none absolute -bottom-32 -right-24 h-96 w-96 rounded-full bg-[#EEE9E3] blur-3xl" />

      <div className="relative z-10 w-full max-w-md">
        <header className="mb-8 text-center">
          <div className="mb-4 inline-flex h-16 w-16 animate-pulse-subtle items-center justify-center rounded-2xl bg-[#C98263] text-white shadow-[0_8px_22px_rgba(185,111,81,.22)]">
            <HeartPulse className="h-8 w-8" />
          </div>

          <div className="mb-1 flex items-center justify-center gap-2">
            <h1 className="font-sans text-2xl font-black tracking-tight text-[#292725] sm:text-3xl">
              MEDQUEUE
            </h1>
            <span className="rounded-md border border-[#E8D2C4] bg-[#F5E8E0] px-2 py-0.5 font-mono text-xs font-bold tracking-wider text-[#85543E]">
              AI
            </span>
          </div>

          <p className="text-sm text-[#817A73]">
            Smart Patient Prioritization &amp; Outpatient Triage System
          </p>
        </header>

        <section className="rounded-3xl border border-[#E7E0D9] bg-white p-6 shadow-[0_12px_36px_rgba(41,39,37,.09)] sm:p-8">
          <div className="mb-6">
            <p className="mb-2 text-xs font-semibold uppercase tracking-[.14em] text-[#985F46]">
              Staff portal
            </p>
            <h2 className="text-xl font-bold text-[#292725]">Welcome Back</h2>
            <p className="mt-1 text-xs leading-relaxed text-[#817A73]">
              Sign in to access the clinical triage and queue management system.
            </p>
          </div>

          {error && (
            <div className="mb-5 flex items-center gap-2.5 rounded-xl border border-[#F2C7C3] bg-[#FCE3E1] p-3.5 text-xs font-medium text-[#A51F16]" role="alert">
              <AlertCircle className="h-4 w-4 shrink-0 text-[#B42318]" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="staff-email" className="mb-1.5 block text-xs font-semibold text-[#625B54]">
                Email Address
              </label>
              <div className="relative">
                <div className="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3.5 text-[#A39B93]">
                  <Mail className="h-4 w-4" />
                </div>
                <input
                  id="staff-email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="doctor@medqueue.org"
                  autoComplete="username"
                  required
                  disabled={isSubmitting}
                  className="w-full rounded-xl border border-[#D9D1C9] py-2.5 pl-10 pr-4 text-sm text-[#292725] placeholder:text-[#A39B93] transition focus:border-[#C98263] focus:outline-none focus:ring-3 focus:ring-[#C98263]/15 disabled:bg-[#F6F3EF]"
                />
              </div>
            </div>

            <div>
              <label htmlFor="staff-password" className="mb-1.5 block text-xs font-semibold text-[#625B54]">
                Password
              </label>
              <div className="relative">
                <div className="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3.5 text-[#A39B93]">
                  <Lock className="h-4 w-4" />
                </div>
                <input
                  id="staff-password"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  autoComplete="current-password"
                  required
                  disabled={isSubmitting}
                  className="w-full rounded-xl border border-[#D9D1C9] py-2.5 pl-10 pr-11 text-sm text-[#292725] placeholder:text-[#A39B93] transition focus:border-[#C98263] focus:outline-none focus:ring-3 focus:ring-[#C98263]/15 disabled:bg-[#F6F3EF]"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute inset-y-0 right-0 flex items-center pr-3.5 text-[#A39B93] transition hover:text-[#625B54]"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={isSubmitting || loading}
              className="mt-2 flex w-full items-center justify-center gap-2 rounded-xl bg-[#C98263] px-4 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-[#B86F51] disabled:cursor-not-allowed disabled:opacity-60"
            >
              <span>{isSubmitting ? 'Signing In...' : 'Sign In'}</span>
              {!isSubmitting && <ArrowRight className="h-4 w-4" />}
            </button>
          </form>

          <div className="mt-5 border-t border-[#E7E0D9] pt-4 text-center">
            <p className="text-xs text-[#817A73]">
              Staff account access is managed by your system administrator.
            </p>
          </div>

          <div className="my-5 flex items-center gap-3" aria-hidden="true">
            <div className="h-px flex-1 bg-[#E7E0D9]" />
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[#A39B93]">OR</span>
            <div className="h-px flex-1 bg-[#E7E0D9]" />
          </div>

          <Link
            to="/patient-tracking"
            className="group flex w-full items-center gap-3 rounded-2xl border border-[#E8D2C4] bg-[#F5E8E0] p-4 text-left transition hover:border-[#C98263] hover:bg-[#F1DFD4] focus:outline-none focus:ring-3 focus:ring-[#C98263]/20"
          >
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-white text-[#B86F51] shadow-sm">
              <Ticket className="h-5 w-5" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-bold text-[#292725]">Patient Queue Tracking</span>
              <span className="mt-0.5 block text-xs leading-relaxed text-[#817A73]">
                Check your token and live queue status using your Patient ID.
              </span>
            </span>
            <ArrowRight className="h-4 w-4 shrink-0 text-[#B86F51] transition group-hover:translate-x-0.5" />
          </Link>
        </section>

        <footer className="mt-6 text-center text-[11px] text-[#817A73]">
          MedQueue AI • FastAPI Backend • JWT Authentication
        </footer>
      </div>
    </main>
  );
}
