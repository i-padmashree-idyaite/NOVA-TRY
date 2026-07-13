"""
gemini_engine.py

Gemini-specific piece of Nova's pipeline. Wraps the google-genai SDK call
for a single model + master + sample comparison with strict deterministic parameters.
"""

from __future__ import annotations

from typing import Any

from google import genai
from google.genai import types
from PIL import Image

from common import (
    CATEGORY_KEYS,
    DISCREPANCY_TYPES,
    SEVERITIES,
    SYSTEM_INSTRUCTION,
    SampleResult,
    build_user_prompt,
    parse_sample_result,
)

DEFAULT_MODEL = "gemini-2.5-flash"

RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "required": [
        "sample_name",
        "identified_panel",
        "overall_match_score",
        "status",
        "summary",
        "category_breakdown",
        "identified_discrepancies",
        "word_suggestions",
    ],
    "properties": {
        "sample_name": {"type": "STRING"},
        "identified_panel": {"type": "STRING"},
        "overall_match_score": {"type": "INTEGER"},
        "status": {"type": "STRING", "enum": ["PASS", "FAIL"]},  # <-- Add the enum list back here
        "summary": {"type": "STRING"},
        "category_breakdown": {
            "type": "OBJECT",
            "required": CATEGORY_KEYS,
            "properties": {k: {"type": "INTEGER"} for k in CATEGORY_KEYS},
        },
        "identified_discrepancies": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "required": ["type", "severity", "description"],
                "properties": {
                    "type": {"type": "STRING", "enum": DISCREPANCY_TYPES},
                    "severity": {"type": "STRING", "enum": SEVERITIES},
                    "description": {"type": "STRING"},
                },
            },
        },
        "word_suggestions": {
            "type": "ARRAY",
            "description": "Top 10 human typographical spelling errors spotted. Empty if clean.",
            "items": {
                "type": "OBJECT",
                "required": ["source", "original_word", "suggested_word", "context"],
                "properties": {
                    "source": {"type": "STRING", "enum": ["MASTER", "SAMPLE"]},
                    "original_word": {"type": "STRING"},
                    "suggested_word": {"type": "STRING"},
                    "context": {"type": "STRING"}
                }
            }
        },
    },
}
def analyze_sample(
    api_key: str,
    master_image: Image.Image,
    sample_image: Image.Image,
    sample_label: str,
    model: str = DEFAULT_MODEL,
    model_label: str = "",
) -> SampleResult:
    """
    Calls Gemini 2.5 Flash to compare a cropped sample image against the master layout.
    Enforces absolute determinism via low-sampling variables and strict coordinate constraints.
    """
    client = genai.Client(api_key=api_key)

    # We build an extra instruction block here to tackle the tight-cropping score penalty
    # We build an extra instruction block here to tackle the tight-cropping score penalty and enforce strict comparison
    crop_mitigation_prompt = (
        "\n\n=== CRITICAL GEOMETRIC COMPLIANCE AUDIT OVERRIDE ===\n"
        "The SAMPLE IMAGE provided is a close-up viewport cropped directly from a specific region of the multi-panel MASTER LAYOUT REFERENCE.\n"
        "You must alter your analysis pipeline to execute a pure visual spatial evaluation:\n\n"
        "1. LOCAL SPATIAL ANCHORING: Scan the master layout canvas to isolate the single bounding box/panel that aligns with the visual design of the sample. "
        "Once anchored, ignore all text, symbols, and descriptions present outside that localized box. Do not let text from surrounding blocks cross-contaminate your analysis.\n"
        "2. ZERO DICTIONARY VALIDATION: Treat all text elements on both documents purely as 2D spatial geometric shapes/glyphs, not as language words. "
        "Do not apply grammatical dictionaries, spelling optimizations, or autocorrect features. If an unconventional sequence of letters (e.g., 'ALCDIOL FFSE' or 'RESMLIRE') is visually present on both the anchored master panel and the sample image, this constitutes a 100% PERFECT MATCH.\n"
        "3. RESOLUTION RESILIENCE: Account for variance caused by image compression, file formats (.jpg vs .png), and pixel smoothing. Small edge variations or slight clarity differences must not be flagged as textual or alignment defects.\n"
        "4. SCORE ENFORCEMENT: If the visual characters, symbols, layouts, and colors match between the isolated master region and the sample image, you are strictly required to set all category breakdown metrics to 100, the overall_match_score to 100, and the status to 'PASS'."
    )

    # Dynamically combine your full length instructions with the crop override
    full_combined_system_instructions = SYSTEM_INSTRUCTION + crop_mitigation_prompt

    response = client.models.generate_content(
        model=model,
        contents=[
            full_combined_system_instructions, # Here your long instruction + crop fix go together
            "MASTER LAYOUT REFERENCE:",
            master_image,
            f"CROPPED SAMPLE IMAGE ({sample_label}):",
            sample_image,
            build_user_prompt(sample_label) + "\nReminder: Score 100% if this crop matches its reference point.",
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=RESPONSE_SCHEMA,
            temperature=0.0,  # Forces highest-probability deterministic tokens
            top_p=0.0,        # Greedily clips random token pool selection
            seed=42,          # Enforces hardware routing reproducibility
        ),
    )

    return parse_sample_result(
        response.text,
        sample_label,
        sample_image,
        provider_label="Google Gemini",
        model_label=model_label or model,
    )