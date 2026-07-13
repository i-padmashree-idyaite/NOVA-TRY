"""
providers.py

Updated source of truth including Local Ollama integration and Gemini 2.5 Flash-Lite.
"""

from __future__ import annotations

from PIL import Image

import gemini_engine
from common import SampleResult

PROVIDERS = {

    "gemini": {
        "label": "Google Gemini",
        "key_env": "GOOGLE_API_KEY",
        "key_label": "Google API Key",
        "key_help": "Get one at https://aistudio.google.com/app/apikey",
        "models": [
            ("gemini-2.5-flash", "Gemini 2.5 Flash (recommended)"),
            ("gemini-2.5-flash-lite", "Gemini 2.5 Flash-Lite (Budget Alternative)"),
            ("gemini-2.0-flash", "Gemini 2.0 Flash"),
            ("gemini-2.5-pro", "Gemini 2.5 Pro (free tier: 50 requests/day)"),
        ],
    },
}


def analyze_sample(
    provider_id: str,
    model_id: str,
    model_label: str,
    api_key: str,
    master_image: Image.Image,
    sample_image: Image.Image,
    sample_label: str,
) -> SampleResult:
    """Routes a single sample analysis to the correct provider engine."""
    if provider_id == "gemini":
        return gemini_engine.analyze_sample(
            api_key, master_image, sample_image, sample_label, model=model_id, model_label=model_label
        )

    raise ValueError(f"Unknown provider: {provider_id}")