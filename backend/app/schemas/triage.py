"""Pydantic schemas for AI triage and priority assessment."""
from typing import List, Optional
from pydantic import BaseModel, Field


class PriorityFactor(BaseModel):
    """Detailed clinical or physiological factor contributing to priority score."""
    title: str = Field(description="Factor name / alert title")
    description: str = Field(description="Explanatory clinical detail")
    points: str = Field(description="Point contribution, e.g. +32")
    level: str = Field(description="Severity tier: critical, warning, normal, or info")


class TriageInput(BaseModel):
    """Input payload. Missing measurements remain missing; no normal values are imputed."""
    age: int = Field(ge=0, le=130, description="Patient age in years")
    gender: Optional[str] = Field(default="Other", description="Patient gender")
    symptoms: List[str] = Field(default_factory=list)
    temperature: Optional[float] = Field(default=None, description="Measured temperature; unit must be supplied")
    temperature_unit: Optional[str] = Field(default="F", description="F or C; explicitly set for non-Fahrenheit values")
    heart_rate: Optional[int] = Field(default=None, description="Heart rate in beats per minute")
    spo2: Optional[int] = Field(default=None, description="Oxygen saturation percentage")
    blood_pressure: Optional[str] = Field(default=None, description="Systolic/Diastolic mmHg, e.g. 120/80")
    sugar_level: Optional[float] = Field(default=None, description="Blood glucose; mg/dL unless unit is specified upstream")
    previous_diseases: Optional[List[str]] = Field(default_factory=list)


class TriageResult(BaseModel):
    """Comprehensive triage assessment output."""
    priority_score: int = Field(ge=0, le=100)
    severity: str
    is_emergency: bool
    recommended_wait_mins: int
    factors: List[PriorityFactor] = Field(default_factory=list)
    summary: str
