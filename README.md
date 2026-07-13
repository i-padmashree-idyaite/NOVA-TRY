# Nova • Artwork Compliance Platform

AI-powered packaging similarity and quality-control app. Nova compares a
single master packaging layout (all 6 panels laid flat) against up to 6
individual sample images (one panel each), auditing text, fonts, colour,
graphics, barcodes, and braille, and produces a structured compliance
report.

Nova supports multiple AI providers/models via a sidebar dropdown, so you
can compare how different models score the same images:
- **Google Gemini** (2.5 Flash, 2.0 Flash, 2.5 Pro)
- **OpenRouter** — free open-weight vision models (Qwen2.5-VL, Llama 3.2
  Vision, Mistral Small 3.1, Gemma 3)

## File tree

```
nova/
├── app.py                # Streamlit UI: uploads, model selector, results display
├── providers.py           # Registry of providers/models + dispatch to the right engine
├── common.py              # Shared prompt, schema vocab, dataclasses, JSON parsing
├── gemini_engine.py        # Gemini-specific API call (google-genai SDK)
├── openrouter_engine.py     # OpenRouter-specific API call (OpenAI-compatible SDK)
├── requirements.txt          # Python dependencies
├── .env.example                # Template for your API key(s)
├── .gitignore
├── .vscode/settings.json
├── data/
│   ├── master/                  # keep your master layout image(s) here
│   └── samples/                  # keep your sample panel images here
└── README.md                       # This file
```

`app.py` handles presentation only. `providers.py` is the single place
that knows which providers/models exist and which key each needs.
`common.py` holds everything that should stay identical no matter which
model runs it — the audit prompt, category/severity vocabulary, result
dataclasses, and JSON parsing — so every model is graded on the same
rubric and adding a new provider later is just "one new engine file,
one new registry entry."

## Prerequisites

- Python 3.10+
- At least one of:
  - A Google AI Studio API key — https://aistudio.google.com/app/apikey
  - An OpenRouter API key (free, no credit card) — https://openrouter.ai/keys

You don't need both — Nova only asks for the key of whichever provider
you've selected in the sidebar.

## Setup

1. **Unzip / place the files** in a folder, e.g. `nova/`.

2. **Create a virtual environment** (recommended):
   ```bash
   python3 -m venv venv
   source venv/bin/activate      # on Windows: venv\Scripts\activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Provide your API key(s)** — pick whichever you prefer:
   - **In-app input (easiest):** just run the app and paste your key into
     the sidebar field — no file editing needed. It works immediately for
     that session.
   - **Environment variable:**
     ```bash
     export GOOGLE_API_KEY="your_key_here"        # macOS/Linux
     set GOOGLE_API_KEY=your_key_here              # Windows cmd
     $env:GOOGLE_API_KEY = "your_key_here"          # Windows PowerShell
     ```
     Same pattern for `OPENROUTER_API_KEY` if you're trying OpenRouter models.
   - **.env file:** copy `.env.example` to `.env` and fill in the key(s)
     you need. Note plain Streamlit doesn't auto-load `.env` — either
     export the values into your shell first, or install `python-dotenv`
     and add two lines to the top of `app.py` if you want this automatic.

## Run it

```bash
streamlit run app.py
```

This opens the app at `http://localhost:8501`.

## Using the app

1. **Pick a provider and model** in the sidebar (Gemini or OpenRouter),
   and enter that provider's API key.
2. **Upload the master layout** — one image containing all 6 panels of the
   approved packaging artwork.
3. **Upload sample images** — up to 6 individual photos/renders, each
   representing a single panel.
4. Click **Run Compliance Check**. Nova sends the master + each sample to
   the selected model, one pair at a time, asking it to:
   - identify which panel the sample corresponds to,
   - isolate its comparison to that section of the master,
   - score 6 categories (text, font family, font colour, images/icons,
     barcode, braille),
   - log specific discrepancies with type and severity.
5. Review the **Overall Compliance Score** at the top, then scroll through
   each sample's card — each one now shows which provider/model produced
   it, so you can switch models, re-run, and compare results side by side.

## Comparing models

To compare two models on the same images: run once with Gemini selected,
screenshot or note the scores, switch the sidebar dropdown to an
OpenRouter model, re-run, and compare. Results aren't currently saved
across runs (each run replaces `st.session_state.results`) — if you want
to keep multiple runs visible at once for a side-by-side report, that's a
straightforward addition (see "Extending Nova" below).

## Notes on cost, rate limits & free-tier caveats

- **Gemini**: each sample triggers one API call with two images plus the
  audit prompt. Flash models' free tier is generous (roughly 1,500
  requests/day); Gemini 2.5 Pro's free tier is much smaller (~50/day).
  Check current limits at https://ai.google.dev/gemini-api/docs/rate-limits.
- **OpenRouter free models**: rate limits are tighter (roughly 20
  requests/minute, 200/day) and the *free model lineup itself changes
  over time* — a model can lose free status with no warning. If a model
  in the dropdown starts failing, check
  https://openrouter.ai/models?q=free and update the model list in
  `providers.py`.
- Free/open models are also less likely to follow the JSON schema
  perfectly than Gemini (which enforces it natively). `common.py`'s
  `parse_sample_result()` is deliberately lenient — it fills in safe
  defaults for missing fields — but you may see more parsing edge cases
  on OpenRouter models than on Gemini.

## Extending Nova

- **Add another provider:** write a new `xyz_engine.py` with an
  `analyze_sample(api_key, master_image, sample_image, sample_label,
  model, model_label)` function that returns a `common.SampleResult`
  (reuse `common.parse_sample_result` for JSON parsing), then add one
  entry to `PROVIDERS` in `providers.py`.
- **Panel cropping:** currently the app shows the full master image
  labeled with the identified panel name (the model isolates its
  *analysis* to that section, but the UI shows the whole master for
  context). If you want an actual visual crop, ask the model for
  bounding-box coordinates of the identified panel and crop the master
  image with Pillow before display.
- **Batch export:** add a "Download Report" button that serializes
  `st.session_state.results` to PDF or Excel for sharing with vendors.
- **Side-by-side model comparison:** store results keyed by
  `(provider_id, model_id)` in session state instead of overwriting on
  each run, and render multiple result sets side by side.
- **History:** persist past runs to a database if you need an audit trail
  across multiple compliance checks over time.
