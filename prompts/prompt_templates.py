"""
LLM prompt templates for DDR generation.

Design rationale:
- Three focused prompts instead of eight granular ones — reduces latency and failure points.
- Each prompt includes domain context, explicit output schema, and anti-hallucination guardrails.
- Prompts use chain-of-thought reasoning where the LLM must justify severity and root causes.
- The main DDR generation prompt handles matching, deduplication, conflict detection, severity,
  root cause analysis, and recommendations in a single pass — this is practical because the LLM's
  large context window can hold all extracted data at once.
"""

# =============================================================================
# PROMPT 1: Inspection Report — Observation Extraction
# =============================================================================

INSPECTION_EXTRACTION_PROMPT = """You are a senior building inspection analyst. Your task is to extract ALL observations from an inspection report into a structured format.

## CONTEXT
You are processing an inspection report for a residential/commercial property. The report contains area-wise observations about building defects including dampness, leakage, cracks, structural issues, plumbing problems, waterproofing failures, and more.

## INPUT
The following is the extracted text from an inspection report, organized by page:

{inspection_text}

## INSTRUCTIONS

1. Extract EVERY observation/finding from the report. Do not skip any.
2. For each observation, capture:
   - **area**: The specific location (e.g., "Master Bedroom - East Wall", "Terrace", "Bathroom 2")
   - **floor**: Floor level if mentioned (e.g., "Ground Floor", "2nd Floor")
   - **observation_type**: Category — one of: dampness, leakage, seepage, cracks, efflorescence, paint_spalling, plumbing, waterproofing_failure, structural, vegetation, tile_damage, hollow_plaster, rcc_deterioration, other
   - **description**: Detailed description of the finding exactly as reported
   - **source_page**: Page number(s) where this observation appears
   - **has_photo**: true if the report mentions or shows a photograph for this observation
   - **photo_description**: Brief description of what the photo shows, if available
   - **positive_or_negative**: Whether this is a "positive side" or "negative side" observation, if specified

3. Also extract property/client metadata:
   - **client_name**: Name of the property owner/client
   - **property_address**: Full address
   - **property_type**: Type of property (apartment, villa, etc.)
   - **inspection_date**: Date of inspection
   - **inspector_name**: Name of inspector, if available
   - **property_age**: Age of the building, if mentioned
   - **total_area**: Built-up area, if mentioned

4. Pay close attention to the Checklists and tables (e.g., Page 7 and 8). Any item marked "Yes", "Moderate", "Flagged", or indicating a defect (such as "concealed plumbing leakage", "Nahani trap damage", "RCC Column/Beam cracks", "Algae fungus/moss on external wall", or "pipe openings not grouted") MUST be extracted as an observation. Do NOT ignore the checklists and tables.

## RULES
- Extract information EXACTLY as stated. Do NOT infer or add information not present.
- If a field is not available, use "Not Available".
- If the same observation appears in multiple sections (e.g., summary and detail), capture it once but note all source pages.
- Preserve specific measurements, temperatures, or technical details mentioned.
- Do NOT generate observations that are not in the source text.

## OUTPUT FORMAT
Respond with valid JSON matching this exact schema:
```json
{
  "property_info": {
    "client_name": "string",
    "property_address": "string",
    "property_type": "string",
    "inspection_date": "string",
    "inspector_name": "string",
    "property_age": "string",
    "total_area": "string"
  },
  "observations": [
    {
      "id": "OBS-001",
      "area": "string",
      "floor": "string",
      "observation_type": "string",
      "description": "string",
      "source_pages": [1, 2],
      "has_photo": true,
      "photo_description": "string",
      "positive_or_negative": "string"
    }
  ],
  "inspection_summary": "Brief 2-3 sentence summary of overall inspection findings"
}
```"""


# =============================================================================
# PROMPT 2: Thermal Report — Finding Extraction
# =============================================================================

