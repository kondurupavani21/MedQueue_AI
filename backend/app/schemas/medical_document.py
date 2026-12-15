"""Pydantic v2 schemas for medical document upload, OCR, extraction, and verification."""
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class ExtractedFieldItem(BaseModel):
    field_name: str
    extracted_value: str
    corrected_value: Optional[str] = None
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    is_uncertain: bool = False
    status: str = "UNVERIFIED"


class ExtractedLabItem(BaseModel):
    test_name: str
    result_value: str
    unit: Optional[str] = None
    reference_range: Optional[str] = None
    is_abnormal: bool = False
    flag: Optional[str] = None
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    is_uncertain: bool = False
    corrected_test_name: Optional[str] = None
    corrected_result_value: Optional[str] = None
    corrected_unit: Optional[str] = None
    corrected_reference_range: Optional[str] = None
    corrected_flag: Optional[str] = None
    status: str = "UNVERIFIED"


class ExtractedMedicationItem(BaseModel):
    medicine_name: str
    dosage: Optional[str] = None
    frequency: Optional[str] = None
    duration: Optional[str] = None
    instructions: Optional[str] = None
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    is_uncertain: bool = False
    corrected_medicine_name: Optional[str] = None
    status: str = "UNVERIFIED"


class DocumentResponse(BaseModel):
    document_id: str
    patient_code: str
    encounter_id: Optional[str] = None
    filename: str
    file_type: str
    document_category: str = "PRESCRIPTION"
    document_type: str = "PRESCRIPTION"
    document_date: Optional[str] = None
    source_facility: Optional[str] = None
    source_doctor: Optional[str] = None
    upload_timestamp: str
    mime_type: Optional[str] = None
    file_size: Optional[int] = None
    ocr_engine: str = "DIRECT_PDF_EXTRACTION_AND_OCR"
    ocr_processing_status: str = "COMPLETED"
    ocr_duration_ms: Optional[float] = None
    parsing_duration_ms: Optional[float] = None
    total_processing_duration_ms: Optional[float] = None
    identity_match_status: str = "MATCHED"
    identity_match_details: Optional[str] = None
    detected_patient_name: Optional[str] = None
    has_uncertain_fields: bool = False
    error_message: Optional[str] = None
    extracted_text: str = ""
    extracted_fields: List[ExtractedFieldItem] = Field(default_factory=list)
    extracted_labs: List[ExtractedLabItem] = Field(default_factory=list)
    extracted_medications: List[ExtractedMedicationItem] = Field(default_factory=list)
    verification_status: str = "PENDING_REVIEW"
    reviewer_id: Optional[str] = None
    reviewed_at: Optional[str] = None
    reviewer_notes: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class DocumentVerifyPayload(BaseModel):
    """Clinician verification payload. Corrections are indexed against OCR candidates."""
    verification_status: Literal["VERIFIED", "REJECTED"]
    reviewer_notes: Optional[str] = None
    verified_conditions: List[str] = Field(default_factory=list)
    verified_medications: List[str] = Field(default_factory=list)
    verified_allergies: List[str] = Field(default_factory=list)
    confirm_patient_identity: bool = False
    field_corrections: Optional[Dict[str, str]] = None
    medication_corrections: Optional[Dict[str, str]] = None
    lab_corrections: Optional[Dict[str, Dict[str, str]]] = None


class DocumentReprocessPayload(BaseModel):
    ocr_mode: Optional[str] = Field(default="AUTO", description="AUTO, FORCE_OCR, or FORCE_TEXT")
