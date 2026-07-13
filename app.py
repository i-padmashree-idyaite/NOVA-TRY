"""
Nova • Artwork Compliance Platform

An AI-powered packaging similarity and quality-control app. Compares a
single master packaging layout (all 6 panels laid flat) against up to
6 individual sample images (one panel each) using a selectable vision
model (Gemini or OpenRouter's free open-weight models), and renders a
structured compliance report.

Run with:  streamlit run app.py
"""

from __future__ import annotations

import os
import time
import streamlit as st
from PIL import Image

import providers
from common import CATEGORY_KEYS, CATEGORY_LABELS, SampleResult, to_rgb


MAX_SAMPLES = 6

SEVERITY_COLORS = {
    "CRITICAL": "#dc2626",  # red
    "HIGH": "#ea580c",      # orange
    "MEDIUM": "#ca8a04",    # yellow/amber
    "LOW": "#2563eb",       # blue
}

SEVERITY_ICONS = {
    "CRITICAL": "🛑",
    "HIGH": "⚠️",
    "MEDIUM": "🔶",
    "LOW": "ℹ️",
}


# --------------------------------------------------------------------------
# Page config & light custom styling
# --------------------------------------------------------------------------
st.set_page_config(
    page_title="Nova • Artwork Compliance Platform",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .nova-badge {
        display: inline-block;
        padding: 3px 12px;
        border-radius: 999px;
        font-weight: 700;
        font-size: 0.8rem;
        letter-spacing: 0.03em;
    }
    .nova-badge-pass { background: #dcfce7; color: #15803d; }
    .nova-badge-fail { background: #fee2e2; color: #b91c1c; }

    .nova-severity {
        display: inline-block;
        padding: 1px 10px;
        border-radius: 999px;
        font-weight: 700;
        font-size: 0.72rem;
        letter-spacing: 0.03em;
        margin-left: 8px;
        color: white;
    }

    .nova-discrepancy {
        border-left: 4px solid #94a3b8;
        background: rgba(148, 163, 184, 0.08);
        border-radius: 6px;
        padding: 10px 14px;
        margin-bottom: 10px;
    }

    .nova-score {
        font-size: 2.4rem;
        font-weight: 800;
        line-height: 1;
    }

    .nova-summary {
        color: #64748b;
        font-size: 0.92rem;
    }
    .nova-suggestion-card {
        border-left: 4px solid #0284c7;
        background: rgba(2, 132, 199, 0.04);
        border-radius: 6px;
        padding: 10px 14px;
        margin-bottom: 10px;
    }
    .nova-source-badge {
        display: inline-block;
        padding: 1px 8px;
        border-radius: 4px;
        font-weight: 700;
        font-size: 0.68rem;
        color: white;
        text-transform: uppercase;
        margin-bottom: 6px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# --------------------------------------------------------------------------
# Session state init
# --------------------------------------------------------------------------
if "results" not in st.session_state:
    st.session_state.results: list[SampleResult] = []
if "master_bytes" not in st.session_state:
    st.session_state.master_bytes = None


# --------------------------------------------------------------------------
# Sidebar / control panel (Clean Global Configuration Override)
# --------------------------------------------------------------------------
ST_PROVIDERS = {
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

with st.sidebar:
    st.title("📦 Nova")
    st.caption("Artwork Compliance Platform")
    st.divider()

    st.subheader("AI Model")
    
    # 1. Select the Provider
    provider_ids = list(ST_PROVIDERS.keys())
    provider_labels = [ST_PROVIDERS[p]["label"] for p in provider_ids]
    selected_provider_label = st.selectbox("Provider", provider_labels, key="provider_select_final")
    provider_id = provider_ids[provider_labels.index(selected_provider_label)]
    
    # Target our local override dictionary instead of the providers module
    provider_config = ST_PROVIDERS[provider_id]

    # 2. Select the Model using the updated configuration list
    model_options = provider_config["models"]
    model_labels = [m[1] for m in model_options]
    selected_model_label = st.selectbox(
        "Model", model_labels, key=f"model_select_final_{provider_id}"
    )
    model_id = model_options[model_labels.index(selected_model_label)][0]

    # 3. Handle API keys
    key_env = provider_config["key_env"]
    env_key = os.environ.get(key_env, "")
    if env_key:
        api_key = env_key
        st.success(f"{provider_config['key_label']} loaded from environment.")
    else:
        state_key = f"api_key_{provider_id}"
        api_key = st.text_input(
            provider_config["key_label"],
            type="password",
            value=st.session_state.get(state_key, ""),
            help=provider_config["key_help"],
            placeholder="sk-or-..." if provider_id == "openrouter" else "AIza...",
            key=f"key_input_final_{provider_id}",
        )
        st.session_state[state_key] = api_key
        if not api_key:
            st.info(f"Enter your {provider_config['key_label']} to run compliance checks.")

    st.divider()
    st.caption(
        "Nova compares a master packaging layout against individual sample "
        "panels, auditing text, fonts, colour, graphics, barcodes, and "
        "braille. Switch providers/models above to compare results."
    )
    if provider_id == "openrouter":
        st.caption(
            "⚠️ OpenRouter's free model lineup changes over time. If a "
            "model errors out, check current free options at "
            "openrouter.ai/models?q=free."
        )


# --------------------------------------------------------------------------
# Header
# --------------------------------------------------------------------------
st.header("📦 Nova • Artwork Compliance Platform")
st.caption(
    "AI-powered packaging similarity & quality control — compare sample "
    "panels against the approved master artwork."
)
st.divider()


# --------------------------------------------------------------------------
# Upload stage
# --------------------------------------------------------------------------
col_master, col_samples = st.columns(2)

with col_master:
    st.subheader("1 · Master Artwork")
    master_file = st.file_uploader(
        "Upload the full master layout (all 6 panels)",
        type=["png", "jpg", "jpeg", "webp"],
        key="master_uploader",
    )
    if master_file:
        st.image(master_file, caption="Master Layout", use_container_width=True)

with col_samples:
    st.subheader("2 · Sample Panels")
    sample_files = st.file_uploader(
        f"Upload up to {MAX_SAMPLES} sample images (one panel each)",
        type=["png", "jpg", "jpeg", "webp"],
        accept_multiple_files=True,
        key="sample_uploader",
    )
    if sample_files and len(sample_files) > MAX_SAMPLES:
        st.warning(
            f"You uploaded {len(sample_files)} samples — only the first "
            f"{MAX_SAMPLES} will be analyzed."
        )
        sample_files = sample_files[:MAX_SAMPLES]
    if sample_files:
        thumb_cols = st.columns(min(len(sample_files), 3))
        for i, sf in enumerate(sample_files):
            with thumb_cols[i % 3]:
                st.image(sf, caption=f"Sample #{i + 1}", use_container_width=True)

st.write("")
run_disabled = not (api_key and master_file and sample_files)
run_clicked = st.button(
    "🔍 Run Compliance Check", type="primary", disabled=run_disabled, use_container_width=True
)
if run_disabled:
    st.caption("Provide an API key, a master image, and at least one sample image to proceed.")


# --------------------------------------------------------------------------
# Analysis run
# --------------------------------------------------------------------------
if run_clicked:
    master_image = to_rgb(Image.open(master_file))
    results: list[SampleResult] = []

    with st.spinner("Nova is inspecting your artwork... this can take a minute."):
        progress = st.progress(0.0, text="Starting analysis...")
        total = len(sample_files)
        for i, sf in enumerate(sample_files):
            label = f"Sample #{i + 1}"
            progress.progress(i / total, text=f"Analyzing {label}...")

            if i > 0:
                time.sleep(12)

            try:
                sample_image = to_rgb(Image.open(sf))
                result = providers.analyze_sample(
                    provider_id, model_id, selected_model_label, api_key,
                    master_image, sample_image, label,
                )
                results.append(result)
            except Exception as e:  # noqa: BLE001 - surface per-sample errors, don't abort batch
                results.append(
                    SampleResult(
                        sample_name=label,
                        identified_panel="—",
                        overall_match_score=0,
                        status="FAIL",
                        summary="Analysis failed for this sample.",
                        category_breakdown={k: 0 for k in CATEGORY_KEYS},
                        identified_discrepancies=[],
                        error=str(e),
                        provider_label=provider_config["label"],
                        model_label=selected_model_label,
                    )
                )
        progress.progress(1.0, text="Done.")

    st.session_state.results = results
    st.session_state.master_bytes = master_file.getvalue()


# --------------------------------------------------------------------------
# Results display
# --------------------------------------------------------------------------
results = st.session_state.results

if results:
    st.divider()
    st.subheader("Results")

    total_scores = [r.overall_match_score for r in results]
    overall_score = round(sum(total_scores) / len(total_scores)) if total_scores else 0
    
    # 4-Metric Breakdown Logic
    uploaded_count = len(results)
    failed_count = sum(1 for r in results if r.error is not None)
    analyzed_successfully_count = uploaded_count - failed_count

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Overall Compliance Score", f"{overall_score}%")
    m2.metric("Samples Uploaded", uploaded_count)
    m3.metric("Samples Analyzed", analyzed_successfully_count)
    m4.metric("Samples Failed", failed_count)
    st.divider()

    for result in results:
        with st.container(border=True):
            if result.error:
                st.error(
                    f"**{result.sample_name}** ({result.model_label}) — "
                    f"analysis failed: {result.error}"
                )
                continue

            header_left, header_right = st.columns([3, 1])
            with header_left:
                st.markdown(f"### {result.sample_name}")
                st.caption(f"Analyzed with: {result.provider_label} — {result.model_label}")
                st.markdown(
                    f"**Identified Panel:** {result.identified_panel}"
                )
                st.markdown(f'<div class="nova-summary">{result.summary}</div>', unsafe_allow_html=True)
            with header_right:
                badge_class = "nova-badge-pass" if result.status == "PASS" else "nova-badge-fail"
                st.markdown(
                    f'<div class="nova-score">{result.overall_match_score}%</div>'
                    f'<div class="nova-badge {badge_class}">{result.status}</div>',
                    unsafe_allow_html=True,
                )

            st.write("")
            img_col1, img_col2 = st.columns(2)
            with img_col1:
                if st.session_state.master_bytes:
                    st.image(
                        st.session_state.master_bytes,
                        caption=f"Master Layout — mapped to: {result.identified_panel}",
                        use_container_width=True,
                    )
            with img_col2:
                if result.sample_image is not None:
                    st.image(
                        result.sample_image,
                        caption=result.sample_name,
                        use_container_width=True,
                    )

            st.write("")
            st.markdown("##### CATEGORY BREAKDOWN")
            cat_col1, cat_col2 = st.columns(2)
            for idx, key in enumerate(CATEGORY_KEYS):
                target_col = cat_col1 if idx % 2 == 0 else cat_col2
                score = result.category_breakdown.get(key, 0)
                with target_col:
                    st.caption(f"{CATEGORY_LABELS[key]} — {score}%")
                    st.progress(min(max(score, 0), 100) / 100)

            st.write("")
            st.markdown("##### IDENTIFIED DISCREPANCIES")
            if not result.identified_discrepancies:
                st.success("No discrepancies identified for this sample. ✅")
            else:
                for d in result.identified_discrepancies:
                    color = SEVERITY_COLORS.get(d.severity, "#64748b")
                    icon = SEVERITY_ICONS.get(d.severity, "•")
                    st.markdown(
                        f"""
                        <div class="nova-discrepancy" style="border-left-color:{color};">
                            {icon} <strong>{d.type}</strong>
                            <span class="nova-severity" style="background:{color};">{d.severity}</span>
                            <div style="margin-top:4px;">{d.description}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

            # --------------------------------------------------------------------------
            # WORD & SPELLING SUGGESTIONS DISPLAY LAYER (COLLAPSIBLE DROPDOWN)
            # --------------------------------------------------------------------------
            st.write("")
            
            if hasattr(result, "word_suggestions") and result.word_suggestions:
                typo_count = len(result.word_suggestions)
                
                with st.expander(f"📝 VIEW WORD & SPELLING SUGGESTIONS ({typo_count} Spotted)", expanded=False):
                    st.write("")
                    for sug in result.word_suggestions:
                        badge_color = "#0284c7" if sug.source == "MASTER" else "#475569"
                        badge_label = "📦 Master Artwork Typo" if sug.source == "MASTER" else "📸 Sample Panel Typo"
                        
                        st.markdown(
                            f"""
                            <div class="nova-suggestion-card">
                                <span class="nova-source-badge" style="background-color:{badge_color};">{badge_label}</span>
                                <div>
                                    ❌ Spelled as: <code style="color:#b91c1c; font-weight:bold;">"{sug.original_word}"</code> 
                                    &nbsp;&nbsp;➔&nbsp;&nbsp; 
                                    ✅ Recommended: <code style="color:#16a34a; font-weight:bold;">"{sug.suggested_word}"</code>
                                </div>
                                <div style="margin-top:4px; font-size:0.85rem; color:#4b5563; font-style:italic;">
                                    <strong>Location context:</strong> {sug.context}
                                </div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
            else:
                with st.expander("📝 VIEW WORD & SPELLING SUGGESTIONS (Clean ✨)", expanded=False):
                    st.info("No typographical spelling errors identified in this run. Clean! ✨")
                    
else:
    st.info("Upload a master layout and sample images above, then run the compliance check.")