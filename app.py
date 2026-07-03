"""
DDR Generator — Streamlit Application.

Minimal, functional UI:
- Upload Inspection Report (PDF)
- Upload Thermal Report (PDF)
- Generate DDR
- Preview Report
- Download PDF

Engineering quality > UI design per assignment requirements.
"""

import json
from pathlib import Path

import streamlit as st
from loguru import logger

from config import settings
from utils.logger import setup_logging

# ── Page Config ────────────────────────────────────────────────
st.set_page_config(
    page_title="DDR Generator",
    page_icon="🏗️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── Initialize logging once ────────────────────────────────────
if "logging_initialized" not in st.session_state:
    setup_logging()
    st.session_state.logging_initialized = True


# ── Startup Validation ─────────────────────────────────────────
def _validate_startup() -> list[str]:
    """
    Verify all prerequisites before allowing pipeline execution.

    Returns a list of error messages. Empty list means all checks passed.
    """
    errors: list[str] = []

    # API key
    if not settings.groq_api_key:
        errors.append(
            "**GROQ_API_KEY** is not set. "
            "Add it to your `.env` file. "
            "Get a free key at [console.groq.com/keys](https://console.groq.com/keys)."
        )

    # Model name
    if not settings.groq_model:
        errors.append("**GROQ_MODEL** is not set in `.env`.")

    # Templates directory
    template_path = Path(__file__).parent / "templates" / "report.html"
    if not template_path.exists():
        errors.append(f"Report template not found at `{template_path}`.")

    # Output directory (create if missing)
    try:
        settings.ensure_dirs()
    except Exception as e:
        errors.append(f"Failed to create output/temp directories: {e}")

    return errors


# Run startup validation once
if "startup_validated" not in st.session_state:
    st.session_state.startup_errors = _validate_startup()
    st.session_state.startup_validated = True
    st.session_state.health_check_passed = None  # Not yet tested

# Show startup errors if any
if st.session_state.startup_errors:
    st.error("⛔ Startup validation failed:")
    for err in st.session_state.startup_errors:
        st.error(err)
    st.stop()


# ── Minimal Styling ────────────────────────────────────────────
st.markdown("""
<style>
    .block-container { max-width: 900px; padding-top: 2rem; }
    .stAlert { border-radius: 8px; }
    div[data-testid="stFileUploader"] { border-radius: 8px; }
</style>
""", unsafe_allow_html=True)


# ── Header ─────────────────────────────────────────────────────
st.title("🏗️ DDR Generator")
st.caption("AI-powered Detailed Diagnostic Report generation from inspection & thermal PDFs")
st.divider()


# ── File Uploads ───────────────────────────────────────────────
col1, col2 = st.columns(2)

with col1:
    st.subheader("📋 Inspection Report")
    inspection_file = st.file_uploader(
        "Upload the inspection report PDF",
        type=["pdf"],
        key="inspection_upload",
        help="The main inspection report with observations, photos, and findings.",
    )
    if inspection_file:
        st.success(f"✓ {inspection_file.name} ({inspection_file.size / 1024:.0f} KB)")

with col2:
    st.subheader("🌡️ Thermal Report")
    thermal_file = st.file_uploader(
        "Upload the thermal report PDF",
        type=["pdf"],
        key="thermal_upload",
        help="The thermal imaging report with temperature data.",
    )
    if thermal_file:
        st.success(f"✓ {thermal_file.name} ({thermal_file.size / 1024:.0f} KB)")


st.divider()


# ── Generate Button ────────────────────────────────────────────
can_generate = inspection_file is not None and thermal_file is not None

if not can_generate:
    st.info("📤 Upload both PDF reports to enable DDR generation.")

generate_clicked = st.button(
    "🚀 Generate DDR",
    type="primary",
    disabled=not can_generate,
    use_container_width=True,
)


# ── Pipeline Execution ─────────────────────────────────────────
if generate_clicked and can_generate:
    # Lazy import — avoid loading heavy pipeline modules until needed
    from pipeline.orchestrator import DDRPipeline, PipelineResult

    # Read file bytes
    inspection_bytes = inspection_file.read()
    thermal_bytes = thermal_file.read()

    # Validate non-empty
    if len(inspection_bytes) == 0:
        st.error("Inspection PDF is empty.")
        st.stop()
    if len(thermal_bytes) == 0:
        st.error("Thermal PDF is empty.")
        st.stop()

    # Save uploaded files to temp directory for inspection and debugging
    try:
        settings.ensure_dirs()
        temp_inspection_path = settings.temp_dir / inspection_file.name
        temp_thermal_path = settings.temp_dir / thermal_file.name
        temp_inspection_path.write_bytes(inspection_bytes)
        temp_thermal_path.write_bytes(thermal_bytes)
        logger.info("Saved uploaded PDFs to: {} and {}", temp_inspection_path, temp_thermal_path)
    except Exception as e:
        logger.warning("Failed to save uploaded PDFs to temp directory: {}", e)

    # Run pipeline with progress tracking
    progress = st.progress(0, text="Initializing pipeline...")
    status_container = st.empty()

    try:
        # Initialize pipeline
        progress.progress(5, text="Initializing AI service...")
        pipeline = DDRPipeline()

        # Health check on first run
        if st.session_state.health_check_passed is None:
            progress.progress(8, text="Testing Groq API connection...")
            health_ok = pipeline._llm.health_check()
            st.session_state.health_check_passed = health_ok
            if not health_ok:
                progress.empty()
                st.error(
                    "❌ **Groq API health check failed.** Possible causes:\n"
                    "- Invalid API key\n"
                    "- Model not available\n"
                    "- Network connectivity issue\n"
                    "- Rate limit exceeded\n\n"
                    "Check the logs for details."
                )
                st.stop()

        # Create status display
        with status_container.container():
            st.info("⏳ Processing... This may take 1-3 minutes depending on document size.")

        # Execute pipeline
        progress.progress(10, text="Parsing PDFs & extracting data...")
        result: PipelineResult = pipeline.run(
            inspection_pdf_path=inspection_file.name,
            thermal_pdf_path=thermal_file.name,
            inspection_bytes=inspection_bytes,
            thermal_bytes=thermal_bytes,
        )

        progress.progress(100, text="Complete!")

        # Store result in session state
        st.session_state.pipeline_result = result

    except Exception as e:
        progress.empty()
        status_container.empty()
        logger.exception("Pipeline execution failed")
        st.error(f"❌ Pipeline failed: {e}")
        st.stop()


# ── Display Results ────────────────────────────────────────────
if "pipeline_result" in st.session_state:
    from pipeline.orchestrator import PipelineResult

    result: PipelineResult = st.session_state.pipeline_result

    if result.success and result.ddr_report:
        st.success("✅ DDR generated successfully!")

        # ── Tabs for different views ───────────────────────────
        tab_summary, tab_findings, tab_json, tab_download = st.tabs([
            "📊 Summary",
            "🔍 Findings",
            "📋 Raw Data",
            "📥 Download",
        ])

        ddr = result.ddr_report

        # ── Summary Tab ───────────────────────────────────────
        with tab_summary:
            st.subheader("Executive Summary")
            st.write(ddr.executive_summary)

            st.subheader("Issue Summary")
            cols = st.columns(5)
            summary = ddr.property_issue_summary
            cols[0].metric("Total", summary.total_findings)
            cols[1].metric("🔴 Critical", summary.critical_count)
            cols[2].metric("🟠 High", summary.high_count)
            cols[3].metric("🟡 Medium", summary.medium_count)
            cols[4].metric("🟢 Low", summary.low_count)

            if summary.key_concerns:
                st.subheader("Key Concerns")
                for concern in summary.key_concerns:
                    st.write(f"• {concern}")

        # ── Findings Tab ──────────────────────────────────────
        with tab_findings:
            st.subheader(f"Area-wise Findings ({len(ddr.area_findings)})")

            for finding in ddr.area_findings:
                severity_colors = {
                    "critical": "🔴",
                    "high": "🟠",
                    "medium": "🟡",
                    "low": "🟢",
                }
                icon = severity_colors.get(finding.severity, "⚪")

                with st.expander(
                    f"{icon} {finding.area} — {finding.observation_type.replace('_', ' ').title()} "
                    f"[{finding.severity.upper()}]"
                ):
                    st.write(f"**Description:** {finding.description}")
                    st.write(f"**Severity:** {finding.severity.upper()} — {finding.severity_justification}")
                    st.write(f"**Root Cause:** {finding.root_cause}")

                    if finding.thermal_evidence.has_thermal_match:
                        st.info(f"🌡️ **Thermal Evidence:** {finding.thermal_evidence.thermal_summary}")

                    st.success(
                        f"**Recommendation ({finding.recommendation.priority}):** "
                        f"{finding.recommendation.action}"
                    )

            # Conflicts
            if ddr.conflicts_detected:
                st.subheader("⚠️ Conflicts Detected")
                for conflict in ddr.conflicts_detected:
                    st.warning(
                        f"**{conflict.area}:** {conflict.conflict_description}\n\n"
                        f"- Obs 1: {conflict.observation_1}\n"
                        f"- Obs 2: {conflict.observation_2}"
                    )

            # Missing information
            if ddr.missing_information:
                st.subheader("❓ Missing Information")
                for mi in ddr.missing_information:
                    st.warning(f"**{mi.item}:** {mi.impact}")

        # ── JSON Tab ──────────────────────────────────────────
        with tab_json:
            st.subheader("Structured DDR Data (JSON)")
            st.json(json.loads(ddr.model_dump_json()), expanded=False)

        # ── Download Tab ──────────────────────────────────────
        with tab_download:
            st.subheader("Download Report")

            if result.pdf_path:
                report_path = Path(result.pdf_path)
                if report_path.exists():
                    with open(report_path, "rb") as f:
                        file_bytes = f.read()

                    is_pdf = report_path.suffix.lower() == ".pdf"
                    st.download_button(
                        label=f"📥 Download {'PDF' if is_pdf else 'HTML'} Report",
                        data=file_bytes,
                        file_name=report_path.name,
                        mime="application/pdf" if is_pdf else "text/html",
                        type="primary",
                        use_container_width=True,
                    )

                    # Also offer JSON download
                    st.download_button(
                        label="📥 Download JSON Data",
                        data=ddr.model_dump_json(indent=2),
                        file_name="ddr_report.json",
                        mime="application/json",
                        use_container_width=True,
                    )
                else:
                    st.warning("Report file not found on disk.")
            else:
                st.warning("No report file was generated.")

            # Offer JSON regardless
            st.download_button(
                label="📥 Download Structured Data (JSON)",
                data=ddr.model_dump_json(indent=2),
                file_name="ddr_structured_data.json",
                mime="application/json",
            )

    elif result.error:
        st.error(f"❌ Pipeline failed at stage: **{result.stage_failed}**")
        st.error(result.error)
        st.info("Check the logs for details.")
