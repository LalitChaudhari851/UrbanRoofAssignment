"""
Pipeline orchestrator — coordinates the entire DDR generation workflow.

Design rationale:
- Single entry point for the full pipeline: PDFs in → DDR out.
- Manages the flow: parse → extract images → reason → build report.
- Each stage has error handling with clear failure messages.
- Returns intermediate results alongside the final report for debugging.
- Designed to be called from Streamlit or CLI — UI-agnostic.
"""

from dataclasses import dataclass, field
from pathlib import Path

from loguru import logger

from config import settings
from models.schemas import DDRReport, InspectionExtractionResult, ThermalExtractionResult
from parser.image_extractor import ExtractedImage, extract_images
from parser.pdf_parser import ParsedDocument, parse_pdf
from services.llm_service import LLMService
from services.reasoning import ReasoningService
from services.report_builder import ReportBuilder


@dataclass
class PipelineResult:
    """Complete result from the DDR generation pipeline."""

    success: bool
    ddr_report: DDRReport | None = None
    pdf_path: str | None = None
    inspection_doc: ParsedDocument | None = None
    thermal_doc: ParsedDocument | None = None
    inspection_images: list[ExtractedImage] = field(default_factory=list)
    thermal_images: list[ExtractedImage] = field(default_factory=list)
    inspection_extraction: InspectionExtractionResult | None = None
    thermal_extraction: ThermalExtractionResult | None = None
    error: str | None = None
    stage_failed: str | None = None


class DDRPipeline:
    """
    Orchestrates the DDR generation pipeline.

    Pipeline flow:
    1. Parse inspection PDF → text + tables
    2. Parse thermal PDF → text
    3. Extract images from both PDFs
    4. LLM Call 1: Extract observations from inspection text
    5. LLM Call 2: Extract thermal findings from thermal text
    6. LLM Call 3: Generate DDR (matching + reasoning + recommendations)
    7. Build HTML report with images
    8. Render to PDF
    """

    def __init__(self) -> None:
        settings.ensure_dirs()
        self._llm = LLMService()
        self._reasoning = ReasoningService(self._llm)
        self._report_builder = ReportBuilder()

    def run(
        self,
        inspection_pdf_path: str | Path,
        thermal_pdf_path: str | Path,
        inspection_bytes: bytes | None = None,
        thermal_bytes: bytes | None = None,
        output_filename: str = "DDR_Report.pdf",
    ) -> PipelineResult:
        """
        Execute the full DDR generation pipeline.

        Args:
            inspection_pdf_path: Path to the inspection report PDF.
            thermal_pdf_path: Path to the thermal report PDF.
            inspection_bytes: Raw bytes of the inspection PDF (for Streamlit uploads).
            thermal_bytes: Raw bytes of the thermal PDF (for Streamlit uploads).
            output_filename: Name of the output PDF file.

        Returns:
            PipelineResult with the DDR report and all intermediate data.
        """
        result = PipelineResult(success=False)

        # ── Stage 1: Parse inspection PDF ──────────────────────────────
        try:
            logger.info("═" * 60)
            logger.info("STAGE 1: Parsing Inspection Report")
            logger.info("═" * 60)
            result.inspection_doc = parse_pdf(
                inspection_pdf_path, source_bytes=inspection_bytes
            )
            if not result.inspection_doc.pages:
                raise ValueError("Inspection PDF has no extractable content.")
        except Exception as e:
            result.error = f"Failed to parse inspection report: {e}"
            result.stage_failed = "inspection_parsing"
            logger.error(result.error)
            return result

        # ── Stage 2: Parse thermal PDF ─────────────────────────────────
        try:
            logger.info("═" * 60)
            logger.info("STAGE 2: Parsing Thermal Report")
            logger.info("═" * 60)
            result.thermal_doc = parse_pdf(
                thermal_pdf_path, source_bytes=thermal_bytes
            )
        except Exception as e:
            result.error = f"Failed to parse thermal report: {e}"
            result.stage_failed = "thermal_parsing"
            logger.error(result.error)
            return result

        # ── Stage 3: Extract images ────────────────────────────────────
        try:
            logger.info("═" * 60)
            logger.info("STAGE 3: Extracting Images")
            logger.info("═" * 60)
            image_dir = settings.temp_dir / "images"

            result.inspection_images = extract_images(
                inspection_pdf_path,
                image_dir / "inspection",
                source_bytes=inspection_bytes,
                prefix="inspection",
            )
            result.thermal_images = extract_images(
                thermal_pdf_path,
                image_dir / "thermal",
                source_bytes=thermal_bytes,
                prefix="thermal",
            )
        except Exception as e:
            # Image extraction failure is non-fatal — continue without images
            logger.warning("Image extraction failed (continuing without images): {}", e)

        # ── Stage 4: LLM — Extract inspection observations ────────────
        try:
            logger.info("═" * 60)
            logger.info("STAGE 4: AI — Extracting Inspection Observations")
            logger.info("═" * 60)
            result.inspection_extraction = self._reasoning.extract_inspection_data(
                result.inspection_doc.full_text
            )
        except Exception as e:
            result.error = f"AI observation extraction failed: {e}"
            result.stage_failed = "observation_extraction"
            logger.error(result.error)
            return result

        # ── Stage 5: LLM — Extract thermal findings ───────────────────
        try:
            logger.info("═" * 60)
            logger.info("STAGE 5: AI — Extracting Thermal Findings")
            logger.info("═" * 60)
            thermal_text = result.thermal_doc.full_text if result.thermal_doc.pages else ""
            if thermal_text.strip():
                result.thermal_extraction = self._reasoning.extract_thermal_data(
                    thermal_text
                )
            else:
                logger.warning("Thermal report has no text — proceeding without thermal data")
                result.thermal_extraction = ThermalExtractionResult()
        except Exception as e:
            # Thermal extraction failure is non-fatal
            logger.warning("Thermal extraction failed (continuing without thermal data): {}", e)
            result.thermal_extraction = ThermalExtractionResult()

        # ── Stage 6: LLM — Generate DDR ───────────────────────────────
        try:
            logger.info("═" * 60)
            logger.info("STAGE 6: AI — Generating Detailed Diagnostic Report")
            logger.info("═" * 60)
            result.ddr_report = self._reasoning.generate_ddr(
                property_info=result.inspection_extraction.property_info,
                inspection_result=result.inspection_extraction,
                thermal_result=result.thermal_extraction,
            )
        except Exception as e:
            result.error = f"DDR generation failed: {e}"
            result.stage_failed = "ddr_generation"
            logger.error(result.error)
            return result

        # ── Stage 7: Build PDF report ─────────────────────────────────
        try:
            logger.info("═" * 60)
            logger.info("STAGE 7: Building PDF Report")
            logger.info("═" * 60)
            output_path = settings.output_dir / output_filename
            result.pdf_path = self._report_builder.build(
                ddr=result.ddr_report,
                inspection_images=result.inspection_images,
                thermal_images=result.thermal_images,
                output_path=output_path,
                inspection_pdf_path=inspection_pdf_path,
                inspection_bytes=inspection_bytes,
            )
        except Exception as e:
            # PDF rendering failure is non-fatal — DDR data is still available
            logger.error("PDF rendering failed: {}", e)
            result.error = f"Report rendering failed (data still available): {e}"
            result.stage_failed = "report_rendering"
            # Still mark as partial success — DDR data exists
            result.success = True
            return result

        result.success = True
        logger.info("═" * 60)
        logger.info("✅ DDR GENERATION COMPLETE: {}", result.pdf_path)
        logger.info("═" * 60)
        return result
