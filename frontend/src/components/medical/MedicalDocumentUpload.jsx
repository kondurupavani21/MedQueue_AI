import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Upload,
  FileText,
  CheckCircle2,
  AlertTriangle,
  RotateCcw,
  Eye,
  Download,
  X,
  ShieldCheck,
  ShieldAlert,
  Building2,
  User,
  AlertCircle,
} from 'lucide-react';
import api from '../../services/api';

const DOCUMENT_CATEGORIES = [
  { value: 'PRESCRIPTION', label: '1. Prescription' },
  { value: 'LAB_REPORT', label: '2. Laboratory Report' },
  { value: 'RADIOLOGY_REPORT', label: '3. Radiology / Imaging Report' },
  { value: 'DISCHARGE_SUMMARY', label: '4. Discharge Summary' },
  { value: 'CONSULTATION_NOTE', label: '5. Consultation Notes' },
  { value: 'EMR_EXPORT', label: '6. Electronic Medical Record (EMR) Export' },
  { value: 'OTHER', label: '7. Other Medical Document' },
];

export default function MedicalDocumentUpload({
  patientCode,
  encounterId = null,
  readOnly = false,
  canVerify = true,
  onDocumentUploaded = null,
  onDocumentVerified = null,
}) {
  const fileInputRef = useRef(null);
  const patientCodeRef = useRef(patientCode);
  const documentRequestRef = useRef(0);
  const previewRequestRef = useRef(0);
  patientCodeRef.current = patientCode;

  // Upload Form State
  const [selectedFile, setSelectedFile] = useState(null);
  const [category, setCategory] = useState('PRESCRIPTION');
  const [sourceFacility, setSourceFacility] = useState('');
  const [sourceDoctor, setSourceDoctor] = useState('');
  const [isDragging, setIsDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadError, setUploadError] = useState('');
  const [uploadSuccess, setUploadSuccess] = useState('');

  // Keep the patient key with the result so a previous patient's documents
  // are never rendered while a new patient's request is pending.
  const [documentList, setDocumentList] = useState({
    patientCode: null,
    items: [],
  });
  const documents =
    documentList.patientCode === patientCode
      ? documentList.items
      : [];
  const [isLoadingDocs, setIsLoadingDocs] = useState(false);

  // Preview & Verification Modal State
  const [previewDoc, setPreviewDoc] = useState(null);
  const [previewContent, setPreviewContent] = useState(null);
  const [isLoadingPreview, setIsLoadingPreview] = useState(false);
  const [verificationNotes, setVerificationNotes] = useState('');
  const [isVerifying, setIsVerifying] = useState(false);
  const [identityConfirmed, setIdentityConfirmed] = useState(false);
  const [fieldCorrections, setFieldCorrections] = useState({});
  const [medicationCorrections, setMedicationCorrections] = useState({});
  const [labCorrections, setLabCorrections] = useState({});

  // Load documents for the selected patient. The callback captures the patient
  // code used for the request, and the result remains tagged with that code.
  const loadDocuments = useCallback(
    async ({ showLoading = true } = {}) => {
      if (!patientCode || patientCodeRef.current !== patientCode) return;

      const requestId = ++documentRequestRef.current;
      if (showLoading) setIsLoadingDocs(true);

      try {
        const docs = await api.getPatientDocuments(patientCode);
        if (
          requestId !== documentRequestRef.current ||
          patientCodeRef.current !== patientCode
        ) return;
        setDocumentList({
          patientCode,
          items: Array.isArray(docs)
            ? docs.filter((doc) => doc?.patient_code === patientCode)
            : [],
        });
      } catch (err) {
        if (requestId !== documentRequestRef.current) return;
        console.warn('Failed to fetch patient documents:', err?.message || err);
      } finally {
        if (requestId === documentRequestRef.current && showLoading) {
          setIsLoadingDocs(false);
        }
      }
    },
    [patientCode]
  );

  useEffect(() => {
    // Invalidate any in-flight preview from the previously selected patient.
    previewRequestRef.current += 1;
  }, [patientCode]);

  useEffect(() => {
    const requestedPatientCode = patientCode;
    const requestId = ++documentRequestRef.current;
    if (!requestedPatientCode) return undefined;

    // Defer the request so the effect itself does not synchronously update state.
    Promise.resolve()
      .then(() => api.getPatientDocuments(requestedPatientCode))
      .then((docs) => {
        if (
          requestId !== documentRequestRef.current ||
          patientCodeRef.current !== requestedPatientCode
        ) return;
        setDocumentList({
          patientCode: requestedPatientCode,
          items: Array.isArray(docs)
            ? docs.filter((doc) => doc?.patient_code === requestedPatientCode)
            : [],
        });
      })
      .catch((err) => {
        if (requestId === documentRequestRef.current) {
          console.warn('Failed to fetch patient documents:', err?.message || err);
        }
      });

    return () => {
      if (documentRequestRef.current === requestId) {
        documentRequestRef.current += 1;
      }
    };
  }, [patientCode]);

  // Handle Drag & Drop
  const handleDragOver = (e) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (e) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      handleFileSelected(e.dataTransfer.files[0]);
    }
  };

  const handleFileChange = (e) => {
    if (e.target.files && e.target.files.length > 0) {
      handleFileSelected(e.target.files[0]);
    }
  };

  const handleFileSelected = (file) => {
    setUploadError('');
    setUploadSuccess('');

    // Client-side extension validation
    const allowed = ['.pdf', '.png', '.jpg', '.jpeg', '.txt'];
    const name = file.name.toLowerCase();
    const isAllowed = allowed.some((ext) => name.endsWith(ext));
    if (!isAllowed) {
      setUploadError('Unsupported file format. Please upload a PDF, PNG, JPG/JPEG, or TXT file.');
      return;
    }

    // Size limit check (15 MB)
    if (file.size > 15 * 1024 * 1024) {
      setUploadError('File size exceeds the 15 MB maximum limit.');
      return;
    }

    setSelectedFile(file);
  };

  const handleUploadSubmit = async (e) => {
    e?.preventDefault();
    if (!selectedFile || !patientCode) return;

    setIsUploading(true);
    setUploadError('');
    setUploadSuccess('');

    try {
      const resp = await api.uploadDocument(patientCode, selectedFile, category, {
        document_category: category,
        encounter_id: encounterId,
        source_facility: sourceFacility.trim() || null,
        source_doctor: sourceDoctor.trim() || null,
      });

      const ocrStatus = String(resp.ocr_processing_status || 'UNKNOWN').toUpperCase();
      setUploadSuccess(
        ocrStatus === 'EXTRACTED' || ocrStatus === 'COMPLETED'
          ? `Uploaded "${selectedFile.name}". OCR status: ${ocrStatus}. Please review extracted information.`
          : `Uploaded "${selectedFile.name}", but OCR status is ${ocrStatus}. Review the error details or retry extraction.`
      );
      setSelectedFile(null);
      setSourceFacility('');
      setSourceDoctor('');
      if (fileInputRef.current) fileInputRef.current.value = '';

      await loadDocuments();
      if (onDocumentUploaded) onDocumentUploaded(resp);
    } catch (err) {
      setUploadError(err.message || 'Document upload and OCR processing failed.');
    } finally {
      setIsUploading(false);
    }
  };

  // Inspect & Preview Document
  const handleOpenPreview = async (doc) => {
    if (!doc?.document_id || doc.patient_code !== patientCode) return;

    const targetPatientCode = patientCode;
    const requestId = ++previewRequestRef.current;
    setPreviewDoc(doc);
    setPreviewContent(null);
    setIsLoadingPreview(true);
    setVerificationNotes(doc.reviewer_notes || '');
    setFieldCorrections({});
    setMedicationCorrections({});
    setLabCorrections({});
    setIdentityConfirmed(false);

    try {
      const content = await api.getDocumentContent(doc.document_id);
      if (
        requestId !== previewRequestRef.current ||
        patientCodeRef.current !== targetPatientCode
      ) return;

      setPreviewContent(content);
      const merged = { ...doc, ...content };
      setPreviewDoc(merged);
      setFieldCorrections(
        Object.fromEntries((merged.extracted_fields || []).map((field, index) => [
          `${field.field_name}:${index}`,
          field.corrected_value ?? field.extracted_value ?? '',
        ]))
      );
      setMedicationCorrections(
        Object.fromEntries((merged.extracted_medications || []).map((medication, index) => [
          String(index),
          medication.corrected_medicine_name ?? medication.medicine_name ?? '',
        ]))
      );
      setLabCorrections(
        Object.fromEntries((merged.extracted_labs || []).map((lab, index) => [
          String(index),
          {
            test_name: lab.corrected_test_name ?? lab.test_name ?? '',
            result_value: lab.corrected_result_value ?? lab.result_value ?? '',
            unit: lab.corrected_unit ?? lab.unit ?? '',
            reference_range: lab.corrected_reference_range ?? lab.reference_range ?? '',
          },
        ]))
      );
    } catch {
      if (
        requestId !== previewRequestRef.current ||
        patientCodeRef.current !== targetPatientCode
      ) return;
      const fallback = {
        extracted_text: doc.extracted_text || 'Content preview could not be loaded.',
        extracted_fields: doc.extracted_fields || [],
        extracted_labs: doc.extracted_labs || [],
        extracted_medications: doc.extracted_medications || [],
      };
      setPreviewContent(fallback);
      setPreviewDoc({ ...doc, ...fallback });
      setFieldCorrections(
        Object.fromEntries((fallback.extracted_fields || []).map((field, index) => [
          `${field.field_name}:${index}`,
          field.corrected_value ?? field.extracted_value ?? '',
        ]))
      );
      setMedicationCorrections(
        Object.fromEntries((fallback.extracted_medications || []).map((medication, index) => [
          String(index),
          medication.corrected_medicine_name ?? medication.medicine_name ?? '',
        ]))
      );
      setLabCorrections(
        Object.fromEntries((fallback.extracted_labs || []).map((lab, index) => [
          String(index),
          {
            test_name: lab.corrected_test_name ?? lab.test_name ?? '',
            result_value: lab.corrected_result_value ?? lab.result_value ?? '',
            unit: lab.corrected_unit ?? lab.unit ?? '',
            reference_range: lab.corrected_reference_range ?? lab.reference_range ?? '',
          },
        ]))
      );
    } finally {
      if (
        requestId === previewRequestRef.current &&
        patientCodeRef.current === targetPatientCode
      ) setIsLoadingPreview(false);
    }
  };


  const handleClosePreview = () => {
    previewRequestRef.current += 1;
    setPreviewDoc(null);
    setPreviewContent(null);
    setFieldCorrections({});
    setMedicationCorrections({});
    setLabCorrections({});
    setIdentityConfirmed(false);
    setIsLoadingPreview(false);
  };

  // Verify Document Action
  const handleVerify = async (status) => {
    if (!previewDoc || previewDoc.patient_code !== patientCode) return;
    const reviewedDocumentId = previewDoc.document_id;
    const targetPatientCode = patientCode;
    setIsVerifying(true);
    try {
      const reviewedFields = (previewDoc.extracted_fields || []).map((field, index) => ({
        ...field,
        corrected_value: fieldCorrections[`${field.field_name}:${index}`] ?? field.corrected_value ?? field.extracted_value,
      }));
      const reviewedValue = (field) => String(field.corrected_value ?? field.extracted_value ?? '').trim();

      const confirmedConditions = reviewedFields
        .filter((field) => field.field_name === 'condition')
        .map(reviewedValue)
        .filter(Boolean);

      const confirmedMeds = (previewDoc.extracted_medications || [])
        .map((medication, index) => String(
          medicationCorrections[String(index)] ??
          medication.corrected_medicine_name ??
          medication.medicine_name ??
          ''
        ).trim())
        .filter(Boolean);

      const confirmedAllergies = reviewedFields
        .filter((field) => field.field_name === 'allergy')
        .map(reviewedValue)
        .filter(Boolean);

      const field_corrections = Object.fromEntries(
        reviewedFields.map((field, index) => [
          `${field.field_name}:${index}`,
          reviewedValue(field),
        ])
      );

      const lab_corrections = Object.fromEntries(
        Object.entries(labCorrections).map(([index, values]) => [index, {
          test_name: String(values.test_name ?? '').trim(),
          result_value: String(values.result_value ?? '').trim(),
          unit: String(values.unit ?? '').trim(),
          reference_range: String(values.reference_range ?? '').trim(),
        }])
      );

      await api.verifyDocument(reviewedDocumentId, {
        verification_status: status,
        reviewer_notes: verificationNotes.trim() || (status === 'VERIFIED' ? 'Approved by attending clinician' : 'Rejected upon review'),
        verified_conditions: confirmedConditions,
        verified_medications: confirmedMeds,
        verified_allergies: confirmedAllergies,
        confirm_patient_identity: status === 'VERIFIED' && identityConfirmed,
        field_corrections,
        medication_corrections: medicationCorrections,
        lab_corrections,
      });

      if (patientCodeRef.current !== targetPatientCode) return;
      await loadDocuments();
      if (patientCodeRef.current === targetPatientCode) {
        handleClosePreview();
        if (onDocumentVerified) onDocumentVerified(reviewedDocumentId, status);
      }
    } catch (err) {
      if (patientCodeRef.current === targetPatientCode) {
        alert(`Verification failed: ${err.message}`);
      }
    } finally {
      if (patientCodeRef.current === targetPatientCode) setIsVerifying(false);
    }
  };

  // Authenticated download; the API returns a Blob rather than exposing a token in a URL.
  const handleDownload = async (doc) => {
    if (!doc?.document_id || doc.patient_code !== patientCode) return;
    try {
      const blob = await api.downloadDocument(doc.document_id);
      const objectUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = doc.filename || `${doc.document_id}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => window.URL.revokeObjectURL(objectUrl), 1000);
    } catch (err) {
      alert(`Document download failed: ${err.message}`);
    }
  };

  // Reprocess / Retry OCR
  const handleReprocess = async (doc) => {
    if (!doc?.document_id || doc.patient_code !== patientCode || doc.verification_status === 'VERIFIED') return;
    try {
      await api.reprocessDocument(doc.document_id, 'AUTO');
      await loadDocuments();
    } catch (err) {
      alert(`Retry OCR failed: ${err.message}`);
    }
  };

  return (
    <div className="space-y-6">
      {/* SECTION 1: UPLOAD CARD */}
      {!readOnly && (
        <div className="bg-white rounded-2xl p-6 border border-[#E7E0D9]/90 shadow-xs space-y-4">
          <div className="flex items-center gap-2 pb-3 border-b border-[#EEE9E3]">
            <Upload className="w-4 h-4 text-[#C98263]" />
            <h3 className="text-sm font-bold text-[#292725]">
              Upload Previous Medical Records (Prescriptions, Labs, Scans)
            </h3>
          </div>

          <p className="text-xs text-[#817A73]">
            Upload patient-carried records from external clinics or hospitals. The system automatically performs direct text extraction and OCR, flags uncertain handwriting, and drafts structured clinical findings for doctor review.
          </p>

          {uploadError && (
            <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 flex items-center gap-2 text-rose-700 text-xs font-semibold animate-in fade-in">
              <AlertCircle className="w-4 h-4 shrink-0 text-rose-500" />
              <span>{uploadError}</span>
            </div>
          )}

          {uploadSuccess && (
            <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center gap-2 text-emerald-800 text-xs font-semibold animate-in fade-in">
              <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
              <span>{uploadSuccess}</span>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            {/* Category Selector */}
            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Document Category *
              </label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263] bg-white"
              >
                {DOCUMENT_CATEGORIES.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>

            {/* Source Hospital / Clinic */}
            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Previous Hospital / Clinic (Optional)
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-[#A39B93]">
                  <Building2 className="w-3.5 h-3.5" />
                </div>
                <input
                  type="text"
                  value={sourceFacility}
                  onChange={(e) => setSourceFacility(e.target.value)}
                  placeholder="e.g. City Care Hospital"
                  className="w-full pl-8 pr-3 py-2 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263]"
                />
              </div>
            </div>

            {/* Source Doctor */}
            <div>
              <label className="block text-xs font-semibold text-[#625B54] mb-1">
                Previous Doctor Name (Optional)
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-[#A39B93]">
                  <User className="w-3.5 h-3.5" />
                </div>
                <input
                  type="text"
                  value={sourceDoctor}
                  onChange={(e) => setSourceDoctor(e.target.value)}
                  placeholder="e.g. Dr. Verma"
                  className="w-full pl-8 pr-3 py-2 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263]"
                />
              </div>
            </div>
          </div>

          {/* Drag & Drop Box */}
          <div
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
            className={`border-2 border-dashed rounded-2xl p-6 text-center cursor-pointer transition ${
              isDragging
                ? 'border-[#C98263] bg-[#F5E8E0]/50'
                : 'border-[#D9D1C9] hover:border-[#C98263] bg-[#F6F3EF]/50'
            }`}
          >
            <input
              type="file"
              ref={fileInputRef}
              onClick={(e) => e.stopPropagation()}
              onChange={handleFileChange}
              accept=".pdf,.png,.jpg,.jpeg,.txt"
              className="hidden"
            />
            <div className="w-10 h-10 rounded-full bg-[#F5E8E0] text-[#C98263] flex items-center justify-center mx-auto mb-2">
              <Upload className="w-5 h-5" />
            </div>
            {selectedFile ? (
              <div className="space-y-1">
                <p className="text-xs font-bold text-[#292725]">{selectedFile.name}</p>
                <p className="text-[11px] text-[#A39B93]">
                  {(selectedFile.size / 1024).toFixed(1)} KB • Click or drag to replace
                </p>
              </div>
            ) : (
              <div className="space-y-1">
                <p className="text-xs font-bold text-[#625B54]">
                  Click to select or drag and drop medical document
                </p>
                <p className="text-[11px] text-[#A39B93]">
                  Supports PDF (scanned & text-based), JPEG/JPG, PNG, TXT (Max 15 MB)
                </p>
              </div>
            )}
          </div>

          {selectedFile && (
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setSelectedFile(null)}
                className="px-4 py-2 rounded-xl border border-[#D9D1C9] text-[#625B54] hover:bg-[#EEE9E3] text-xs font-semibold cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleUploadSubmit}
                disabled={isUploading}
                className="px-5 py-2 rounded-xl bg-[#C98263] hover:bg-[#B86F51] text-white text-xs font-bold shadow-md shadow-blue-500/20 transition cursor-pointer flex items-center gap-1.5 disabled:opacity-50"
              >
                {isUploading ? (
                  <>
                    <RotateCcw className="w-3.5 h-3.5 animate-spin" />
                    <span>Processing Document OCR...</span>
                  </>
                ) : (
                  <>
                    <Upload className="w-3.5 h-3.5" />
                    <span>Upload & Process with OCR</span>
                  </>
                )}
              </button>
            </div>
          )}
        </div>
      )}

      {/* SECTION 2: UPLOADED DOCUMENTS TABLE / CARDS */}
      <div className="bg-white rounded-2xl p-6 border border-[#E7E0D9]/90 shadow-xs space-y-4">
        <div className="flex items-center justify-between pb-3 border-b border-[#EEE9E3]">
          <div className="flex items-center gap-2">
            <FileText className="w-4 h-4 text-[#C98263]" />
            <h3 className="text-sm font-bold text-[#292725]">
              Attached Medical Records ({documents.length})
            </h3>
          </div>
          <button
            type="button"
            onClick={loadDocuments}
            disabled={isLoadingDocs}
            className="text-xs text-[#C98263] hover:text-[#B86F51] font-semibold flex items-center gap-1 cursor-pointer"
          >
            <RotateCcw className={`w-3 h-3 ${isLoadingDocs ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>

        {documents.length === 0 ? (
          <div className="text-center py-8 bg-[#F6F3EF]/70 rounded-xl border border-dashed border-[#E7E0D9]">
            <FileText className="w-8 h-8 text-[#D9D1C9] mx-auto mb-2" />
            <p className="text-xs font-semibold text-[#625B54]">No medical documents attached yet.</p>
            <p className="text-[11px] text-[#A39B93] mt-0.5">
              Patient registration and queue prioritization proceed smoothly with or without documents.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {documents.map((doc) => {
              const isVerified = doc.verification_status === 'VERIFIED';
              const isNeedsReview = doc.verification_status === 'NEEDS_REVIEW';
              const isRejected = doc.verification_status === 'REJECTED';
              const isMatchUncertain = doc.identity_match_status === 'UNCERTAIN' || doc.identity_match_status === 'MISMATCH';

              return (
                <div
                  key={doc.document_id}
                  className="p-4 rounded-xl border border-[#E7E0D9] bg-[#F6F3EF]/50 hover:bg-white transition flex flex-col md:flex-row md:items-center justify-between gap-3 text-xs"
                >
                  <div className="space-y-1.5 flex-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-bold text-[#292725] truncate">
                        {doc.filename}
                      </span>
                      <span className="px-2 py-0.5 rounded-md font-mono text-[10px] font-bold bg-[#F5E8E0]/70 text-[#B86F51]">
                        {doc.document_category || doc.document_type}
                      </span>

                      {/* Verification Status Badge */}
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider ${
                          isVerified
                            ? 'bg-emerald-100 text-emerald-800 border border-emerald-300'
                            : isNeedsReview
                            ? 'bg-amber-100 text-amber-800 border border-amber-300'
                            : isRejected
                            ? 'bg-rose-100 text-rose-800 border border-rose-300'
                            : 'bg-[#F5E8E0] text-[#85543E] border border-[#D9B39E]'
                        }`}
                      >
                        {doc.verification_status}
                      </span>

                      {/* Patient Identity Matching Warning Badge */}
                      {isMatchUncertain && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase bg-amber-50 text-amber-800 border border-amber-300 flex items-center gap-1">
                          <AlertTriangle className="w-3 h-3 text-amber-600" />
                          <span>Identity Check: {doc.identity_match_status}</span>
                        </span>
                      )}

                      {/* Uncertain Fields Badge */}
                      {doc.has_uncertain_fields && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-[#F5E8E0] text-[#B86F51] border border-[#E8D2C4]">
                          Uncertain Fields Flagged
                        </span>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-3 text-[11px] text-[#817A73]">
                      <span>Doc ID: <strong className="font-mono text-[#625B54]">{doc.document_id}</strong></span>
                      {doc.document_date && <span>Date: <strong>{doc.document_date}</strong></span>}
                      {doc.source_facility && <span>Facility: <strong>{doc.source_facility}</strong></span>}
                      <span>Engine: <strong className="text-[#625B54]">{doc.ocr_engine}</strong></span>
                    </div>

                    {/* Extracted items summary */}
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {(doc.extracted_fields || [])
                        .filter((f) => f.field_name === 'condition')
                        .map((f, fi) => (
                          <span key={fi} className="px-2 py-0.5 rounded bg-[#E7E0D9]/70 text-[#625B54] text-[10px] font-medium">
                            Dx: {f.extracted_value}
                          </span>
                        ))}
                      {(doc.extracted_medications || []).map((m, mi) => (
                        <span key={mi} className="px-2 py-0.5 rounded bg-[#F5E8E0] text-[#85543E] border border-[#F5E8E0] text-[10px] font-medium">
                          Rx: {m.medicine_name} {m.dosage || ''}
                        </span>
                      ))}
                      {(doc.extracted_labs || []).map((l, li) => (
                        <span key={li} className={`px-2 py-0.5 rounded text-[10px] font-medium ${l.is_abnormal ? 'bg-rose-50 text-rose-800 border border-rose-200 font-bold' : 'bg-[#EEE9E3] text-[#625B54]'}`}>
                          Lab: {l.test_name} ({l.result_value} {l.unit || ''})
                        </span>
                      ))}
                    </div>
                  </div>

                  {/* Actions */}
                  <div className="flex items-center gap-2 shrink-0 pt-2 md:pt-0">
                    <button
                      type="button"
                      onClick={() => handleOpenPreview(doc)}
                      className="px-3 py-1.5 rounded-lg bg-[#F5E8E0] text-[#B86F51] hover:bg-[#F5E8E0] text-xs font-semibold transition flex items-center gap-1 cursor-pointer"
                      title="Inspect extracted text, labs, and verify fields"
                    >
                      <Eye className="w-3.5 h-3.5" />
                      <span>Inspect</span>
                    </button>

                    {doc.verification_status !== 'VERIFIED' && (
                      <button
                        type="button"
                        onClick={() => handleReprocess(doc)}
                        className="p-1.5 rounded-lg text-[#817A73] hover:text-[#625B54] hover:bg-[#EEE9E3] transition cursor-pointer"
                        title="Retry OCR extraction"
                      >
                        <RotateCcw className="w-3.5 h-3.5" />
                      </button>
                    )}

                    <button
                      type="button"
                      onClick={() => handleDownload(doc)}
                      className="p-1.5 rounded-lg text-[#817A73] hover:text-[#C98263] hover:bg-[#F5E8E0] transition"
                      title="Download original file"
                    >
                      <Download className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* SECTION 3: INSPECTION & VERIFICATION MODAL */}
      {previewDoc && previewDoc.patient_code === patientCode && (
        <div className="fixed inset-0 z-50 bg-[#292725]/60 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl max-w-3xl w-full max-h-[90vh] overflow-hidden flex flex-col shadow-2xl border border-[#E7E0D9] animate-in zoom-in-95">
            {/* Modal Header */}
            <div className="p-5 border-b border-[#EEE9E3] flex items-center justify-between bg-[#F6F3EF]">
              <div className="space-y-0.5">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs font-bold bg-[#F5E8E0] text-[#85543E] px-2 py-0.5 rounded">
                    {previewDoc.document_id}
                  </span>
                  <span className="text-xs font-bold text-[#292725]">{previewDoc.filename}</span>
                </div>
                <p className="text-[11px] text-[#817A73]">
                  Category: {previewDoc.document_category} • Engine: {previewDoc.ocr_engine}
                </p>
              </div>

              <button
                type="button"
                onClick={handleClosePreview}
                className="p-1.5 rounded-xl text-[#A39B93] hover:text-[#625B54] hover:bg-[#E7E0D9]/50 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Modal Body */}
            <div className="p-6 overflow-y-auto space-y-5 text-xs flex-1">
              {/* Patient Identity Check Alert */}
              {previewDoc.identity_match_status !== 'MATCHED' && (
                <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 space-y-1">
                  <div className="flex items-center gap-1.5 font-bold">
                    <ShieldAlert className="w-4 h-4 text-amber-600" />
                    <span>Identity Verification Warning ({previewDoc.identity_match_status})</span>
                  </div>
                  <p className="text-[11px] text-amber-800">
                    {previewDoc.identity_match_details || 'Detected patient identity printed on document requires clinician confirmation.'}
                  </p>
                </div>
              )}

              {canVerify && previewDoc.identity_match_status !== 'MATCHED' && (
                <label className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-[11px] text-amber-900">
                  <input
                    type="checkbox"
                    checked={identityConfirmed}
                    onChange={(e) => setIdentityConfirmed(e.target.checked)}
                    className="mt-0.5"
                  />
                  <span>
                    I have independently checked the document against the patient's identity and confirm that it belongs to this patient.
                  </span>
                </label>
              )}

              {/* Editable OCR field candidates. Corrections are clinician-entered,
                  sent separately from the original OCR text, and retained for audit. */}
              {previewDoc.extracted_fields && previewDoc.extracted_fields.length > 0 && (
                <div className="space-y-2">
                  <span className="font-bold text-[#292725] uppercase text-[10px] tracking-wider block">
                    Extracted Patient & Clinical Fields — Review / Correct
                  </span>
                  <div className="space-y-2">
                    {previewDoc.extracted_fields.map((field, index) => {
                      const correctionKey = `${field.field_name}:${index}`;
                      const currentValue = fieldCorrections[correctionKey] ?? field.corrected_value ?? field.extracted_value ?? '';
                      return (
                        <div key={correctionKey} className="grid grid-cols-1 sm:grid-cols-[150px_1fr] gap-2 items-center rounded-lg border border-[#E7E0D9] p-2.5">
                          <label className="font-semibold text-[#625B54]">
                            {String(field.field_name || 'Field').replaceAll('_', ' ')}
                            {field.is_uncertain && <span className="ml-1 text-amber-700">(uncertain)</span>}
                          </label>
                          {canVerify ? (
                            <input
                              type="text"
                              value={currentValue}
                              onChange={(event) => setFieldCorrections((previous) => ({
                                ...previous,
                                [correctionKey]: event.target.value,
                              }))}
                              className="w-full rounded-lg border border-[#D9D1C9] px-3 py-2 text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263]"
                              aria-label={`Correct ${field.field_name}`}
                            />
                          ) : (
                            <span className="text-[#292725]">{currentValue || 'Not extracted'}</span>
                          )}
                          <span className="sm:col-start-2 text-[10px] text-[#817A73]">
                            OCR original: {field.extracted_value || 'Not available'} · Confidence: {Math.round((field.confidence ?? 0) * 100)}%
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Extracted Labs & Findings */}
              {previewDoc.extracted_labs && previewDoc.extracted_labs.length > 0 && (
                <div className="space-y-2">
                  <span className="font-bold text-[#292725] uppercase text-[10px] tracking-wider block">
                    Extracted Laboratory Investigations — OCR Candidates
                  </span>
                  <p className="text-[10px] text-amber-800 rounded-lg border border-amber-200 bg-amber-50 p-2">
                    OCR values and rule-based flags are unverified candidates, not clinical interpretations. Confirm the source report, units, and patient-specific reference range before using them.
                  </p>
                  <div className="border border-[#E7E0D9] rounded-xl overflow-hidden">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-[#F6F3EF] border-b border-[#E7E0D9] text-[10px] text-[#817A73] uppercase font-semibold">
                        <tr>
                          <th className="p-2.5">Test Name</th>
                          <th className="p-2.5">Observed Result</th>
                          <th className="p-2.5">Ref Range</th>
                          <th className="p-2.5">Flag</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {previewDoc.extracted_labs.map((lab, i) => (
                          <tr key={i} className={lab.is_abnormal ? 'bg-rose-50/40' : ''}>
                            <td className="p-2.5 font-semibold text-[#292725]">
                              {canVerify ? (
                                <input
                                  type="text"
                                  value={labCorrections[String(i)]?.test_name ?? lab.corrected_test_name ?? lab.test_name ?? ''}
                                  onChange={(event) => setLabCorrections((previous) => ({
                                    ...previous,
                                    [String(i)]: { ...(previous[String(i)] || {}), test_name: event.target.value },
                                  }))}
                                  className="w-full rounded border border-[#D9D1C9] px-2 py-1 bg-white"
                                  aria-label={`Correct lab test name ${i + 1}`}
                                />
                              ) : (lab.corrected_test_name || lab.test_name)}
                            </td>
                            <td className="p-2.5 font-bold">
                              {canVerify ? (
                                <input
                                  type="text"
                                  value={labCorrections[String(i)]?.result_value ?? lab.corrected_result_value ?? lab.result_value ?? ''}
                                  onChange={(event) => setLabCorrections((previous) => ({
                                    ...previous,
                                    [String(i)]: { ...(previous[String(i)] || {}), result_value: event.target.value },
                                  }))}
                                  className="w-full rounded border border-[#D9D1C9] px-2 py-1 bg-white"
                                  aria-label={`Correct lab result ${i + 1}`}
                                />
                              ) : (lab.corrected_result_value || lab.result_value)}
                              <span className="block text-[9px] font-normal text-[#817A73]">
                                OCR: {lab.result_value} {lab.unit || ''}
                              </span>
                            </td>
                            <td className="p-2.5 text-[#817A73]">
                              {canVerify ? (
                                <>
                                  <input
                                    type="text"
                                    value={labCorrections[String(i)]?.unit ?? lab.corrected_unit ?? lab.unit ?? ''}
                                    onChange={(event) => setLabCorrections((previous) => ({
                                      ...previous,
                                      [String(i)]: { ...(previous[String(i)] || {}), unit: event.target.value },
                                    }))}
                                    className="w-full rounded border border-[#D9D1C9] px-2 py-1 bg-white"
                                    aria-label={`Correct lab unit ${i + 1}`}
                                  />
                                  <input
                                    type="text"
                                    value={labCorrections[String(i)]?.reference_range ?? lab.corrected_reference_range ?? lab.reference_range ?? ''}
                                    onChange={(event) => setLabCorrections((previous) => ({
                                      ...previous,
                                      [String(i)]: { ...(previous[String(i)] || {}), reference_range: event.target.value },
                                    }))}
                                    className="w-full rounded border border-[#D9D1C9] px-2 py-1 bg-white mt-1"
                                    aria-label={`Correct lab reference range ${i + 1}`}
                                  />
                                </>
                              ) : `${lab.corrected_unit || lab.unit || ''} · ${lab.corrected_reference_range || lab.reference_range || 'N/A'}`}
                            </td>
                            <td className="p-2.5">
                              {lab.flag ? (
                                <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800">
                                  Candidate: {lab.flag}
                                </span>
                              ) : (
                                <span className="text-[#A39B93]">No rule-based flag detected</span>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* Extracted Medications */}
              {previewDoc.extracted_medications && previewDoc.extracted_medications.length > 0 && (
                <div className="space-y-2">
                  <span className="font-bold text-[#292725] uppercase text-[10px] tracking-wider block">
                    Extracted Prescribed Medications
                  </span>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {previewDoc.extracted_medications.map((m, i) => (
                      <div key={i} className="p-2.5 rounded-xl bg-[#F6F3EF] border border-[#E7E0D9] flex items-center justify-between">
                        <div>
                          <label className="text-[10px] font-semibold text-[#625B54] block mb-1">
                            Medication name — review / correct
                          </label>
                          <input
                            type="text"
                            value={medicationCorrections[String(i)] ?? m.corrected_medicine_name ?? m.medicine_name ?? ''}
                            onChange={(event) => setMedicationCorrections((previous) => ({
                              ...previous,
                              [String(i)]: event.target.value,
                            }))}
                            disabled={!canVerify}
                            className="w-full rounded-lg border border-[#D9D1C9] px-2 py-1.5 text-xs text-[#292725] bg-white"
                            aria-label={`Correct medication ${i + 1}`}
                          />
                          <strong className="text-[#292725] block mt-1">Original OCR: {m.medicine_name}</strong>
                          <span className="text-[11px] text-[#817A73]">
                            {m.dosage || 'Dosage uncertain'} • {m.frequency || 'Freq unspecified'} {m.duration ? `(${m.duration})` : ''}
                          </span>
                        </div>
                        {m.is_uncertain && (
                          <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-amber-100 text-amber-800">
                            Uncertain Dose
                          </span>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Raw Extracted Text Stream */}
              <div className="space-y-1.5">
                <span className="font-bold text-[#292725] uppercase text-[10px] tracking-wider block">
                  Extracted OCR Document Text
                </span>
                <pre className="p-3.5 rounded-xl bg-[#292725] text-[#E7E0D9] font-mono text-[11px] overflow-x-auto max-h-48 whitespace-pre-wrap leading-relaxed border border-[#292725]">
                  {isLoadingPreview ? 'Loading document text...' : (previewContent?.extracted_text ?? previewDoc.extracted_text) || 'No text extracted.'}
                </pre>
              </div>

              {/* Clinician Review Notes */}
              {canVerify && (
                <div className="space-y-1.5 pt-2 border-t border-[#EEE9E3]">
                  <label className="block text-xs font-semibold text-[#625B54]">
                    Clinician Review / Correction Notes
                  </label>
                  <textarea
                    rows="2"
                    value={verificationNotes}
                    onChange={(e) => setVerificationNotes(e.target.value)}
                    placeholder="Document verified by attending physician. Chronic condition confirmed..."
                    className="w-full px-3 py-2 rounded-xl border border-[#E7E0D9] text-xs text-[#292725] focus:outline-hidden focus:border-[#C98263]"
                  />
                </div>
              )}
            </div>

            {/* Modal Footer */}
            <div className="p-4 border-t border-[#EEE9E3] flex items-center justify-between bg-[#F6F3EF]">
              <button
                type="button"
                onClick={() => handleDownload(previewDoc)}
                className="px-3.5 py-2 rounded-xl border border-[#D9D1C9] text-[#625B54] text-xs font-semibold hover:bg-[#EEE9E3] transition flex items-center gap-1.5"
              >
                <Download className="w-3.5 h-3.5" />
                <span>Download Original</span>
              </button>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={handleClosePreview}
                  className="px-4 py-2 rounded-xl border border-[#D9D1C9] text-[#625B54] hover:bg-[#EEE9E3] text-xs font-semibold cursor-pointer"
                >
                  Close
                </button>

                {canVerify && (
                  <>
                    <button
                      type="button"
                      disabled={isVerifying || isLoadingPreview}
                      onClick={() => handleVerify('REJECTED')}
                      className="px-4 py-2 rounded-xl bg-rose-50 text-rose-700 hover:bg-rose-100 border border-rose-200 text-xs font-semibold transition cursor-pointer"
                    >
                      Reject Document
                    </button>
                    <button
                      type="button"
                      disabled={isVerifying || isLoadingPreview || (previewDoc.identity_match_status !== 'MATCHED' && !identityConfirmed)}
                      onClick={() => handleVerify('VERIFIED')}
                      className="px-5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-md shadow-emerald-600/20 transition cursor-pointer flex items-center gap-1.5"
                    >
                      <ShieldCheck className="w-4 h-4" />
                      <span>Verify & Commit to History</span>
                    </button>
                  </>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
