"""
Report builder — renders DDR data into a professional PDF.

Design rationale:
- Uses Jinja2 to render structured DDR data into HTML.
- Uses WeasyPrint to convert HTML to a professionally formatted PDF.
- Associates extracted images with findings by matching page numbers.
- Falls back gracefully if WeasyPrint is not available (saves HTML instead).
- Images are embedded as base64 data URIs to avoid path issues in PDF rendering.
"""

import base64
from pathlib import Path

import fitz  # PyMuPDF
from jinja2 import Environment, FileSystemLoader
from loguru import logger

from models.schemas import DDRReport
from parser.image_extractor import ExtractedImage


class ReportBuilder:
    """
    Builds a professional DDR report from structured data.

    Workflow:
    1. Match extracted images to findings by page number / area.
    2. Convert images to base64 for embedding.
    3. Render DDR data through Jinja2 HTML template.
    4. Convert HTML to PDF using WeasyPrint.
    """

    def __init__(self) -> None:
        template_dir = Path(__file__).parent.parent / "templates"
        self._env = Environment(
            loader=FileSystemLoader(str(template_dir)),
            autoescape=True,
        )
        self._env.filters["b64image"] = _b64_image_filter

    def build(
        self,
        ddr: DDRReport,
        inspection_images: list[ExtractedImage],
        thermal_images: list[ExtractedImage],
        output_path: str | Path,
        inspection_pdf_path: str | Path | None = None,
        inspection_bytes: bytes | None = None,
    ) -> str:
        """
        Build the final DDR PDF.

        Args:
            ddr: The complete DDR report data.
            inspection_images: Images extracted from the inspection PDF.
            thermal_images: Images extracted from the thermal PDF.
            output_path: Where to save the PDF.
            inspection_pdf_path: Path to the inspection report PDF.
            inspection_bytes: Raw bytes of the inspection PDF.

        Returns:
            Path to the generated PDF file.
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Build image lookup: page_number → list of images
        inspection_image_map = _build_image_map(inspection_images)
        thermal_image_map = _build_image_map(thermal_images)

        # Associate images with findings using layout-aware mapping
        findings_with_images = _associate_images(
            ddr.area_findings,
            inspection_image_map,
            thermal_image_map,
            inspection_images,
            inspection_pdf_path,
            inspection_bytes,
        )

        # Render HTML
        logger.info("Rendering HTML report...")
        template = self._env.get_template("report.html")
        html_content = template.render(
            ddr=ddr,
            findings_with_images=findings_with_images,
            inspection_images=inspection_images,
            thermal_images=thermal_images,
        )

        # Save HTML (always useful for debugging)
        html_path = output_path.with_suffix(".html")
        html_path.write_text(html_content, encoding="utf-8")
        logger.info("HTML report saved: {}", html_path)

        # Convert to PDF
        try:
            from weasyprint import HTML

            logger.info("Rendering PDF with WeasyPrint...")
            HTML(string=html_content, base_url=str(output_path.parent)).write_pdf(
                str(output_path)
            )
            logger.info("PDF report saved: {}", output_path)
            return str(output_path)

        except ImportError:
            logger.warning(
                "WeasyPrint not installed — PDF generation skipped. "
                "HTML report is available at: {}",
                html_path,
            )
            return str(html_path)

        except Exception as e:
            logger.error("WeasyPrint PDF rendering failed: {}", e)
            logger.info("Falling back to HTML output: {}", html_path)
            return str(html_path)


def _build_image_map(images: list[ExtractedImage]) -> dict[int, list[ExtractedImage]]:
    """Group images by source page number."""
    image_map: dict[int, list[ExtractedImage]] = {}
    for img in images:
        image_map.setdefault(img.source_page, []).append(img)
    return image_map


def _associate_images(
    findings: list,
    inspection_map: dict[int, list[ExtractedImage]],
    thermal_map: dict[int, list[ExtractedImage]],
    all_inspection_images: list[ExtractedImage],
    inspection_pdf_path: str | Path | None = None,
    inspection_bytes: bytes | None = None,
) -> list[dict]:
    """
    Associate extracted images with DDR findings using a layout-aware coordinate matching strategy.

    If layout parsing fails, falls back gracefully to page-based association.
    """
    # 1. Parse description blocks with their coordinates from the inspection PDF
    page_description_blocks = {}
    if inspection_pdf_path or inspection_bytes:
        try:
            if inspection_bytes:
                doc = fitz.open(stream=inspection_bytes, filetype="pdf")
            else:
                doc = fitz.open(str(inspection_pdf_path))

            for page_num in range(doc.page_count):
                page = doc[page_num]
                blocks = page.get_text("blocks")
                desc_blocks = []
                for b in blocks:
                    text = b[4].strip()
                    if "description" in text.lower():
                        is_positive = "positive" in text.lower()
                        desc_blocks.append({
                            "y0": b[1],
                            "text": text,
                            "is_positive": is_positive,
                        })
                # Sort description blocks vertically
                desc_blocks.sort(key=lambda x: x["y0"])
                page_description_blocks[page_num + 1] = desc_blocks
            doc.close()
            logger.info("Successfully parsed layout for coordinate-based image association.")
        except Exception as e:
            logger.warning("Failed to parse PDF layout for description blocks: {}", e)

    # 2. Map inspection images to description blocks by coordinates
    # key: (page_num, desc_block_idx) -> list of ExtractedImage
    desc_block_images = {}

    for img in all_inspection_images:
        p = img.source_page
        y_img = img.y_position

        d_blocks = page_description_blocks.get(p, [])
        matched_idx = None

        # Find the description block directly above this image on the same page
        for idx, db in enumerate(d_blocks):
            if db["y0"] <= y_img:
                matched_idx = idx

        # If no description block is above it on the current page, check the previous page
        if matched_idx is None and p > 1:
            prev_blocks = page_description_blocks.get(p - 1, [])
            if prev_blocks:
                # Map to the last description block of the previous page
                matched_idx = len(prev_blocks) - 1
                desc_block_images.setdefault((p - 1, matched_idx), []).append(img)
                continue

        if matched_idx is not None:
            desc_block_images.setdefault((p, matched_idx), []).append(img)

    results = []

    for finding in findings:
        finding_images: list[str] = []  # base64 data URIs
        thermal_evidence_images: list[str] = []

        # Try layout-aware mapping first
        matched_images = []
        if page_description_blocks and finding.source_pages:
            p = finding.source_pages[0]
            d_blocks = page_description_blocks.get(p, [])

            # Find the description block on page `p` that matches this finding
            matched_block_idx = None
            finding_area = finding.area.lower()
            finding_side = finding.positive_or_negative.lower()

            for idx, db in enumerate(d_blocks):
                # Match side (positive vs negative description)
                db_is_positive = db["is_positive"]
                finding_is_positive = "positive" in finding_side
                if db_is_positive != finding_is_positive:
                    continue

                # Match area text (check if finding area words are in description text, or vice versa)
                db_text_lower = db["text"].lower()
                area_words = [w for w in finding_area.replace("-", " ").split() if len(w) > 3]
                if not area_words:
                    area_words = [finding_area]

                if any(w in db_text_lower for w in area_words) or finding_area in db_text_lower:
                    matched_block_idx = idx
                    break

            if matched_block_idx is not None:
                matched_images = desc_block_images.get((p, matched_block_idx), [])

        # Convert matched layout images to base64
        for img in matched_images:
            b64 = _image_to_base64(img.file_path, img.format)
            if b64:
                finding_images.append(b64)

        # Fallback to page-based association if layout-aware mapping found nothing
        if not finding_images:
            for page in finding.source_pages:
                for img in inspection_map.get(page, []):
                    b64 = _image_to_base64(img.file_path, img.format)
                    if b64 and b64 not in finding_images:
                        finding_images.append(b64)

        # Match thermal images by thermal evidence
        if finding.thermal_evidence and finding.thermal_evidence.has_thermal_match:
            target_id = finding.thermal_evidence.thermal_image_id
            target_id_clean = target_id.strip().lower() if target_id else None

            # First attempt: Match by specific thermal image ID (e.g., IR_001) in page text
            if target_id_clean and target_id_clean not in ("not available", "null", "none", ""):
                for page_images in thermal_map.values():
                    for img in page_images:
                        if target_id_clean in img.nearby_text.lower():
                            b64 = _image_to_base64(img.file_path, img.format)
                            if b64 and b64 not in thermal_evidence_images:
                                thermal_evidence_images.append(b64)

            # Second attempt: Fallback to tight area match
            if not thermal_evidence_images:
                for page_images in thermal_map.values():
                    for img in page_images:
                        area_lower = finding.area.lower()
                        nearby_lower = img.nearby_text.lower()

                        # Full area name check
                        if area_lower in nearby_lower:
                            b64 = _image_to_base64(img.file_path, img.format)
                            if b64 and b64 not in thermal_evidence_images:
                                thermal_evidence_images.append(b64)
                        # Strong word match (all words > 3 chars must match, not just any)
                        elif len(area_lower) > 4:
                            words = [w for w in area_lower.split() if len(w) > 3]
                            if words and all(w in nearby_lower for w in words):
                                b64 = _image_to_base64(img.file_path, img.format)
                                if b64 and b64 not in thermal_evidence_images:
                                    thermal_evidence_images.append(b64)

        results.append({
            "finding": finding,
            "inspection_images": finding_images[:3],  # Limit to 3 per finding
            "thermal_images": thermal_evidence_images[:2],  # Limit to 2 per finding
        })

    return results


def _image_to_base64(file_path: str, img_format: str) -> str | None:
    """Convert an image file to a base64 data URI for HTML embedding."""
    try:
        path = Path(file_path)
        if not path.exists():
            return None
        data = path.read_bytes()
        mime = "image/jpeg" if img_format.lower() in ("jpeg", "jpg") else "image/png"
        return f"data:{mime};base64,{base64.b64encode(data).decode()}"
    except Exception as e:
        logger.debug("Failed to encode image {}: {}", file_path, e)
        return None


def _b64_image_filter(file_path: str, img_format: str = "jpeg") -> str:
    """Jinja2 filter to convert image path to base64 data URI."""
    result = _image_to_base64(file_path, img_format)
    return result or ""
