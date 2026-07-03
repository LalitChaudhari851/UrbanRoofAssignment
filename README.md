# DDR Generator — AI-Powered Detailed Diagnostic Report System

An AI-powered system that automatically generates structured, professional **Detailed Diagnostic Reports (DDR)** from building inspection reports and thermal imaging PDFs.

---

## Project Overview

Building inspection reports are often unstructured, text-heavy, and separated from thermal imaging data. The **DDR Generator** bridges this gap by automatically extracting observations and thermal data, performing layout-aware coordinate image mapping, and generating a mathematically consistent, professional PDF diagnostics report using Llama-3.3-70B on Groq.

### What It Does

Takes two raw PDF inputs:
1. **Inspection Report** — contains area-wise observations, checklist tables, and inspection photographs.
2. **Thermal Report** — contains raw thermographic measurements (hotspots, coldspots, differentials, and thermal filenames).

Produces a unified professional DDR containing:
* **Property Issue Summary**: High-level severity counts and condition evaluation (dynamically calculated in Python for absolute mathematical consistency).
* **Area-wise Observations**: Merged and deduplicated findings linked with trace pages.
* **Coordinate-Mapped Image Evidence**: Photos mapped precisely to the correct findings on each page using vertical layout coordinates.
* **Actionable Recommendations**: Standard-aligned prioritization and repair rationales.
* **Conflict & Omission Detection**: Surfaces logical inconsistencies and data gaps (e.g., missing property age/area).

---

## System Architecture

```
                               +----------------------------+
                               |    Upload PDFs (Streamlit)  |
                               +--------------+-------------+
                                              |
                                              v
                               +----------------------------+
                               |     Parser & Extractor     |
                               |  - Text/Tables (PyMuPDF)   |
                               |  - Image Coordinates       |
                               +--------------+-------------+
                                              |
                                              v
                               +----------------------------+
                               |    AI Extraction & Reason  |
                               |  - Groq API Wrapper        |
                               |  - Llama 3.3 70B (JSON)    |
                               +--------------+-------------+
                                              |
                                              v
                               +----------------------------+
                               |   Python Post-Processing   |
                               |  - Dynamic severity counts |
                               |  - Layout Image Matching   |
                               +--------------+-------------+
                                              |
                                              v
                               +----------------------------+
                               |      Jinja2 Template       |
                               |  - HTML Renders + Base64   |
                               +--------------+-------------+
                                              |
                                              v
                               +----------------------------+
                               |    WeasyPrint Renderer     |
                               |  - Professional PDF output |
                               +----------------------------+
```

### Pipeline Stages

1. **PDF Parsing**: PyMuPDF extracts text, tables, and images.
2. **Image Coordinate Extraction**: Pillow and PyMuPDF extract raw images and record their visual vertical coordinate (`y_position`) on each page.
3. **Observation Extraction (LLM Call 1)**: Structures observation details and client metadata. Crucially extracts checklist tables and Moderate/Yes flags (e.g., RCC Column/Beam cracks, concealed plumbing leakage).
4. **Thermal Finding Extraction (LLM Call 2)**: Structures hotspot/coldspot values and prevents hallucinated room names by assigning `"Not Available"` if the location is not in the text.
5. **DDR Generation (LLM Call 3)**: Combines, deduplicates, and reasons about observations, root causes, and recommendations.
6. **Dynamic Counting & Image Mapping**: Python post-processing recalculates severity totals and associates photos with their specific finding description using layout coordinates.
7. **Report Rendering**: Generates a print-ready HTML page and converts it to a professional PDF with WeasyPrint.

---

## Tech Stack

* **Front-end**: Streamlit (web dashboard)
* **AI Model**: Llama-3.3-70B-Versatile (via Groq API)
* **Data Validation**: Pydantic v2 (strict JSON schemas)
* **PDF Operations**: PyMuPDF (fitz)
* **Image Processing**: Pillow
* **HTML Templating**: Jinja2
* **PDF Rendering**: WeasyPrint (HTML-to-PDF engine)
* **Logging**: Loguru

---

## Setup & Run Instructions

### 1. Prerequisites
* Python 3.11+
* A Groq API Key ([create a free Groq account](https://console.groq.com/keys))

### 2. Installation

Clone the repository and install the dependencies:
```bash
pip install -r requirements.txt
```

#### WeasyPrint System Dependencies:
For PDF conversion, WeasyPrint requires system-level libraries:
* **Windows**: Install the [GTK3 Runtime for Windows](https://github.com/tschoonj/GTK-for-Windows-Runtime-Environment-Installer/releases) or install via `conda install -c conda-forge weasyprint`.
* **macOS**: `brew install pango`
* **Linux**: `apt install libpango-1.0-0 libpangocairo-1.0-0 libgdk-pixbuf2.0-0 libffi-dev libcairo2`

*Note: If WeasyPrint is not installed, the application will automatically fall back to saving a fully functional HTML report format.*

### 3. Environment Configuration

Copy `.env.example` to `.env`:
```bash
copy .env.example .env
```
Open `.env` and fill in your `GROQ_API_KEY`:
```env
GROQ_API_KEY=gsk_your_actual_key_here
```

### 4. Running the App

Start the Streamlit application:
```bash
streamlit run app.py
```
Open your browser to [http://localhost:8501](http://localhost:8501).

---

## Sample Outputs & Screenshots

The generated report contains a professional CSS page layout, collapsible navigation, and clear visual tables.

### Streamlit Dashboard
```
+-----------------------------------------------------------------+
| DDR Generator Dashboard                                         |
|                                                                 |
| [Upload Inspection PDF]                  [Upload Thermal PDF]   |
|                                                                 |
|   ====================================================          |
|   [                  Generate DDR                    ]          |
|   ====================================================          |
+-----------------------------------------------------------------+
```

### Sample Generated DDR Layout
* **Executive Summary**: High-level structural assessment.
* **Metadata Table**: Property type, inspection date, client name.
* **Severity Counts Matrix**: Dynamic counts (e.g. Critical: 0, High: 6, Medium: 6, Low: 3).
* **Observed Findings**: Finding titles, description text, specific temperature differential boxes (e.g., `5.4 °C`), and exact visual photo evidence mapped coordinates-wise.
* **Corrective Recommendations**: Prioritized remediation actions.

---

## Future Improvements

* **Multimodal Image Parsing**: Incorporate Llama-3.2-Vision to analyze inspection photographs directly for defect confirmation.
* **Trapped-Moisture Map Overlay**: Build interactive temperature-differential color maps overlaying the floorplan.
* **OCR Support**: Add Tesseract OCR fallback for scanned documents lacking a text-layer.
* **Excel Export**: Add structured spreadsheets exporting for contractor quote planning.
