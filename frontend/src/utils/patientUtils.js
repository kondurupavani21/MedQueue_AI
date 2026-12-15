/**
 * patientUtils.js
 * Helpers for patient ID generation and matching.
 */

// Permanent patient IDs are allocated by the backend only.
// The frontend must never derive or predict a patient_code.

// Clean phone numbers by stripping non-digit characters
export function normalizePhone(phone) {
  if (!phone) return '';
  return String(phone).replace(/\D/g, '');
}

export function findPatientByPhone(patients = [], phone) {
  const cleanTarget = normalizePhone(phone);
  if (!cleanTarget || cleanTarget.length < 5) return null;

  return (
    patients.find((p) => {
      const cleanP = normalizePhone(p.phoneNumber || p.phone);
      if (!cleanP) return false;
      if (cleanP === cleanTarget) return true;
      // Match last 10 digits if numbers have country codes or leading zeros
      if (cleanP.length >= 10 && cleanTarget.length >= 10) {
        return cleanP.slice(-10) === cleanTarget.slice(-10);
      }
      return cleanP.endsWith(cleanTarget) || cleanTarget.endsWith(cleanP);
    }) || null
  );
}
