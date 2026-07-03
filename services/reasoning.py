"""
Reasoning service — core AI logic for DDR generation.

Design rationale:
- Encapsulates the three LLM calls behind a clean interface.
- Call 1: Extract structured observations from inspection report.
- Call 2: Extract thermal findings from thermal report.
- Call 3: Generate the full DDR with reasoning (matching, dedup, conflicts,
  severity, root cause, recommendations) in a single pass.
- This 3-call design balances thoroughness with simplicity.
"""

import json

from loguru import logger

from models.schemas import (
    DDRReport,
    InspectionExtractionResult,
    PropertyInfo,
    ThermalExtractionResult,
)
from prompts.prompt_templates import (
    DDR_GENERATION_PROMPT,
    INSPECTION_EXTRACTION_PROMPT,
    THERMAL_EXTRACTION_PROMPT,
)
from services.llm_service import LLMService


class ReasoningService:
    """
    Orchestrates the AI reasoning pipeline for DDR generation.

    Three stages:
    1. extract_inspection_data — structured observations from inspection PDF
    2. extract_thermal_data  — thermal findings from thermal PDF
    3. generate_ddr          — full DDR with all reasoning in one pass
    """

    def __init__(self, llm: LLMService) -> None:
        self._llm = llm

    def extract_inspection_data(self, inspection_text: str) -> InspectionExtractionResult:
        """
        Stage 1: Extract structured observations from inspection report text.

        Args:
            inspection_text: Full text of the inspection report (page-delimited).

        Returns:
            InspectionExtractionResult with property info and observations.
        """
        logger.info("Stage 1: Extracting inspection observations...")

        prompt = INSPECTION_EXTRACTION_PROMPT.replace("{inspection_text}", inspection_text)
        result = self._llm.generate(prompt, InspectionExtractionResult)

        logger.info(
            "Extracted {} observations from inspection report",
            len(result.observations),
        )
        return result

    def extract_thermal_data(self, thermal_text: str) -> ThermalExtractionResult:
        """
        Stage 2: Extract thermal findings from thermal report text.

        Args:
            thermal_text: Full text of the thermal report (page-delimited).

        Returns:
            ThermalExtractionResult with thermal findings.
        """
        logger.info("Stage 2: Extracting thermal findings...")

        prompt = THERMAL_EXTRACTION_PROMPT.replace("{thermal_text}", thermal_text)
        result = self._llm.generate(prompt, ThermalExtractionResult)

        logger.info(
            "Extracted {} thermal findings",
            len(result.thermal_findings),
        )
        return result

    def generate_ddr(
        self,
        property_info: PropertyInfo,
        inspection_result: InspectionExtractionResult,
        thermal_result: ThermalExtractionResult,
    ) -> DDRReport:
        """
        Stage 3: Generate the complete DDR with full reasoning.

        This single LLM call performs:
        - Observation ↔ thermal evidence matching
        - Deduplication of similar findings
        - Conflict detection
        - Severity assessment with justification
        - Root cause analysis
        - Recommendation generation

        Args:
            property_info: Property metadata.
            inspection_result: Output from Stage 1.
            thermal_result: Output from Stage 2.

        Returns:
            DDRReport — the complete structured diagnostic report.
        """
        logger.info("Stage 3: Generating DDR with full reasoning...")

        # Serialize inputs for the prompt
        property_info_str = json.dumps(
            property_info.model_dump(), indent=2
        )
        observations_str = json.dumps(
            [obs.model_dump() for obs in inspection_result.observations], indent=2
        )
        thermal_str = json.dumps(
            [tf.model_dump() for tf in thermal_result.thermal_findings], indent=2
        )

        prompt = (DDR_GENERATION_PROMPT
            .replace("{property_info}", property_info_str)
            .replace("{observations}", observations_str)
            .replace("{thermal_findings}", thermal_str)
        )

        result = self._llm.generate(prompt, DDRReport)

        # Attach property info from extraction (LLM might not include it in DDR output)
        result.property_info = property_info

        # Compute severity counts dynamically in Python to ensure 100% mathematical consistency
        if result.property_issue_summary:
            critical_count = sum(1 for f in result.area_findings if f.severity.lower() == "critical")
            high_count = sum(1 for f in result.area_findings if f.severity.lower() == "high")
            medium_count = sum(1 for f in result.area_findings if f.severity.lower() == "medium")
            low_count = sum(1 for f in result.area_findings if f.severity.lower() == "low")
            
            result.property_issue_summary.critical_count = critical_count
            result.property_issue_summary.high_count = high_count
            result.property_issue_summary.medium_count = medium_count
            result.property_issue_summary.low_count = low_count
            result.property_issue_summary.total_findings = len(result.area_findings)

        logger.info(
            "DDR generated: {} findings, {} conflicts, {} missing items",
            len(result.area_findings),
            len(result.conflicts_detected),
            len(result.missing_information),
        )
        return result
