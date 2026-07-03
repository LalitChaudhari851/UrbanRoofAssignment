"""
PDF text and table extraction using PyMuPDF.

Design rationale:
- PyMuPDF (fitz) is used for ALL PDF operations — text, tables, and images.
- This avoids the complexity of managing multiple PDF libraries.
- Text is extracted page-by-page with page numbers preserved for traceability.
- Tables are extracted using PyMuPDF's built-in table finder (available since v1.23).
- Falls back to raw text extraction if structured extraction fails.
"""

from pathlib import Path

import fitz  # PyMuPDF
from loguru import logger
from pydantic import BaseModel


class PageContent(BaseModel):
    """Extracted content from a single PDF page."""

    page_number: int
    text: str
    tables: list[list[list[str]]]  # List of tables, each table is list of rows, each row is list of cells
    has_images: bool
    image_count: int


class ParsedDocument(BaseModel):
    """Complete parsed output from a PDF document."""

    filename: str
    total_pages: int
    pages: list[PageContent]
    metadata: dict[str, str]

    @property
    def full_text(self) -> str:
        """Concatenate all page text with page markers for LLM context."""
        sections = []
        for page in self.pages:
            sections.append(f"\n--- PAGE {page.page_number} ---\n{page.text}")
            if page.tables:
                for i, table in enumerate(page.tables, 1):
                    table_str = _format_table(table)
                    sections.append(f"\n[Table {i} on Page {page.page_number}]\n{table_str}")
        return "\n".join(sections)


def _format_table(table: list[list[str]]) -> str:
    """Format a table as a readable text representation."""
    if not table:
        return ""
    lines = []
    for row in table:
        lines.append(" | ".join(cell if cell else "" for cell in row))
    return "\n".join(lines)


def parse_pdf(file_path: str | Path, source_bytes: bytes | None = None) -> ParsedDocument:
    """
    Extract text, tables, and image metadata from a PDF.

    Args:
        file_path: Path to the PDF file (used for filename in output).
        source_bytes: Optional raw bytes of the PDF (for Streamlit uploaded files).
                      If provided, file_path is used only for the filename.

    Returns:
        ParsedDocument with page-by-page content.

    Raises:
        ValueError: If the PDF is empty or corrupted.
    """
    file_path = Path(file_path)
    logger.info("Parsing PDF: {}", file_path.name)

    try:
        if source_bytes:
            doc = fitz.open(stream=source_bytes, filetype="pdf")
        else:
            doc = fitz.open(str(file_path))
    except Exception as e:
        logger.error("Failed to open PDF '{}': {}", file_path.name, e)
        raise ValueError(f"Cannot open PDF '{file_path.name}'. File may be corrupted or not a valid PDF.") from e

    if doc.page_count == 0:
        doc.close()
        raise ValueError(f"PDF '{file_path.name}' has no pages.")

    pages: list[PageContent] = []

    for page_num in range(doc.page_count):
        page = doc[page_num]
        page_number = page_num + 1  # 1-indexed for human readability

        # --- Extract text ---
        text = _extract_page_text(page, page_number)

        # --- Extract tables ---
        tables = _extract_page_tables(page, page_number)

        # --- Count images ---
        image_list = page.get_images(full=True)
        image_count = len(image_list)

        pages.append(
            PageContent(
                page_number=page_number,
                text=text,
                tables=tables,
                has_images=image_count > 0,
                image_count=image_count,
            )
        )

    # --- Document metadata ---
    metadata = {}
    if doc.metadata:
        for key in ("title", "author", "subject", "creator", "creationDate"):
            if doc.metadata.get(key):
                metadata[key] = doc.metadata[key]

    total_pages = doc.page_count
    doc.close()

    logger.info(
        "Parsed '{}': {} pages, {} total images detected",
        file_path.name,
        total_pages,
        sum(p.image_count for p in pages),
    )

    return ParsedDocument(
        filename=file_path.name,
        total_pages=total_pages,
        pages=pages,
        metadata=metadata,
    )


def _extract_page_text(page: fitz.Page, page_number: int) -> str:
    """
    Extract text from a page with fallback strategies.

    Tries layout-preserving extraction first (preserves column structure),
    then falls back to standard extraction if result is too short.
    """
    # Try "text" mode first — standard extraction
    text = page.get_text("text").strip()

    if len(text) < 20:
        # Try "blocks" mode — sometimes captures more from complex layouts
        blocks = page.get_text("blocks")
        block_texts = [b[4] for b in blocks if b[6] == 0]  # type 0 = text blocks
        text = "\n".join(block_texts).strip()

    if len(text) < 10:
        logger.warning("Page {} has very little text ({} chars) — may be image-based", page_number, len(text))

    return text


def _extract_page_tables(page: fitz.Page, page_number: int) -> list[list[list[str]]]:
    """
    Extract tables from a page using PyMuPDF's table finder.

    Returns a list of tables. Each table is a list of rows.
    Each row is a list of cell strings.
    """
    tables = []
    try:
        tab_finder = page.find_tables()
        for table in tab_finder.tables:
            extracted = table.extract()
            # Clean up None values and whitespace
            cleaned = []
            for row in extracted:
                cleaned_row = [(cell.strip() if cell else "") for cell in row]
                # Skip completely empty rows
                if any(cell for cell in cleaned_row):
                    cleaned.append(cleaned_row)
            if cleaned:
                tables.append(cleaned)
    except Exception as e:
        logger.debug("Table extraction failed on page {}: {}", page_number, e)

    return tables
