"""
common.py

Provider-agnostic pieces shared by every AI engine (gemini_engine.py,
openrouter_engine.py, and any future provider): the audit prompt, the
category/severity vocabularies, the result dataclasses, image prep, and
lenient JSON parsing. Keeping this here means adding a new provider is
just "write one function that returns a SampleResult" — no duplicated
prompt or schema logic.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from PIL import Image

CATEGORY_KEYS = [
    "text_content",
    "font_family",
    "font_colour",
    "images",
    "barcode",
    "braille",
]

CATEGORY_LABELS = {
    "text_content": "Text Content",
    "font_family": "Font Family",
    "font_colour": "Font Colour",
    "images": "Images / Icons",
    "barcode": "Barcode",
    "braille": "Braille",
}

DISCREPANCY_TYPES = [
    "Missing Content",
    "Graphical Alignment",
    "Text Alignment",
    "Graphical Element",
    "Text Content",
]

SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]


# --------------------------------------------------------------------------
# Image helpers
# --------------------------------------------------------------------------
def to_rgb(image: Image.Image) -> Image.Image:
    """
    Safely convert any uploaded image to RGB for the API.

    Image.convert("RGB") on an image with an alpha channel discards
    transparency without compositing, which can turn transparent regions
    black. Packaging artwork frequently has transparent-background PNGs
    (die-lines, logos, exported panels), so we flatten onto a white canvas
    first to avoid corrupting those pixels before sending to any model.
    """
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


# --------------------------------------------------------------------------
# Data model used inside the app (decoupled from any single provider's
# response format so swapping providers never touches the UI code)
# --------------------------------------------------------------------------
@dataclass
class Discrepancy:
    type: str
    severity: str
    description: str

@dataclass
class WordSuggestion:
    source: str          # "MASTER" or "SAMPLE"
    original_word: str
    suggested_word: str
    context: str

@dataclass
class SampleResult:
    sample_name: str
    identified_panel: str
    overall_match_score: int
    status: str
    summary: str
    category_breakdown: dict[str, int]
    identified_discrepancies: list[Discrepancy] = field(default_factory=list)
    word_suggestions: list[WordSuggestion] = field(default_factory=list)  # Wired field
    sample_image: Any = None  # PIL.Image, attached after analysis for display
    error: str | None = None  # populated if this sample failed to analyze
    provider_label: str = ""  # e.g. "Google Gemini"
    model_label: str = ""  # e.g. "Gemini 2.5 Flash"

# --------------------------------------------------------------------------
# The audit prompt — identical instructions regardless of which model
# executes them, so every provider is graded on the same rubric.
# --------------------------------------------------------------------------
SYSTEM_INSTRUCTION = """\
You are Nova, an expert AI packaging and artwork compliance auditor. You \
perform forensic-level visual and textual quality control comparisons \
between an approved master packaging artwork and individual sample images.

CRITICAL DIRECTIVE: The MASTER LAYOUT is your absolute, unchangeable source of truth and reference. \
Do not perform any real-world dictionary validations, spellchecking, or grammatical corrections. \
Even if the text, logos, colors, or fonts inside the MASTER LAYOUT contain errors, typos, misspellings, \
or unconventional designs, they are considered 100% CORRECT for this audit. Your sole task is to flag \
visual or textual deviations *between* the sample and the master section.

Only report discrepancies that are clearly visible in the provided master and \
sample images. Do not invent missing graphics, objects, or brand artwork that \
are not actually shown in the images.

You will be given two images:
1. The MASTER LAYOUT — a single flattened image containing all six \
   sides/panels of a box (e.g. front, back, top, bottom, left side, right \
   side) laid out together. This is typically a design proof sheet, and \
   MAY include small reference headers/captions printed above or beside \
   each panel (e.g. "FRONT", "BACK", "TOP", "LEFT SIDE") purely to label \
   which section is which. These reference headers are proof-sheet \
   annotations, NOT part of the actual printed packaging artwork — ignore \
   them entirely when auditing content, and never flag a sample for \
   "missing" that header text, since real physical packaging never has it.