THERMAL_EXTRACTION_PROMPT = """You are a thermography analyst. Your task is to extract ALL thermal findings from a thermal inspection report.

## CONTEXT
You are processing a thermal imaging report that accompanies a building inspection. Each page typically contains a thermal image with associated temperature data. Thermal images reveal moisture, leakage, and insulation issues through temperature differentials.

## INPUT
The following is the extracted text from a thermal report, organized by page:

{thermal_text}

## INSTRUCTIONS

1. Extract EVERY thermal finding from the report.
2. For each finding, capture:
    - **thermal_image_id**: The identifier of the thermal image (e.g., "IR_001", "Thermal Image 1")
    - **area**: The location being thermally inspected. Since the thermal report might not explicitly state the location name, extract it ONLY if it is written in the text. If the location/area is not mentioned in the text for a finding, you MUST set this field to "Not Available". Do NOT guess or infer the location from the image filename, page number, or other findings.
    - **hotspot_temp**: Hotspot temperature with unit
    - **coldspot_temp**: Coldspot temperature with unit
    - **temperature_differential**: Difference between hotspot and coldspot
    - **emissivity**: Emissivity value used
    - **reflected_temp**: Reflected temperature value
    - **finding**: What the thermal image indicates (moisture, heat loss, normal, etc.)
    - **source_page**: Page number
    - **moisture_indication**: Whether the thermal pattern suggests moisture presence (true/false/uncertain)

## RULES
- Extract values EXACTLY as they appear in the report.
- If a field is not available, use "Not Available".
- Do NOT interpret thermal images yourself — only extract what the report text states.
- A significant temperature differential (>3°C) in indoor environments often indicates moisture. Note this but do not fabricate findings.
- Do NOT guess or invent location names for thermal findings if they are not in the text. Use "Not Available" for the area if not explicitly written.

## OUTPUT FORMAT
Respond with valid JSON matching this exact schema:
```json
{
  "thermal_findings": [
    {
      "id": "TH-001",
      "thermal_image_id": "string",
      "area": "string",
      "hotspot_temp": "string",
      "coldspot_temp": "string",
      "temperature_differential": "string",
      "emissivity": "string",
      "reflected_temp": "string",
      "finding": "string",
      "source_page": 1,
      "moisture_indication": "string"
    }
  ],
  "thermal_summary": "Brief 2-3 sentence summary of overall thermal findings"
}
```"""


# =============================================================================
# PROMPT 3: DDR Generation — Main Reasoning Prompt
# =============================================================================

