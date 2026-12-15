import React from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import {
  LayoutDashboard,
  UserPlus,
  ListOrdered,
  History,
  Stethoscope,
  ClipboardList,
  UserCircle,
  LogOut,
  HeartPulse,
  ChevronRight,
  ShieldCheck,
  X,
} from 'lucide-react';

const NAV_ITEMS = [
  { name: 'Dashboard', path: '/dashboard', icon: LayoutDashboard },
  { name: 'Patient Registration', path: '/patients/register', icon: UserPlus },
  { name: 'Priority Queue', path: '/priority-queue', icon: ListOrdered },
  { name: 'Patient History', path: '/patients/history', icon: History },
  { name: 'Doctor Dashboard', path: '/doctor', icon: Stethoscope },
  { name: 'Consultation', path: '/consultation', icon: ClipboardList },
  { name: 'Profile', path: '/profile', icon: UserCircle },
];

export default function Sidebar({ mobileOpen, onCloseMobile }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  const displayName = user?.name || user?.full_name || 'Staff Member';
  const initials = displayName.charAt(0).toUpperCase();

  return (
    <>
      {mobileOpen && (
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Close navigation"
          className="fixed inset-0 z-40 bg-[#292725]/35 backdrop-blur-[2px] lg:hidden"
        />
      )}

      <aside
        aria-label="Main navigation"
        className={`fixed inset-y-0 left-0 z-50 flex w-72 flex-col border-r border-[#D9D1C9] bg-[#EEE9E3] text-[#292725] transition-transform duration-300 ease-in-out lg:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {/* Brand */}
        <div className="flex items-center justify-between border-b border-[#D9D1C9] px-5 py-5">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#C98263] text-white shadow-sm">
              <HeartPulse className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-1.5">
                <span className="truncate text-[17px] font-extrabold tracking-tight text-[#292725]">
                  MEDQUEUE
                </span>
                <span className="rounded-md border border-[#D9B6A4] bg-[#F5E8E0] px-1.5 py-0.5 text-[10px] font-bold tracking-wide text-[#8E563E]">
                  AI
                </span>
              </div>
              <p className="mt-0.5 text-[11px] font-medium tracking-wide text-[#817A73]">
                OPD prioritization
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Close navigation menu"
            className="rounded-lg p-1.5 text-[#817A73] transition hover:bg-[#E4DDD5] hover:text-[#292725] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#B86F51] lg:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Workspace descriptor — deliberately not a live-system health claim. */}
        <div className="border-b border-[#D9D1C9] px-5 py-4">
          <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[#A39B93]">
            Workspace
          </p>
          <div className="mt-2 flex items-center gap-2 text-xs font-medium text-[#625B54]">
            <span className="h-1.5 w-1.5 rounded-full bg-[#C98263]" />
            Outpatient care operations
          </div>
        </div>

        {/* Navigation */}
        <nav
          aria-label="Primary"
          className="flex-1 space-y-1 overflow-y-auto px-3 py-5"
        >
          <p className="mb-3 px-3 text-[10px] font-semibold uppercase tracking-[0.14em] text-[#A39B93]">
            Main menu
          </p>

          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;

            return (
              <NavLink
                key={item.path}
                to={item.path}
                onClick={onCloseMobile}
                className={({ isActive }) =>
                  `group flex items-center justify-between rounded-xl px-3.5 py-2.5 text-sm transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#B86F51] ${
                    isActive
                      ? 'bg-[#C98263] font-semibold text-white shadow-sm'
                      : 'font-medium text-[#625B54] hover:bg-[#E4DDD5] hover:text-[#292725]'
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <span className="flex min-w-0 items-center gap-3">
                      <Icon
                        aria-hidden="true"
                        className={`h-[18px] w-[18px] shrink-0 ${
                          isActive
                            ? 'text-white'
                            : 'text-[#817A73] group-hover:text-[#8E563E]'
                        }`}
                      />
                      <span className="truncate">{item.name}</span>
                    </span>
                    {isActive && (
                      <ChevronRight
                        aria-hidden="true"
                        className="h-4 w-4 shrink-0 text-white/85"
                      />
                    )}
                  </>
                )}
              </NavLink>
            );
          })}
        </nav>

        {/* Staff identity and logout */}
        <div className="border-t border-[#D9D1C9] bg-[#E9E3DC] p-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[#D9B6A4] bg-[#F5E8E0] text-sm font-bold text-[#8E563E]">
              {initials}
            </div>

            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-semibold text-[#292725]">
                {displayName}
              </p>
              <div className="mt-1 flex items-center gap-1.5 text-[11px] text-[#817A73]">
                <ShieldCheck className="h-3 w-3 shrink-0 text-[#547C86]" />
                <span className="truncate">{user?.role || 'Staff'}</span>
              </div>
            </div>

            <button
              type="button"
              onClick={handleLogout}
              title="Logout"
              aria-label="Logout"
              className="rounded-lg p-2 text-[#817A73] transition hover:bg-[#FCE3E1] hover:text-[#B42318] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#B86F51]"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>
    </>
  );
}