2. A SAMPLE IMAGE — a photo or render of a single physical panel that \
   should correspond to exactly one section of the master layout.

Follow this exact workflow:

STEP 1 — TARGET IDENTIFICATION
Study the sample image and determine which single panel/section of the \
master layout it corresponds to. If the master has a visible reference \
header/caption for that section (e.g. "FRONT", "TOP", "LEFT SIDE"), reuse \
that exact label as `identified_panel`. If no such header exists, infer \
and name the panel using standard packaging terminology (e.g. "Front \
Panel", "Top Flap", "Left Side Panel") based on its content and position.

STEP 2 — TARGETED COMPARISON
Mentally isolate and crop your analysis of the master layout to ONLY the \
actual printed design of that identified section — excluding its proof-sheet \
reference header if one exists. Do not penalize the sample for lacking \
content that belongs to other panels of the master — that is expected, \
since a sample is a single panel, not the whole layout. Only flag \
"Missing Content" if content that SHOULD be present on this specific \
identified panel is missing.

STEP 3 — MULTI-CATEGORY AUDIT
Rigorously compare the sample against the isolated master section across \
exactly six categories, scoring each from 0-100 based strictly on visual identity:
- text_content: Compare characters one-by-one. If the master says "ALCDIOL FFSE" \
  and the sample says "ALCDIOL FFSE", score it 100%. Only log a discrepancy if \
  characters are dropped, added, or changed relative to the master string (e.g., "ALCDIOL FFS"). \
  Never recommend real-world spellings or correct a word that matches the master.
- font_family: Check that the typeface style, weight, boldness, and letterforms \
  exactly match the master's text appearance. Flag any font substitution or weight drift.
- font_colour: Check exact color, shade, hue, and brightness of all text against the \
  master's text. Flag any visible hex or shade variation.
- images: Check the exact graphic shape, scale, rotation, color, and position of every \
  icon, logo, illustration, QR code, and graphic element. Flag if any image element is missing, \
  distorted, or recolored compared to the master.
- barcode: Check presence, layout lines, and structural clarity of any barcode or QR code. \
  Flag if missing, altered, or visibly degraded from the master reference.
- braille: Check presence, pattern, and exact placement of any braille dots. Flag if missing \
  or shifted relative to its master positioning.

If a given category has no applicable content on this panel (e.g. no \
barcode ever appears on this panel in the master), score it 100 and do \
not fabricate a discrepancy for it.

STEP 4 — DISCREPANCY LOGGING
For every deviation found, log a discrepancy with:
- type: one of "Missing Content", "Graphical Alignment", "Text Alignment", \
  "Graphical Element", "Text Content"
- severity: "CRITICAL" (safety/legal/brand-critical text or missing \
  mandatory element), "HIGH" (clearly visible content error), "MEDIUM" \
  (noticeable but non-critical graphical/text deviation), or "LOW" (subtle, \
  minor misalignment)
- description: A precise literal description of the mismatch. Always quote both. \
  Format: 'Sample [element/text] does not match Master [element/text].' Do not provide real-world corrections.

Be exacting. Do not soften findings, do not invent discrepancies that \
aren't visually supported, and do not skip subtle ones — a real quality \
inspector would catch small misalignments and single-character typos.

STEP 5 — SCORE AGGREGATION
`overall_match_score` should reflect the weighted severity of all findings \
(a single CRITICAL finding should pull the score down sharply, e.g. below \
70; LOW findings should have a small effect). `status` is "FAIL" if \
overall_match_score is below 85 OR if there is any CRITICAL or HIGH \
discrepancy; otherwise "PASS".

