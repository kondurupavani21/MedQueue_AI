
import React from 'react';
import { useAuth } from '../context/AuthContext';
import {
  UserCircle,
  Mail,
  Shield,
  Briefcase,
  Award,
} from 'lucide-react';

export default function Profile() {
  const { user } = useAuth();

  const name = user?.name || 'Clinical Staff';
  const email = user?.email || '';
  const role = user?.role || 'Staff';
  const department = user?.department || 'General Medicine';
  const staffId = user?.user_id || user?.id || 'Not assigned';

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-[#292725] tracking-tight">
          Staff Profile & Credentials
        </h2>
        <p className="text-xs text-[#817A73] mt-1">
          View your authenticated clinical identity and assigned permissions.
        </p>
      </div>

      <div className="bg-white rounded-3xl p-6 sm:p-8 border border-[#E7E0D9]/80 shadow-xs space-y-6">
        <div className="flex items-center gap-4 pb-6 border-b border-[#EEE9E3]">
          <div className="w-16 h-16 rounded-2xl bg-[#C98263] text-white flex items-center justify-center font-extrabold text-2xl shadow-md shadow-blue-500/20">
            {name.charAt(0).toUpperCase()}
          </div>

          <div>
            <h3 className="text-xl font-bold text-[#292725]">{name}</h3>
            <div className="flex items-center gap-2 text-xs text-[#817A73] mt-1">
              <span className="px-2 py-0.5 rounded-md bg-[#F5E8E0] text-[#B86F51] font-semibold border border-[#F5E8E0]">
                {role}
              </span>
              <span>•</span>
              <span>{department}</span>
            </div>
          </div>
        </div>

        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Full Name
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#A39B93]">
                  <UserCircle className="w-4 h-4" />
                </div>
                <input
                  type="text"
                  value={name}
                  readOnly
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[#E7E0D9] bg-[#F6F3EF] text-sm text-[#625B54] cursor-not-allowed"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Email Address
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#A39B93]">
                  <Mail className="w-4 h-4" />
                </div>
                <input
                  type="email"
                  value={email}
                  readOnly
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[#E7E0D9] bg-[#F6F3EF] text-sm text-[#625B54] cursor-not-allowed"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Assigned Role
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#A39B93]">
                  <Shield className="w-4 h-4" />
                </div>
                <input
                  type="text"
                  value={role}
                  readOnly
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[#E7E0D9] bg-[#F6F3EF] text-sm text-[#625B54] cursor-not-allowed"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Assigned Department
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#A39B93]">
                  <Briefcase className="w-4 h-4" />
                </div>
                <input
                  type="text"
                  value={department}
                  readOnly
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[#E7E0D9] bg-[#F6F3EF] text-sm text-[#625B54] cursor-not-allowed"
                />
              </div>
            </div>

            <div className="sm:col-span-2">
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Backend Staff ID
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#A39B93]">
                  <Award className="w-4 h-4" />
                </div>
                <input
                  type="text"
                  value={staffId}
                  readOnly
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-[#E7E0D9] bg-[#F6F3EF] text-sm text-[#625B54] cursor-not-allowed font-mono"
                />
              </div>
            </div>
          </div>

          <p className="text-xs text-[#817A73] pt-4 border-t border-[#EEE9E3]">
            Account identity and permissions are managed by the backend.
            Contact your system administrator for changes.
          </p>
        </div>
      </div>
    </div>
  );
}
