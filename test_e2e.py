"""
End-to-end integration test for the DDR Generator pipeline.

Creates minimal test PDFs in-memory and runs the full pipeline
to verify every stage works: parsing → extraction → LLM → report.
"""

import fitz  # PyMuPDF
from pathlib import Path
from config import settings
from utils.logger import setup_logging

setup_logging()

# ── Create test PDFs ────────────────────────────────────────────

def create_test_inspection_pdf(path: Path) -> None:
    """Create a minimal inspection report PDF for testing."""
    doc = fitz.open()

    # Page 1: Client info
    page = doc.new_page()
    page.insert_text(
        (72, 100),
        "INSPECTION REPORT\n\n"
        "Client Name: Mr. Rajesh Kumar\n"
        "Property Address: Flat 301, Green Valley Apartments, Pune\n"
        "Property Type: 3 BHK Apartment\n"
        "Inspection Date: 15-Jun-2026\n"
        "Inspector: Amit Sharma\n"
        "Property Age: 8 years\n"
        "Built-up Area: 1200 sq ft",
        fontsize=12,
    )

    # Page 2: Observations
    page2 = doc.new_page()
    page2.insert_text(
        (72, 80),
        "AREA-WISE OBSERVATIONS\n\n"
        "1. Master Bedroom - East Wall\n"
        "   Observation: Dampness and paint spalling observed on the east wall\n"
        "   near the window. Efflorescence deposits visible.\n"
        "   Side: Positive side\n\n"
        "2. Bathroom 1 - Ceiling\n"
        "   Observation: Active water seepage from ceiling near the shower area.\n"
        "   Water dripping observed during inspection. Tile joint gaps present.\n"
        "   Side: Negative side\n\n"
        "3. Terrace\n"
        "   Observation: Cracks observed on the terrace floor slab.\n"
        "   Waterproofing membrane appears degraded.\n"
        "   Vegetation growth near drain outlet.\n"
        "   Side: Positive side\n\n"
        "4. Kitchen - North Wall\n"
        "   Observation: Minor plumbing leak near the sink area.\n"
        "   Dampness on the wall behind the kitchen counter.\n"
        "   Side: Negative side",
        fontsize=11,
    )

    # Page 3: Summary
    page3 = doc.new_page()
    page3.insert_text(
        (72, 80),
        "INSPECTION SUMMARY\n\n"
        "The property shows multiple signs of moisture-related issues.\n"
        "Active seepage in Bathroom 1 requires immediate attention.\n"
        "Terrace waterproofing has failed and needs complete re-treatment.\n"
        "Overall condition: Requires significant maintenance.\n\n"
        "INSPECTION CHECKLIST\n"
        "Dampness: Yes (multiple areas)\n"
        "Leakage: Yes (Bathroom 1)\n"
        "Cracks: Yes (Terrace)\n"
        "Structural Issues: No major structural concerns\n"
        "Plumbing: Minor leak in Kitchen\n"
        "Waterproofing: Failed on Terrace",
        fontsize=11,
    )

    doc.save(str(path))
    doc.close()
    print(f"Created test inspection PDF: {path}")


def create_test_thermal_pdf(path: Path) -> None:
    """Create a minimal thermal report PDF for testing."""
    doc = fitz.open()

    # Page 1: Thermal finding 1
    page = doc.new_page()
    page.insert_text(
        (72, 80),
        "THERMAL INSPECTION REPORT\n\n"
        "Thermal Image: IR_001\n"
        "Area: Master Bedroom - East Wall\n"
        "Hotspot Temperature: 28.5°C\n"
        "Coldspot Temperature: 23.1°C\n"
        "Temperature Differential: 5.4°C\n"
        "Emissivity: 0.95\n"
        "Reflected Temperature: 25°C\n"
        "Finding: Significant temperature differential indicating\n"
        "moisture presence behind the wall surface.",
        fontsize=11,
    )

    # Page 2: Thermal finding 2
    page2 = doc.new_page()
    page2.insert_text(
        (72, 80),
        "Thermal Image: IR_002\n"
        "Area: Bathroom 1 - Ceiling\n"
        "Hotspot Temperature: 30.2°C\n"
        "Coldspot Temperature: 22.8°C\n"
        "Temperature Differential: 7.4°C\n"
        "Emissivity: 0.95\n"
        "Reflected Temperature: 25°C\n"
        "Finding: Large temperature differential confirming active\n"
        "water ingress through the ceiling slab.\n\n"
        "Thermal Image: IR_003\n"
        "Area: Terrace Floor\n"
        "Hotspot Temperature: 45.0°C\n"
        "Coldspot Temperature: 38.5°C\n"
        "Temperature Differential: 6.5°C\n"
        "Emissivity: 0.93\n"
        "Reflected Temperature: 30°C\n"
        "Finding: Uneven temperature distribution suggesting\n"
        "trapped moisture under the waterproofing layer.",
        fontsize=11,
    )

    doc.save(str(path))
    doc.close()
    print(f"Created test thermal PDF: {path}")


# ── Run pipeline ────────────────────────────────────────────────

if __name__ == "__main__":
    settings.ensure_dirs()

    test_dir = settings.temp_dir / "test_pdfs"
    test_dir.mkdir(parents=True, exist_ok=True)

    inspection_path = test_dir / "test_inspection.pdf"
    thermal_path = test_dir / "test_thermal.pdf"

    print("=" * 60)
    print("CREATING TEST PDFs")
    print("=" * 60)
    create_test_inspection_pdf(inspection_path)
    create_test_thermal_pdf(thermal_path)

    print("\n" + "=" * 60)
    print("RUNNING FULL PIPELINE")
    print("=" * 60)

    from pipeline.orchestrator import DDRPipeline

    pipeline = DDRPipeline()
    result = pipeline.run(
        inspection_pdf_path=inspection_path,
        thermal_pdf_path=thermal_path,
    )

    print("\n" + "=" * 60)
    print("RESULTS")
    print("=" * 60)
    print(f"Success: {result.success}")
    print(f"Error: {result.error}")
    print(f"Stage failed: {result.stage_failed}")

    if result.ddr_report:
        ddr = result.ddr_report
        print(f"\nExecutive Summary: {ddr.executive_summary[:200]}...")
        print(f"Total findings: {ddr.property_issue_summary.total_findings}")
        print(f"Critical: {ddr.property_issue_summary.critical_count}")
        print(f"High: {ddr.property_issue_summary.high_count}")
        print(f"Medium: {ddr.property_issue_summary.medium_count}")
        print(f"Low: {ddr.property_issue_summary.low_count}")
        print(f"Conflicts: {len(ddr.conflicts_detected)}")
        print(f"Missing info: {len(ddr.missing_information)}")
        print(f"\nArea findings:")
        for f in ddr.area_findings:
            print(f"  [{f.severity.upper()}] {f.area}: {f.description[:80]}...")

    if result.pdf_path:
        print(f"\nReport saved: {result.pdf_path}")
    else:
        print("\nNo report file generated.")

    print("\n" + "=" * 60)
    if result.success:
        print("[PASS] END-TO-END TEST PASSED")
    else:
        print("[FAIL] END-TO-END TEST FAILED")
    print("=" * 60)
