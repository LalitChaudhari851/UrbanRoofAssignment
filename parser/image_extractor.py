"""
Image extraction from PDFs using PyMuPDF.

Design rationale:
- Extracts embedded images from PDF pages and saves them to disk.
- Filters out small images (logos, icons, decorative elements) using configurable
  minimum dimensions.
- Associates each image with its source page number and nearby text for
  observation-image linking in the final report.
- Handles various embedded image formats (JPEG, PNG, JPEG2000, CCITT).
"""

import io
from pathlib import Path

import fitz  # PyMuPDF
from loguru import logger
from PIL import Image
from pydantic import BaseModel

from config import settings


class ExtractedImage(BaseModel):
    """Metadata and path for an extracted image."""

    image_id: str
    source_page: int
    file_path: str
    width: int
    height: int
    nearby_text: str  # Text on the same page, for observation matching
    format: str
    y_position: float = 0.0

    class Config:
        arbitrary_types_allowed = True


def extract_images(
    file_path: str | Path,
    output_dir: str | Path,
    source_bytes: bytes | None = None,
    prefix: str = "img",
) -> list[ExtractedImage]:
    """
    Extract all relevant images from a PDF and save them to disk.

    Args:
        file_path: Path to the PDF (used for identification).
        output_dir: Directory to save extracted images.
        source_bytes: Optional raw PDF bytes (for uploaded files).
        prefix: Filename prefix for extracted images (e.g., "inspection", "thermal").

    Returns:
        List of ExtractedImage with file paths and metadata.
    """
    file_path = Path(file_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Extracting images from: {}", file_path.name)

    try:
        if source_bytes:
            doc = fitz.open(stream=source_bytes, filetype="pdf")
        else:
            doc = fitz.open(str(file_path))
    except Exception as e:
        logger.error("Failed to open PDF for image extraction: {}", e)
        return []

    extracted: list[ExtractedImage] = []
    image_counter = 0
    seen_xrefs: dict[int, tuple[str, int, int, str]] = {}  # xref -> (file_path, width, height, format)

    for page_num in range(doc.page_count):
        page = doc[page_num]
        page_number = page_num + 1

        # Get page text for association
        nearby_text = page.get_text("text").strip()
        # Truncate nearby text to first 500 chars — enough for matching
        nearby_text = nearby_text[:500] if nearby_text else "No text on this page"

        image_list = page.get_images(full=True)

        for img_index, img_info in enumerate(image_list):
            xref = img_info[0]
            
            # Find the position of the image on the current page
            rects = page.get_image_rects(xref)
            y_pos = rects[0].y0 if rects else 0.0

            # If image has already been extracted, reuse the cached metadata and file path
            if xref in seen_xrefs:
                cached_path, w, h, fmt = seen_xrefs[xref]
                image_counter += 1
                extracted.append(
                    ExtractedImage(
                        image_id=f"{prefix.upper()}-P{page_number}-{image_counter}",
                        source_page=page_number,
                        file_path=cached_path,
                        width=w,
                        height=h,
                        nearby_text=nearby_text,
                        format=fmt,
                        y_position=y_pos,
                    )
                )
                continue

            try:
                img = _extract_single_image(doc, xref)
                if img is None:
                    continue

                # Filter by minimum dimensions
                if img.width < settings.min_image_width or img.height < settings.min_image_height:
                    logger.debug(
                        "Skipping small image on page {} ({}x{})",
                        page_number,
                        img.width,
                        img.height,
                    )
                    continue

                image_counter += 1
                img_format = "png" if img.mode == "RGBA" else "jpeg"
                filename = f"{prefix}_p{page_number}_{image_counter}.{img_format}"
                save_path = output_dir / filename

                # Save with quality setting
                if img_format == "jpeg":
                    # Convert RGBA to RGB for JPEG
                    if img.mode == "RGBA":
                        img = img.convert("RGB")
                    img.save(str(save_path), "JPEG", quality=settings.image_quality)
                else:
                    img.save(str(save_path), "PNG")

                # Cache the extracted image path and size info
                seen_xrefs[xref] = (str(save_path), img.width, img.height, img_format)

                extracted.append(
                    ExtractedImage(
                        image_id=f"{prefix.upper()}-P{page_number}-{image_counter}",
                        source_page=page_number,
                        file_path=str(save_path),
                        width=img.width,
                        height=img.height,
                        nearby_text=nearby_text,
                        format=img_format,
                        y_position=y_pos,
                    )
                )

            except Exception as e:
                logger.warning(
                    "Failed to extract image {} on page {}: {}",
                    img_index,
                    page_number,
                    e,
                )
                continue

    doc.close()
    logger.info("Extracted {} images from '{}'", len(extracted), file_path.name)
    return extracted


def _extract_single_image(doc: fitz.Document, xref: int) -> Image.Image | None:
    """
    Extract a single image by its xref from the PDF.

    Handles various image formats including JPEG, PNG, and raw pixel data.
    Returns a PIL Image or None if extraction fails.
    """
    try:
        base_image = doc.extract_image(xref)
        if not base_image:
            return None

        image_bytes = base_image["image"]
        img = Image.open(io.BytesIO(image_bytes))

        # Handle CMYK images by converting to RGB
        if img.mode == "CMYK":
            img = img.convert("RGB")

        return img

    except Exception as e:
        logger.debug("Image extraction failed for xref {}: {}", xref, e)
        return None