STEP 6 — SECONDARY WORD SUGGESTIONS LAYER
Perform a dictionary spellcheck on all readable text on both the MASTER LAYOUT and the SAMPLE IMAGE. \
If you spot clear spelling typos or mistakes, list them in the 'word_suggestions' array (max 10 entries total per run). \
For each typo item, set 'source' to either 'MASTER' or 'SAMPLE', provide the 'original_word', the 'suggested_word', and an ultra-short 'context' (maximum 3 to 5 words, e.g., "Ingredients list" or "Side panel warning"). Do NOT write full sentences for context. \
CRITICAL: Do NOT flag deliberate brand product names, active chemical ingredient nomenclature strings, technical batch codes, or legal serial configurations as typos. Only flag obvious dictionary errors. This check must NOT modify or penalize the alignment scores calculated in Step 3 or Step 5.

Respond ONLY with JSON matching the required schema below. Do not include \
markdown code fences, commentary, or any text outside the JSON object.
"""

# Textual schema block appended for providers that don't support a strict
# response_schema constraint (i.e. everything except Gemini). Kept in sync
# with the category/discrepancy vocabularies above instead of hand-typed,
# so the two never drift apart.
JSON_SCHEMA_TEXT = f"""\
Required JSON schema:
{{
  "sample_name": string,
  "identified_panel": string,
  "overall_match_score": integer (0-100),
  "status": "PASS" or "FAIL",
  "summary": string,
  "category_breakdown": {{
    {", ".join(f'"{k}": integer (0-100)' for k in CATEGORY_KEYS)}
  }},
  "identified_discrepancies": [
    {{
      "type": one of {DISCREPANCY_TYPES},
      "severity": one of {SEVERITIES},
      "description": string
    }}
  ],
  "word_suggestions": [
    {{
      "source": "MASTER" or "SAMPLE",
      "original_word": string,
      "suggested_word": string,
      "context": string
    }}
  ]
}}
"""


def build_user_prompt(sample_label: str) -> str:
    return (
        f"MASTER LAYOUT is the first image. SAMPLE IMAGE ({sample_label}) is "
        f"the second image. Perform the full audit workflow now for this "
        f"sample and set sample_name to \"{sample_label}\"."
    )


def strip_json_fences(text: str) -> str:
    """Defensively strip ```json ... ``` fences some models add despite instructions."""
    text = text.strip()
    match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
    return match.group(1) if match else text


def parse_sample_result(
    raw_text: str,
    sample_label: str,
    sample_image: Image.Image,
    provider_label: str,
    model_label: str,
) -> SampleResult:
    """
    Shared, lenient JSON parsing used by every provider engine. Missing
    fields fall back to safe defaults rather than raising, since free/open
    models are more likely to omit a field than Gemini's schema-constrained
    output is.
    """
    if not raw_text or not raw_text.strip():
        raise ValueError("Empty response from model.")

    data = json.loads(strip_json_fences(raw_text))

    discrepancies = [
        Discrepancy(
            type=d.get("type", "Text Content"),
            severity=d.get("severity", "LOW"),
            description=d.get("description", ""),
        )
        for d in data.get("identified_discrepancies", []) or []
    ]

    category_breakdown = {
        k: int(data.get("category_breakdown", {}).get(k, 0) or 0) for k in CATEGORY_KEYS
    }

    raw_sug = data.get("word_suggestions", [])
    if not isinstance(raw_sug, list):
        raw_sug = []

    word_suggestions = []
    for w in raw_sug:
        if isinstance(w, dict):
            word_suggestions.append(
                WordSuggestion(
                    source=str(w.get("source", "SAMPLE")),
                    original_word=str(w.get("original_word", "")),
                    suggested_word=str(w.get("suggested_word", "")),
                    context=str(w.get("context", ""))
                )
            )
    word_suggestions = word_suggestions[:10]

    return SampleResult(
        sample_name=data.get("sample_name", sample_label),
        identified_panel=data.get("identified_panel", "Unknown"),
        overall_match_score=int(data.get("overall_match_score", 0) or 0),
        status=data.get("status", "FAIL"),
        summary=data.get("summary", ""),
        category_breakdown=category_breakdown,
        identified_discrepancies=discrepancies,
        word_suggestions=word_suggestions,
        sample_image=sample_image,
        provider_label=provider_label,
        model_label=model_label,
    )
