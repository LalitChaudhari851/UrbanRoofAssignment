"""
Pydantic data models for the entire DDR pipeline.

These models define the data contracts between pipeline stages.
Every piece of data flowing through the system is validated through these schemas.

Design rationale:
- Strict typing catches data issues early.
- JSON serialization enables LLM structured output validation.
- Models mirror the LLM output schemas defined in prompts for direct parsing.
"""

from pydantic import BaseModel, Field


# =============================================================================
# Property Information
# =============================================================================


class PropertyInfo(BaseModel):
    """Property and client metadata extracted from the inspection report."""

    client_name: str = "Not Available"
    property_address: str = "Not Available"
    property_type: str = "Not Available"
    inspection_date: str = "Not Available"
    inspector_name: str = "Not Available"
    property_age: str = "Not Available"
    total_area: str = "Not Available"


# =============================================================================
# Inspection Extraction Output (LLM Call 1)
# =============================================================================


class InspectionObservation(BaseModel):
    """A single observation extracted from the inspection report."""

    id: str = Field(description="Unique observation ID, e.g., OBS-001")
    area: str = Field(description="Specific location of the observation")
    floor: str = Field(default="Not Available", description="Floor level")
    observation_type: str = Field(description="Category of the defect")
    description: str = Field(description="Detailed description of the finding")
    source_pages: list[int] = Field(default_factory=list, description="Page numbers")
    has_photo: bool = Field(default=False)
    photo_description: str = Field(default="Not Available")
    positive_or_negative: str = Field(default="Not Available")


class InspectionExtractionResult(BaseModel):
    """Complete output from inspection report extraction (LLM Call 1)."""

    property_info: PropertyInfo
    observations: list[InspectionObservation] = Field(default_factory=list)
    inspection_summary: str = "Not Available"


# =============================================================================
# Thermal Extraction Output (LLM Call 2)
# =============================================================================


class ThermalFinding(BaseModel):
    """A single thermal finding from the thermal report."""

    id: str = Field(description="Unique thermal finding ID, e.g., TH-001")
    thermal_image_id: str = Field(default="Not Available", description="Thermal image identifier")
    area: str = Field(description="Location of the thermal measurement")
    hotspot_temp: str = Field(default="Not Available")
    coldspot_temp: str = Field(default="Not Available")
    temperature_differential: str = Field(default="Not Available")
    emissivity: str = Field(default="Not Available")
    reflected_temp: str = Field(default="Not Available")
    finding: str = Field(default="Not Available", description="What the thermal image indicates")
    source_page: int = Field(default=0)
    moisture_indication: str = Field(default="Not Available")


class ThermalExtractionResult(BaseModel):
    """Complete output from thermal report extraction (LLM Call 2)."""

    thermal_findings: list[ThermalFinding] = Field(default_factory=list)
    thermal_summary: str = "Not Available"


# =============================================================================
# DDR Generation Output (LLM Call 3 — Main Reasoning)
# =============================================================================


class ThermalEvidence(BaseModel):
    """Thermal evidence linked to an area finding."""

    has_thermal_match: bool = False
    thermal_image_id: str | None = None
    temperature_differential: str | None = None
    thermal_summary: str = "No thermal data available"


class InspectionPhotos(BaseModel):
    """Photo evidence linked to an area finding."""

    has_photo: bool = False
    photo_description: str = "Image Not Available"
    source_pages: list[int] = Field(default_factory=list)


class Recommendation(BaseModel):
    """Repair/treatment recommendation for a finding."""

    action: str = Field(description="Specific repair recommendation")
    priority: str = Field(description="immediate | short-term | long-term")
    rationale: str = Field(description="Why this action is recommended")


class AreaFinding(BaseModel):
    """A fully reasoned finding for the DDR — the core output unit."""

    id: str
    area: str
    floor: str = "Not Available"
    observation_type: str
    description: str
    severity: str = Field(description="critical | high | medium | low")
    severity_justification: str
    root_cause: str
    root_cause_reasoning: str
    thermal_evidence: ThermalEvidence = Field(default_factory=ThermalEvidence)
    inspection_photos: InspectionPhotos = Field(default_factory=InspectionPhotos)
    recommendation: Recommendation
    source_pages: list[int] = Field(default_factory=list)
    positive_or_negative: str = "Not Available"


class PropertyIssueSummary(BaseModel):
    """High-level summary of property issues."""

    total_findings: int = 0
    critical_count: int = 0
    high_count: int = 0
    medium_count: int = 0
    low_count: int = 0
    key_concerns: list[str] = Field(default_factory=list)
    overall_condition: str = "Not Available"


class ConflictInfo(BaseModel):
    """A detected conflict between observations."""

    area: str
    conflict_description: str
    observation_1: str
    observation_2: str
    recommendation: str


class MissingInfo(BaseModel):
    """A piece of missing or unclear information."""

    item: str
    impact: str
    recommendation: str


class DDRReport(BaseModel):
    """
    The complete Detailed Diagnostic Report — final output of the reasoning pipeline.

    This is the master data model that the report builder uses to render the PDF.
    """

    executive_summary: str = "Not Available"
    property_info: PropertyInfo = Field(default_factory=PropertyInfo)
    property_issue_summary: PropertyIssueSummary = Field(default_factory=PropertyIssueSummary)
    area_findings: list[AreaFinding] = Field(default_factory=list)
    conflicts_detected: list[ConflictInfo] = Field(default_factory=list)
    missing_information: list[MissingInfo] = Field(default_factory=list)
    additional_notes: list[str] = Field(default_factory=list)