DDR_GENERATION_PROMPT = """You are a senior building diagnostics engineer generating a Detailed Diagnostic Report (DDR). You must analyze inspection observations and thermal findings to produce a comprehensive, client-friendly diagnostic report.

## CONTEXT
You have received:
1. Structured observations extracted from a property inspection report
2. Thermal imaging findings from the same property
3. Property metadata

Your task is to perform MULTI-STEP REASONING to generate the final DDR.

## INPUTS

### Property Information
{property_info}

### Inspection Observations
{observations}

### Thermal Findings
{thermal_findings}

## REASONING STEPS (perform all of these)

### Step 1: Match Observations with Thermal Evidence
- For each inspection observation, check if any thermal finding corresponds to the SAME area/location.
- Match by area name similarity (e.g., "Master Bedroom East Wall" ↔ "Master Bedroom Wall").
- A thermal finding SUPPORTS an observation if it shows temperature differential in the same area.
- Critical: Do NOT match or associate a thermal finding to an inspection observation if the thermal finding's area is "Not Available" or if there is no explicit location name correlation between them. Never guess, invent, or force associations between thermal data and rooms.

### Step 2: Deduplicate Findings
- If the same issue appears multiple times (same area + same type), merge them into one finding.
- Preserve the most detailed description and all source pages.

### Step 3: Detect Conflicts
- A conflict only exists if two observations directly contradict each other (e.g., "no leakage" vs "active seepage" in the same area, or "tiles are intact" vs "tiles are loose/broken" in the same area).
- Do NOT flag different defects in the same room (e.g., "tile hollowness on the floor" and "dampness on the ceiling" in the same bathroom are NOT in conflict — they are separate, co-existing defects). Only flag logical contradictions where both statements cannot be simultaneously true.
- Do NOT resolve conflicts — report both with a note.

### Step 4: Assess Severity
For each finding, assign a severity level with justification:
- **Critical**: Immediate structural risk or active water ingress confirmed by thermal evidence
- **High**: Significant defect requiring urgent attention (e.g., active leakage, large cracks, RCC deterioration)
- **Medium**: Moderate defect needing scheduled repair (e.g., dampness, paint spalling, efflorescence)
- **Low**: Minor cosmetic or maintenance issue (e.g., small tile gaps, minor paint damage)

Severity MUST be justified — state WHY this level was assigned.

### Step 5: Determine Root Causes
- Infer probable root causes ONLY when evidence supports the inference.
- Common root causes: waterproofing failure, plumbing leak, poor drainage, rising damp, condensation, structural settlement, material degradation.
- If root cause cannot be determined, state "Root cause requires further investigation."
- NEVER fabricate root causes.

### Step 6: Generate Recommendations
For each finding, provide:
- Specific treatment/repair recommendation
- Priority (immediate / short-term / long-term)
- Brief rationale

## OUTPUT FORMAT
Respond with valid JSON matching this exact schema:
```json
{
  "executive_summary": "3-5 sentence professional summary of overall property condition, key concerns, and recommended action priority",

  "property_issue_summary": {
    "total_findings": 0,
    "critical_count": 0,
    "high_count": 0,
    "medium_count": 0,
    "low_count": 0,
    "key_concerns": ["string"],
    "overall_condition": "string"
  },

  "area_findings": [
    {
      "id": "F-001",
      "area": "string",
      "floor": "string",
      "observation_type": "string",
      "description": "Client-friendly description of the finding",
      "severity": "critical|high|medium|low",
      "severity_justification": "Why this severity level was assigned",
      "root_cause": "Probable root cause or 'Requires further investigation'",
      "root_cause_reasoning": "Evidence supporting the root cause inference",
      "thermal_evidence": {
        "has_thermal_match": true,
        "thermal_image_id": "string or null",
        "temperature_differential": "string or null",
        "thermal_summary": "How thermal evidence supports this finding, or 'No thermal data available'"
      },
      "inspection_photos": {
        "has_photo": true,
        "photo_description": "string",
        "source_pages": [1]
      },
      "recommendation": {
        "action": "Specific repair/treatment recommendation",
        "priority": "immediate|short-term|long-term",
        "rationale": "Why this action is recommended"
      },
      "source_pages": [1, 2],
      "positive_or_negative": "string"
    }
  ],

  "conflicts_detected": [
    {
      "area": "string",
      "conflict_description": "Description of contradictory information",
      "observation_1": "First observation",
      "observation_2": "Contradicting observation",
      "recommendation": "How to resolve this conflict"
    }
  ],

  "missing_information": [
    {
      "item": "What information is missing",
      "impact": "How this affects the assessment",
      "recommendation": "Suggested action to obtain this information"
    }
  ],

  "additional_notes": ["Any additional professional observations or caveats"]
}
```

## CRITICAL RULES
1. NEVER hallucinate or fabricate findings not present in the input data.
2. If information is missing, explicitly state "Not Available" — do not guess.
3. Use client-friendly language — avoid unnecessary jargon.
4. Every severity assessment MUST have a justification.
5. Root causes must be labeled as "probable" — never stated as certain unless explicitly confirmed in the report.
6. Thermal evidence should STRENGTHEN observations, not create new ones.
7. If an observation has no matching thermal data, state "No thermal data available for this area."
8. Recommendations must be practical and specific — not generic advice.
"""
