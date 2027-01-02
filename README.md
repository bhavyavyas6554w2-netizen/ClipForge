# ClipForge

**Automated YouTube clipping, 9:16 AI auto-editing, multi-platform Shorts/Reels scheduling, and companion studio & operations control center.**

[![Latest Release](https://img.shields.io/github/v/release/bhavyavyas6554w2-netizen/ClipForge?label=Release&color=22C55E)](https://github.com/bhavyavyas6554w2-netizen/ClipForge/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-22C55E.svg)](LICENSE)
[![GitHub Stars](https://img.shields.io/github/stars/bhavyavyas6554w2-netizen/ClipForge?style=social)](https://github.com/bhavyavyas6554w2-netizen/ClipForge/stargazers)
[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/bhavyavyas6554w2-netizen/ClipForge/blob/main/ClipForge_Colab.ipynb)
[![Open In Kaggle](https://kaggle.com/static/images/open-in-kaggle.svg)](https://kaggle.com/kernels/welcome?src=https://github.com/bhavyavyas6554w2-netizen/ClipForge/blob/main/ClipForge_Colab.ipynb)
[![Live Showcase & Web Studio](https://img.shields.io/badge/Live%20Web%20Studio-GitHub%20Pages-0EA5E9?logo=githubpages&logoColor=white)](https://bhavyavyas6554w2-netizen.github.io/ClipForge/)
[![CI](https://github.com/bhavyavyas6554w2-netizen/ClipForge/actions/workflows/ci.yml/badge.svg)](https://github.com/bhavyavyas6554w2-netizen/ClipForge/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![React 19 / Vite](https://img.shields.io/badge/React-19%20%2F%20Vite-61DAFB?logo=react&logoColor=111111)](web/package.json)

### Live Output Preview

https://github.com/user-attachments/assets/d408a225-dc00-4793-a82a-d1eb4d362c76

> [!IMPORTANT]
> **Using this GitHub Template:** Click **"Use this template" → "Create a new repository"** and set visibility to **Private**. Never run live automation workflows, OAuth tokens, browser cookies, or personal channel configurations from a public repository or fork. See [SECURITY.md](SECURITY.md) for secrets hygiene.

---

## ClipForge vs Paid Clipping Tools ($0 vs $29–$99/mo)

| Capability | **ClipForge (`v1.0.0`)** | OpusClip / Eklipse / Vizard |
|---|---|---|
| **Monthly Cost** | **$0 / month** (MIT open source) | $29 – $99 / month |
| **Clip Limits & Watermark** | **Unlimited clips** + custom logo & brand card | Monthly credit limits; paid tiers to customize watermark |
| **Auto-Facecam Framing** | **MediaPipe + OpenCV** auto-crop across **6 layouts** (Round, Square, Top/Bottom, Left/Right) | Fixed or limited auto-reframe templates |
| **Animated Subtitles** | **20 font presets**, **10 text animations**, custom colors, profanity mask/remove filter | Locked presets; restricted custom styling |
| **Multi-Platform Auto-Upload** | **YouTube Shorts + Instagram Reels + Facebook Reels + Custom REST APIs** (`50/50` backlog scheduler) | Extra paid seats/social integrations |
| **Self-Hosted Privacy & AI** | **Runs in your private repo, PC, or Colab** · plug in **any of 10 LLM providers** or offline heuristics | Closed SaaS servers & proprietary lock-in |
| **Web Studio & Ops Center** | **Live 9:16 Studio + Operations Control Center + Analytics** (host free on Cloudflare Pages) | Basic web editor only |

---

## What's Included

ClipForge (`v1.0.0`) ships as three cohesive layers in a single template repository:

### 1. Automated Clipping, Editing & Scheduling Engine (`clipforge/`)
- **Multi-Source Channel Scanner (`clipforge/scanner/youtube_scanner.py`):** Sequentially polls YouTube Atom RSS feeds (`feeds/videos.xml`) and verifies metadata via `yt-dlp` for new uploads and ended livestreams (`was_live`) within the last 24 hours (with English-only & AI-dubbed track filtering), plus Kick, Twitch, and custom `yt-dlp` channel URLs.
- **Resilient Downloader & 1-Hour Chunker (`clipforge/scanner/downloader.py`, `pot_provider.py`, `chunker.py`):** Uses a **cookie-less / PO Token first** strategy (`bgutil-ytdlp-pot-provider` + `yt-dlp-ejs` + `deno`) with a multi-client fallback cascade (`tv_downgraded`, `tv_samsung`, `web_embedded`, `android_vr`, `mweb`, `web_safari`, `web`), optional non-mutating `cookies.txt` fallback on cookie-compatible clients only, H.264/MP4 + English/original audio prioritization, and lossless FFmpeg `-f segment -segment_time 3600` splitting.
- **Hybrid AI Moment Extractor & Deduplicator (`clipforge/scanner/moment_extractor.py`, `clipforge/ai/`, `dedup.py`):** Combines FFmpeg 16 kHz WAV audio extraction, `librosa` RMS + onset-strength energy peaks, `faster-whisper` word-level transcripts, per-video timestamp overlap deduplication (`temp/clip_history.json` + Drive/local stages), and a universal **Multi-Provider LLM** layer (Gemini, OpenAI, Anthropic Claude, NVIDIA NIM, Groq, OpenRouter, DeepSeek, Mistral, xAI, or custom OpenAI-compatible endpoints, with automatic offline heuristic fallback).
- **Cross-Channel Top-6 Selector (`clipforge/scanner/selector.py`):** Ranks raw candidate clips across all monitored channels in `Aclips/` and picks the Top 6 overall each day.
- **9:16 Auto-Editor (`clipforge/editor/`):**
  - **Facecam Auto-Detection (`facecam.py`):** MediaPipe BlazeFace + OpenCV Haar/Sobel edge refinement supporting 6 configurable layouts (`round`, `square`, `top_half`, `bottom_half`, `left_split`, `right_split`) with adjustable radius, size, split ratio, and position (skips facecam if none is detected).
  - **Word-Level Subtitles (`fonts.py`, `subtitles.py`):** `faster-whisper` word timestamps rendered across **20 font presets** (including `Cinzel`), **10 text animations**, core FFmpeg/ASS visual filters (stroke, shadow, glow, box, karaoke highlight, vignette), and an optional overlay filter renderer.
  - **Background Music & Smart Ducking (`music.py`):** 4–6 track YouTube Studio Audio Library pool (`energy_match`, `round_robin`, `random_no_repeat`, or `fixed`) loaded from `assets/music/` or Google Drive `Music/`, supporting **Auto** (`loudnorm` + speech-triggered `sidechaincompress` ducking) and **Manual** (`0%–100%` music / `0%–150%` voice + fade in/out) FFmpeg mixing.
  - **Branding (`branding.py`, `pipeline.py`):** Configurable corner watermark pill with automatic safe placement plus a `9:16` end highlight card, exported to `1080x1920` MP4 with JSON sidecars.
- **Multi-Platform & Custom API Uploaders (`clipforge/uploader/`):** Sequential publishers for **YouTube Shorts** (`google-api-python-client` resumable upload), **Instagram Reels** (Meta Graph API `v21.0`), **Facebook Page Reels** (3-step Graph API `v21.0`), and extensible **Custom Platform REST APIs** (`custom_api.py`), all supporting `--dry-run`.
- **Campaign Mode (`clipforge/campaigns/`):** Discovers and ranks Whop/Vyro clipping campaigns, scores moments against campaign briefs, validates clips via deterministic Policy Judge compliance rules, and tracks manual submissions in `temp/campaign_submissions.json`.
- **5 AM / 7 AM Scheduler & 8 AM Backlog Alerts (`clipforge/scheduler/`):** Runs the `05:00` edit window, publishes at `07:00..07:50` on a **10-minute cadence** with a **6/day cap** tracked in `temp/scheduler_state.json`, enforces a **50/50 split** (`3` fresh clips from `Cclips/` + `3` oldest clips from `Pclips/`), moves excess clips to `Pclips/`, archives published clips to `Uploaded/`, and triggers **8:00 AM Gmail alerts** whenever any clip sits in `Pclips/` for `>= 7` days.

### 2. Companion Studio & Analytics Dashboard (`web/` — `clipforge-studio`)
- **Visual `config.json` Editor:** Interactive React 19 + TypeScript + Tailwind CSS studio with a live **`9:16` Shorts preview canvas** (`ShortsPreviewCanvas.tsx`) simulating all 6 facecam layouts, all 20 fonts, subtitle animations, visual filters, active background music badge, watermark auto-avoidance, Shorts UI safe-zone guides, and end cards.
- **Music, Campaigns & Custom Connectors:** Dedicated **Music** panel (4–6 track pool manager, Auto Ducking vs Manual volume sliders, and in-browser `.mp3`/`.wav` audition), **Campaigns** panel (discovery & submission tracker), and plug-and-play **Custom Platform API** builder.
- **Schema-Validated Import / Export:** Live validation and alias normalization (`web/src/utils/configSchema.ts`) with full parity against `clipforge/config.py`.
- **Multi-Platform Analytics & Insights:** Dedicated views for **Total Rollup**, **YouTube Studio**, **Instagram Insights**, and **Facebook Business Suite**, plus enabled custom platforms powered by `clipforge/analytics/` (`clipforge analytics-sync` and `clipforge analytics-serve`).

### 3. Public Showcase Landing Page (`landing/` — `clipforge-landing`)
- Standalone Vite + React 19 showcase auto-deployed to GitHub Pages via [`.github/workflows/deploy-landing.yml`](.github/workflows/deploy-landing.yml), allowing the public template repo to demonstrate the pipeline, 8-channel mosaic, schedule scrubber, and VPS/Actions deployment guide without exposing private workflows.

---

## Architecture & Daily Pipeline

```text
Google Drive Stage Folders (clipforge/storage/gdrive.py)
 ├── Aclips/            ← Stage 1: Raw extracted best-moment clips + JSON sidecars
 ├── Cclips/            ← Stage 2: Top-K edited 9:16 Shorts/Reels ready to publish
 ├── Pclips/            ← Backlog overflow (>6/day cap, tracked with queued_at timestamp)
 ├── _clipforge_state/  ← Drive-backed state (clip_history, music_history, scheduler_state, ingestion_state)
 ├── Uploaded/          ← Optional archive folder (when storage.delete_after_upload=false)
 └── Music/             ← Optional royalty-free background music (.mp3 / .wav) pool

Zero-Runner-Storage Daily Automation Schedule (configurable in config.json / CLIPFORGE_TIMEZONE)
 ├── 05:00  Stage 1 + Stage 2 Matrix DAG (edit-pipeline.yml)
 │          stage1-ingest:   Frees ~14-18 GB runner SDKs → 1.5h full-video sections (<=720p for >2h / 15 GB)
 │                           → Groq Whisper (or faster-whisper) + keyframe -c copy → 1-by-1 Aclips/ upload & local unlink
 │          stage2-plan:     StorageQuotaGuard (lite_15gb <30 GB vs high_capacity >=30 GB) → Top-K + music pre-assign
 │          stage2-edit:     Parallel matrix workers (2-3 in 15 GB mode, 5-10 in 1 TB mode) → Cclips/ → delete Aclips/
 │          stage2-finalize: Merges worker delta JSONs into _clipforge_state/clip_history.json & music_history.json
 │
 ├── 07:00..07:50  Stage 3 Upload Window (upload-scheduler.yml · 10-min cadence · max 6/day)
 │          07:00  Slot 1 ─┐
 │          07:10  Slot 2  │  50/50 Split: 3 fresh from Cclips/ + 3 oldest from Pclips/
 │          07:20  Slot 3  ├─► Publish sequentially to all configured platforms (prevents duplicate retries)
 │          07:30  Slot 4  │   Permanently delete Cclips/ pair (or move → Uploaded/) while keeping clip_history forever
 │          07:40  Slot 5  │   Move excess Cclips/ beyond daily cap → Pclips/
 │          07:50  Slot 6 ─┘
 │
 └── 08:00  Backlog Aging Check (backlog-alert.yml)
            Inspect Pclips/ → Send Gmail alert if any clip has waited >= 7 days
```

---

## Repository Structure

```text
ClipForge/
├── .github/
│   ├── ISSUE_TEMPLATE/         # Bug report, feature request & security advisory links
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── workflows/
│       ├── ci.yml              # Pytest + web & landing lint/build checks
│       ├── edit-pipeline.yml   # 05:00 daily edit window (GitHub runner or VPS SSH)
│       ├── manual-clip.yml     # On-demand single-video manual clipping workflow
│       ├── upload-scheduler.yml# 07:00–07:50 10-min upload slots (GitHub runner or VPS SSH)
│       ├── backlog-alert.yml   # 08:00 7-day Pclips/ Gmail alert check
│       └── deploy-landing.yml  # Auto-deploy landing/ to GitHub Pages
├── clipforge/
│   ├── analytics/              # YouTube/IG/FB/custom analytics aggregator + local HTTP bridge (:8765)
│   ├── campaigns/              # Whop/Vyro discovery, Policy Judge compliance & submission queue
│   ├── editor/                 # Facecam (MediaPipe/OpenCV), 20 fonts, ASS subtitles, music mixer, branding, 9:16 render
│   ├── scanner/                # Multi-source RSS/yt-dlp scanner, downloader, 1h chunker, moments, dedup, Top-6
│   ├── scheduler/              # 5 AM/7 AM orchestration, 50/50 Pclips split, state & Gmail alerts
│   ├── storage/                # Google Drive v3 client (Aclips/, Cclips/, Pclips/, Uploaded/, Music/)
│   ├── uploader/               # YouTube Shorts, Instagram Reels, Facebook Reels & custom REST uploaders
│   ├── cli.py                  # `clipforge` CLI entrypoint
│   ├── config.py               # Strongly-typed config.json + .env loader
│   └── manual.py               # Single-video manual clipping runner (`manual` subcommand)
├── web/                        # Companion Studio & Analytics Dashboard (`clipforge-studio`)
├── landing/                    # Public Showcase Website (`clipforge-landing`, deployed to Pages)
├── scripts/
│   ├── dry_run_phase2.py       # Offline Phase 2 moment extraction & Top-6 dry run
│   ├── dry_run_phase3.py       # Offline Phase 3 9:16 edit dry run
│   ├── dry_run_phase4.py       # Offline Phase 4 scheduler, 50/50 split & Gmail alert dry run
│   └── vps_runner.sh           # External Linux VPS setup, flock locking & cron/SSH runner
├── tests/                      # Pytest suite (Phases 1–4, analytics & campaigns)
├── config.json                 # Master pipeline, editor, channels & schedule configuration
├── pyproject.toml              # Package metadata & `clipforge` console script definition
├── requirements.txt            # Python dependencies
├── .env.example                # Environment variable template
├── CHANGELOG.md
├── CONTRIBUTING.md
├── LICENSE
└── SECURITY.md
```

---

## Quick Start (3 Ways to Run)

### Path A — Windows 1-Click Installer (`ClipForge-Setup.exe`) & Local PC
1. Download **`ClipForge-Setup.exe`** from [**GitHub Releases**](https://github.com/bhavyavyas6554w2-netizen/ClipForge/releases/latest) — or run `install.bat` (Windows) / `./install.sh` (macOS & Linux) directly from a local clone.
   > *Windows SmartScreen & Integrity Note:* Because this open-source `.exe` is currently unsigned, Windows SmartScreen may show a warning on first launch — verify the installer hash against `SHA256SUMS.txt` from the release assets and click **More info → Run anyway**.
2. The installer creates `.venv`, installs Python & `web/` dependencies, runs **System Doctor** (`clipforge doctor`), and adds **ClipForge Studio** & **Launcher** shortcuts.
3. Launch **`ClipForge.bat --studio`** (or `./start_clipforge.sh --studio`) to open the local Web Studio (`http://127.0.0.1:5173`) + Analytics API bridge (`:8765`). See [docs/LOCAL_SETUP.md](docs/LOCAL_SETUP.md) for full details.

### Path B — Zero-PC Free Cloud (GitHub Actions + Cloudflare Pages Studio)
1. **Create Your Private Repository:** Click **"Use this template" → "Create a new repository"** and set visibility to **Private**.
2. **Add Secrets & Any AI Provider(s):** In **Settings → Secrets and variables → Actions → Secrets**, add your Google Drive / YouTube credentials (`GOOGLE_DRIVE_CREDENTIALS`, `GOOGLE_TOKEN_JSON`) plus **any** cloud AI provider API key(s) (`GEMINI_API_KEY`, `DEEPSEEK_API_KEY`, `NVIDIA_API_KEY`, `GROQ_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`, or `LLM_API_KEY`).
3. **Operate 100% from Cloudflare Pages:** Deploy `web/` on Cloudflare Pages with server-side `CF_GITHUB_TOKEN`, `CF_GITHUB_OWNER`, and `CF_GITHUB_REPO` + free Cloudflare Zero Trust email OTP lock so you can trigger pipelines, edit NY/IST schedules, monitor live runs, and export presets from phone or PC — see [docs/CLOUDFLARE_OPERATIONS.md](docs/CLOUDFLARE_OPERATIONS.md).
4. **Optional `ClipForge Fix` Permissions:** Under **Settings → Actions → General → Workflow permissions**, enable **Read and write permissions** and **Allow GitHub Actions to create and approve pull requests** so `ClipForge Fix` can open PRs/auto-push verified fixes.

### Path C — Free GPU (Google Colab / Kaggle)
- Click [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/bhavyavyas6554w2-netizen/ClipForge/blob/main/ClipForge_Colab.ipynb) or [![Open In Kaggle](https://kaggle.com/static/images/open-in-kaggle.svg)](https://kaggle.com/kernels/welcome?src=https://github.com/bhavyavyas6554w2-netizen/ClipForge/blob/main/ClipForge_Colab.ipynb) to open [`ClipForge_Colab.ipynb`](ClipForge_Colab.ipynb) on a free **Colab T4** or **Kaggle GPU** (`whisper_device="cuda"` / `float16` for both moment extraction and subtitle rendering).
- Works out of the box in both `/content` (Colab) and `/kaggle/working` (Kaggle): pass API keys securely via **Colab Secrets**, **Kaggle Secrets** (`Add-ons → Secrets`), or `getpass`, stream live logs during clipping, and preview or download rendered `9:16` Shorts in minutes.

### Path D — 24/7 Docker & Compose (Ubuntu VPS / Home Server)
- Run ClipForge Web Studio + Local API (`:8765`) and optional 24/7 scheduled clipping/uploading in one stack via [`Dockerfile`](Dockerfile) and [`docker-compose.yml`](docker-compose.yml) (plus optional [`docker-compose.gpu.yml`](docker-compose.gpu.yml) for NVIDIA GPUs). See [docs/VPS_DOCKER_SETUP.md](docs/VPS_DOCKER_SETUP.md) for the 5-minute setup guide.

### Prerequisites (Local & VPS)
- **Python 3.12+**
- **FFmpeg** (`ffmpeg` and `ffprobe` available on `PATH`)
- **Node.js** (`20+` recommended for `yt-dlp` YouTube extraction; `22` used in CI for `web/` and `landing/`)

### 1. Local Python 3.12 Setup

```bash
git clone <your-private-repo-url>
cd ClipForge

python3.12 -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .
```

### 2. Configure `.env`

Copy `.env.example` to `.env` (never commit `.env`, `credentials.json`, `token.json`, `youtube_token.json`, or `cookies.txt`):

```bash
cp .env.example .env
```

| Variable | Default / Example | Purpose |
|---|---|---|
| `YT_COOKIES_FILE` | `cookies.txt` | Optional Netscape-format cookies fallback for `yt-dlp` (cookie-less PO-token clients run first; file is never mutated) |
| `YT_USE_PO_TOKEN` | `true` | Optional env override for `download.use_po_token` (`true` / `false`) |
| `YT_POT_SERVER_URL` | `http://127.0.0.1:4416` | Optional external `bgutil-ytdlp-pot-provider` HTTP server URL override |
| `LLM_PROVIDER` | `auto` | AI provider (`auto`, `gemini`, `openai`, `anthropic`, `nvidia`, `groq`, `openrouter`, `deepseek`, `mistral`, `xai`, `custom`) |
| `AI_PROVIDER_ORDER` / `HEALER_PROVIDER_ORDER` | `auto` / unset | Optional comma-separated failover priority order (e.g., `deepseek,nvidia`, `anthropic,openai`, `openai,gemini`) |
| `LLM_API_KEY` | — | Generic API key override (pair with `LLM_PROVIDER` or `LLM_BASE_URL`) |
| `LLM_MODEL` / `<PROVIDER>_MODEL` | — | Optional model override (e.g., `DEEPSEEK_MODEL`, `NVIDIA_MODEL`, `OPENAI_MODEL`, `ANTHROPIC_MODEL`, `GEMINI_MODEL`) |
| `LLM_BASE_URL` / `<PROVIDER>_BASE_URL` | — | Optional base URL override for `custom` (e.g. Ollama/vLLM) or OpenAI-compatible gateways (`DEEPSEEK_BASE_URL`, `NVIDIA_BASE_URL`, `OPENAI_BASE_URL`) |
| `GEMINI_API_KEY` | — | Google Gemini API key (checked first in `auto` mode; default `gemini-3.8-flash`, auto-fallback on 404) |
| `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `NVIDIA_API_KEY` / `GROQ_API_KEY` / `OPENROUTER_API_KEY` / `DEEPSEEK_API_KEY` / `MISTRAL_API_KEY` / `XAI_API_KEY` | — | Provider-specific API keys (plug in any combination; heuristic fallback used if none are set) |
| `FREELLM_API_KEY` / `FREELLM_BASE_URL` / `FREELLM_MODEL` | — | Local-only legacy FreeLLMAPI aliases (kept strictly local; never wired into GitHub Actions workflows) |
| `GOOGLE_DRIVE_CREDENTIALS_FILE` | `credentials.json` | Google OAuth2 client secrets or Service Account JSON for Google Drive v3 |
| `GOOGLE_TOKEN_FILE` | `token.json` | Cached Google OAuth2 token file for Drive |
| `DRIVE_ACLIPS_FOLDER_ID` | — | Optional pre-created Google Drive `Aclips/` folder ID |
| `DRIVE_CCLIPS_FOLDER_ID` | — | Optional pre-created Google Drive `Cclips/` folder ID |
| `DRIVE_PCLIPS_FOLDER_ID` | — | Optional pre-created Google Drive `Pclips/` folder ID |
| `DRIVE_MUSIC_FOLDER_ID` | — | Optional pre-created Google Drive `Music/` folder ID |
| `DRIVE_STATE_FOLDER_ID` | — | Optional pre-created Google Drive `_clipforge_state/` folder ID |
| `YOUTUBE_CLIENT_SECRETS_FILE` | `credentials.json` | YouTube Data API v3 OAuth2 client secrets JSON (`youtube.upload` scope) |
| `YOUTUBE_TOKEN_FILE` | `token.json` | Cached YouTube Data API v3 OAuth2 token JSON |
| `INSTAGRAM_ACCESS_TOKEN` | — | Meta Graph API access token for Instagram Reels publishing & insights |
| `INSTAGRAM_IG_USER_ID` | — | Instagram Business/Creator Account ID |
| `FACEBOOK_ACCESS_TOKEN` | — | Meta Graph API Page access token for Facebook Reels & insights |
| `FACEBOOK_PAGE_ID` | — | Target Facebook Page ID |
| `PUBLIC_VIDEO_BASE_URL` | — | Optional public HTTPS base URL hosting edited MP4s for Instagram Reels Graph API |
| `CLIPFORGE_TIMEZONE` | `UTC` | IANA timezone for `05:00` edit and `07:00` upload windows (e.g. `America/New_York`) |
| `GMAIL_ALERT_EMAIL` | — | Gmail sender address for 7-day `Pclips/` backlog SMTP alerts |
| `GMAIL_APP_PASSWORD` | — | Gmail App Password for SMTP (`smtp.gmail.com:465`) |
| `GMAIL_ALERT_TO` | — | Recipient address for backlog alerts (defaults to `GMAIL_ALERT_EMAIL` if blank) |
| `CAMPAIGN_DISCOVERY_API_KEY` | — | Optional API key for Whop/Vyro/Apify campaign discovery JSON feeds |

### 2a. Supported AI Providers (`clipforge/ai/` & `config.json` → `"ai"`)

ClipForge's AI layer and `ClipForge Fix` are 100% provider-agnostic. Plug in **any single provider or combination** via GitHub Secrets / `.env` (no vendor is hardcoded; `GEMINI_API_KEY` is completely optional if another key is set). All providers automatically fail over on `401`, `402` (insufficient balance), `404` (unavailable model), `429`, `5xx`, or `45s` timeout, and all keys are redacted from logs:

- **Plug-and-Play Combo Examples (via GitHub Variable `HEALER_PROVIDER_ORDER` or `AI_PROVIDER_ORDER`):**
  - **DeepSeek + NVIDIA NIM:** Set secrets `DEEPSEEK_API_KEY` + `NVIDIA_API_KEY` and variable `HEALER_PROVIDER_ORDER=deepseek,nvidia`
  - **Claude + GPT:** Set secrets `ANTHROPIC_API_KEY` + `OPENAI_API_KEY` and variable `HEALER_PROVIDER_ORDER=anthropic,openai`
  - **Gemini + Groq:** Set secrets `GEMINI_API_KEY` + `GROQ_API_KEY` and variable `HEALER_PROVIDER_ORDER=gemini,groq`
  - **Auto Mode (default):** Leave `HEALER_PROVIDER_ORDER` / `AI_PROVIDER_ORDER` unset or `auto` — ClipForge auto-detects whichever keys exist in Secrets/`.env` and builds a failover chain automatically.

| Provider | Secret Name | Default Model | Notes |
|---|---|---|---|
| `auto` (default) | `LLM_PROVIDER` + `LLM_API_KEY` or any provider key below | Provider default | Auto-detects configured key (`GEMINI_API_KEY` → `OPENAI_API_KEY` → `ANTHROPIC_API_KEY` → `NVIDIA_API_KEY` → `GROQ_API_KEY` → `OPENROUTER_API_KEY` → `DEEPSEEK_API_KEY` → `MISTRAL_API_KEY` → `XAI_API_KEY` → `custom`) |
| `gemini` | `GEMINI_API_KEY` (opt. `GEMINI_MODEL`) | `gemini-3.8-flash` | Official Google Gemini REST API via `x-goog-api-key` |
| `openai` | `OPENAI_API_KEY` (opt. `OPENAI_MODEL`, `OPENAI_BASE_URL`) | `gpt-4o-mini` | Official OpenAI Chat Completions API |
| `anthropic` | `ANTHROPIC_API_KEY` (opt. `ANTHROPIC_MODEL`) | `claude-sonnet-4-20250514` | Official Anthropic Messages API (`x-api-key` + `anthropic-version`) |
| `nvidia` | `NVIDIA_API_KEY` (opt. `NVIDIA_MODEL`, `NVIDIA_BASE_URL`) | `meta/llama-3.3-70b-instruct` | NVIDIA NIM OpenAI-compatible endpoint (`integrate.api.nvidia.com/v1`) |
| `groq` | `GROQ_API_KEY` (opt. `GROQ_MODEL`) | `llama-3.3-70b-versatile` | Fast Groq OpenAI-compatible endpoint (`api.groq.com/openai/v1`) |
| `openrouter` | `OPENROUTER_API_KEY` (opt. `OPENROUTER_MODEL`) | `openai/gpt-4o-mini` | Multi-model router (`openrouter.ai/api/v1`) |
| `deepseek` | `DEEPSEEK_API_KEY` (opt. `DEEPSEEK_MODEL`, `DEEPSEEK_BASE_URL`) | `deepseek-chat` | Official DeepSeek API (`api.deepseek.com/v1`) |
| `mistral` | `MISTRAL_API_KEY` | `mistral-small-latest` | Official Mistral API (`api.mistral.ai/v1`) |
| `xai` | `XAI_API_KEY` | `grok-3-mini` | Official xAI Grok API (`api.x.ai/v1`) |
| `custom` | `LLM_API_KEY` (+ `LLM_BASE_URL`, `LLM_MODEL`) | `gpt-4o-mini` | Any self-hosted vLLM, Ollama, LM Studio, or OpenAI-compatible gateway |

### 2b. YouTube PO-Token Download Pipeline & Optional Cookies

To avoid datacenter IP bot checks (`Sign in to confirm you're not a bot`) and cookie invalidation on GitHub Actions runners, ClipForge runs a **cookie-less / PO-Token first** pipeline configured under `download` in `config.json`:

- **Headless PO Tokens & EJS (`use_po_token: true`, `po_token_mode: "auto"`):** `requirements.txt` installs `yt-dlp[default]`, `deno`, and `bgutil-ytdlp-pot-provider`. At runtime, `clipforge/scanner/pot_provider.py` connects to an external `bgutil` server if running (`po_token_server_url`) or automatically bootstraps and runs a local `bgutil` HTTP/Deno script provider with zero workflow YAML changes.
- **Multi-Client Cascade (`player_clients`):** Cookie-less clients (`tv_downgraded`, `tv_samsung`, `web_embedded`, `android_vr`, `mweb`, `web_safari`, `web`) are attempted first. Only if all cookie-less attempts fail and `cookies_fallback: true` with a non-empty `cookies.txt` does ClipForge fall back to a **temporary, non-mutating copy** of `cookies.txt` across cookie-compatible clients (automatically skipping cookie-incompatible clients like `android_vr`). Missing or expired cookies never crash the run and produce a diagnostic distinguishing bot-checks from expired cookies.
- **Exporting Non-Rotating Optional Cookies (if ever needed for age-restricted videos):**
  1. Open a fresh **Incognito / Private** browser window and sign in to your YouTube account.
  2. In that **same single tab**, navigate directly to `https://www.youtube.com/robots.txt`.
  3. Export cookies in Netscape format (e.g., via *Get cookies.txt LOCALLY*) to `cookies.txt` (or paste into the `YT_COOKIES_TXT` GitHub Secret).
  4. **Immediately close the Incognito window** without opening other YouTube tabs so YouTube does not rotate and invalidate the exported session cookies.

### 3. CLI Reference (`clipforge`)

Installing editable mode (`pip install -e .`) registers the `clipforge` entrypoint (equivalent to `python -m clipforge.cli`):

```bash
# Phase 1 — Scan channels, download VODs, and split >1h videos into chunks
clipforge scan
clipforge scan --channel IShowSpeed --hours 24 --json
clipforge ingest
clipforge download "https://www.youtube.com/watch?v=VIDEO_ID"
clipforge chunk temp/downloads/sample.mp4 --chunk-seconds 3600

# Phase 2 — Initialize Drive folders, extract best moments, and select Top-6
clipforge drive-init
clipforge drive-list --folder Aclips
clipforge extract-moments temp/chunks/chunk_000.mp4 --upload-drive
clipforge select-top --source drive --tag-drive --manifest temp/top6.json

# Phase 3 — Auto-edit into 9:16 vertical MP4 (facecam + ASS subtitles + music + branding)
clipforge edit-clip temp/aclips/clip_01.mp4 --upload-drive
clipforge edit-clip temp/aclips/clip_01.mp4 --layout top_half --font "Cinzel" --animation karaoke_color_fill
clipforge edit-clip temp/aclips/clip_01.mp4 --music-mode auto_pool --music-volume-mode auto
clipforge edit-clip temp/aclips/clip_01.mp4 --music-mode fixed --music-volume-mode manual --music-volume 0.18

# Phase 4 — Upload, preview/run daily schedule, and check 7-day Pclips/ backlog
clipforge run-edit-window --dry-run
clipforge upload-clip temp/cclips/clip_01_edited.mp4 --dry-run
clipforge schedule-plan --source drive
clipforge schedule-slot --source drive --dry-run
clipforge schedule-day --source drive --dry-run
clipforge check-backlog --source drive --dry-run

# Phase 6 — Export cross-platform analytics snapshot or start the local Studio API bridge
clipforge analytics-sync --range 28d --output temp/analytics.json --dry-run
clipforge analytics-serve --host 127.0.0.1 --port 8765

# Campaign Mode — Discover Whop/Vyro opportunities and manage manual submission queue
clipforge campaigns-discover --dry-run --json
clipforge campaign-submissions --json

# Manual Single-Video Mode — Clip & edit a single URL (no channels, schedule, or music)
python -m clipforge manual --url "https://www.youtube.com/watch?v=VIDEO_ID" --max-clips 3 --min-duration 25 --max-duration 60 --no-music
```

### 3a. Manual Single-Video Mode (Cloudflare Studio UI & CLI)

Use the **`Manual`** tab in the Companion Studio (`Studio | Manual | Analytics`) to clip any single YouTube or `yt-dlp`-supported video link without configuring channels, schedules, or background music:

1. **Paste a Video Link & Style:** Enter any `http://` or `https://` video URL (YouTube links automatically preview their thumbnail), choose **Max Clips** and **Min/Max Duration**, and customize **Subtitles**, **Facecam / Layout**, and **Branding / Watermark** against the live draggable `9:16` preview.
2. **Option A — 1-Click Cloud Run from Cloudflare Pages (GitHub Actions):**
   - Click **Connect GitHub** inside the `Manual` tab and enter your private repository (`owner/repo`), branch (`main`), and a **Fine-Grained Personal Access Token (PAT)**.
   - **Exact Fine-Grained PAT Scope Required:** Under *Repository access*, pick **Only select repositories** → your private ClipForge repo; under *Repository permissions*, set **Actions: Read and write** (GitHub automatically includes **Metadata: Read-only**).
   - The PAT is stored strictly in your browser's `localStorage`, never exported into `config.json`, and sent only directly from your browser to `api.github.com`.
   - Click **Generate Clips (Cloud)** to dispatch [`.github/workflows/manual-clip.yml`](.github/workflows/manual-clip.yml), watch **Live Run Tracker** (`Queued → In Progress → Completed`), and download the 3-day `.mp4` artifacts directly from the run (or find them in Google Drive `Cclips/` if Drive secrets are configured).
3. **Option B — Zero-Token Local Run:** Click **Copy CLI Command** and run it in your local `.venv` (e.g. `python -m clipforge manual --url "..." --max-clips 3 --no-music`). Edited clips are saved locally under `temp/manual/` (or uploaded to `Cclips/` when `--upload-drive` is passed with valid credentials).

### 4. Companion Studio, Operations Control Center & Analytics Dashboard (`web/`)

Run the interactive `clipforge-studio` app (`Studio | Operations | Manual | Analytics`) to customize `config.json`, operate GitHub Actions directly from Cloudflare, and inspect cross-platform analytics:

```bash
cd web
npm ci
npm run dev
```

- **Operations Control Center (`Operations` tab):** Trigger `edit-pipeline.yml`, `upload-scheduler.yml`, `analytics-sync.yml`, `manual-clip.yml`, `backlog-alert.yml`, and `sync-from-upstream.yml`, monitor live runs in **IST (`Asia/Kolkata`)** with Cancel / Re-run Failed Jobs, toggle scheduled workflows on/off, and convert **IST schedules** (`HH:MM IST`) cleanly into UTC `cron` expressions.
- **Zero-Token Cloudflare Proxy + Access Lock:** Deploy `web/` on Cloudflare Pages with server-side `CF_GITHUB_TOKEN`, `CF_GITHUB_OWNER`, and `CF_GITHUB_REPO` environment variables + free Cloudflare Zero Trust email OTP lock so no GitHub PAT ever touches browser `localStorage` — see [docs/CLOUDFLARE_OPERATIONS.md](docs/CLOUDFLARE_OPERATIONS.md).
- **Analytics Bridge:** To sync live YouTube, Instagram, and Facebook telemetry locally, keep `clipforge analytics-serve` running in your Python `.venv` (default bridge URL: `http://127.0.0.1:8765`), use Cloud Sync (`analytics-data` branch), or import a snapshot generated by `clipforge analytics-sync`.

### 5. Public Showcase Landing Page (`landing/`)

Run the standalone public showcase locally:

```bash
cd landing
npm ci
npm run dev
```

---

## GitHub Actions & External VPS Deployment

Heavy media workloads (`faster-whisper`, `mediapipe`, `ffmpeg`) run faster and without GitHub-hosted runner time limits on an external Linux VPS, while GitHub Actions schedules and dispatches every window.

### Included Workflows

| Workflow | Trigger / Schedule | Purpose |
|---|---|---|
| [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | Push & PR (`main`, `master`) | Runs `pytest -v`, `web/` lint + build, and `landing/` lint + build |
| [`.github/workflows/edit-pipeline.yml`](.github/workflows/edit-pipeline.yml) | Daily `05:00 UTC` + manual dispatch | Zero-runner-storage 3-stage DAG (`stage1-ingest` → `stage2-plan` → `stage2-edit` matrix → `stage2-finalize`) or VPS SSH |
| [`.github/workflows/manual-clip.yml`](.github/workflows/manual-clip.yml) | On-demand `workflow_dispatch` | Clips & edits a single video URL (including 1.5h-sectioned 6h–24h VODs with cleanup), 3-day artifact & Drive `Cclips/` |
| [`.github/workflows/upload-scheduler.yml`](.github/workflows/upload-scheduler.yml) | `0,10,20,30,40,50 7 * * *` + manual dispatch | Executes one 10-min slot (`schedule-slot`) or full day (`schedule-day`) with Drive state sync & quota-aware deletion |
| [`.github/workflows/backlog-alert.yml`](.github/workflows/backlog-alert.yml) | Daily `08:00 UTC` + manual dispatch | Checks `Pclips/` for clips `>= 7` days old and sends Gmail alert |
| [`.github/workflows/clipforge-fix.yml`](.github/workflows/clipforge-fix.yml) | `workflow_run` on pipeline failure + manual dispatch | Self-healing AI bug fixer (`ClipForge Fix`): diagnoses failed runs, patches allowlisted code, runs `pytest` + `secret_scan`, and auto-pushes or opens a PR |
| [`.github/workflows/sync-from-upstream.yml`](.github/workflows/sync-from-upstream.yml) | Daily `09:00 UTC` + manual / `repository_dispatch` | Syncs core code & merges new `config.json` defaults from upstream without overwriting private settings |
| [`.github/workflows/notify-private-sync.yml`](.github/workflows/notify-private-sync.yml) | Push to `main` (optional) | Triggers instant `repository_dispatch` sync in a private deployment repo when sync secrets are configured |
| [`.github/workflows/deploy-landing.yml`](.github/workflows/deploy-landing.yml) | Push to `main` touching `landing/**` | Builds `landing/` and deploys to GitHub Pages (automatically skipped on private repos) |

### Repository Variables & Secrets (`Settings → Secrets and variables → Actions`)

#### Variables
| Variable | Values / Default | Purpose |
|---|---|---|
| `CLIPFORGE_USE_VPS` | `true` / unset | Set to `true` to offload edit, upload, and backlog jobs to your VPS over SSH |
| `CLIPFORGE_TIMEZONE` | `UTC` (default) | IANA timezone passed to the pipeline (`edit-pipeline`, `upload-scheduler`, `backlog-alert`) |
| `HEALER_PROVIDER_ORDER` | `auto` / unset | Optional comma-separated AI provider priority for `ClipForge Fix` (e.g. `deepseek,nvidia` or `anthropic,openai`) |
| `AI_PROVIDER_ORDER` | `auto` / unset | Optional comma-separated AI provider priority for moment scoring & policy judge |
| `DEEPSEEK_MODEL` / `NVIDIA_MODEL` / `OPENAI_MODEL` / `ANTHROPIC_MODEL` / `GEMINI_MODEL` / `LLM_MODEL` / `LLM_BASE_URL` | provider defaults | Optional model or custom OpenAI-compatible endpoint overrides |
| `PRIVATE_SYNC_REPO` | unset | Optional target `owner/repo` on upstream repo for `notify-private-sync.yml` |
| `UPSTREAM_REPO` | `bhavyavyas6554w2-netizen/ClipForge` | Upstream public repo (`owner/repo`) used by `sync-from-upstream.yml` |

#### Secrets
| Category | Secret Names | Notes |
|---|---|---|
| **Google Drive & YouTube** | `GOOGLE_DRIVE_CREDENTIALS`, `GOOGLE_TOKEN_JSON` | Full JSON contents of `credentials.json` and `token.json` |
| **YouTube Overrides (Optional)** | `YOUTUBE_CLIENT_SECRETS`, `YOUTUBE_TOKEN_JSON` | Separate YouTube OAuth secrets/tokens if distinct from Drive |
| **Drive Folder IDs (Optional)** | `DRIVE_ACLIPS_FOLDER_ID`, `DRIVE_CCLIPS_FOLDER_ID`, `DRIVE_PCLIPS_FOLDER_ID`, `DRIVE_MUSIC_FOLDER_ID`, `DRIVE_STATE_FOLDER_ID` | Pin pre-created stage, music, and `_clipforge_state/` folders in Drive |
| **AI / LLM & Fast Whisper** | `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`, `NVIDIA_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `MISTRAL_API_KEY`, `XAI_API_KEY`, `LLM_API_KEY` | Add ANY one or more cloud provider secrets (`auto` detects whichever exist, or set `HEALER_PROVIDER_ORDER` / `AI_PROVIDER_ORDER`); `GROQ_API_KEY` also unlocks `whisper-large-v3-turbo` transcription |
| **Cookies (Optional)** | `YT_COOKIES_TXT` | Optional non-mutating `cookies.txt` fallback (PO-token clients run first) |
| **Instagram & Facebook** | `INSTAGRAM_ACCESS_TOKEN`, `INSTAGRAM_IG_USER_ID`, `PUBLIC_VIDEO_BASE_URL`, `FACEBOOK_ACCESS_TOKEN`, `FACEBOOK_PAGE_ID` | Meta Graph API credentials and public MP4 host URL for IG Reels |
| **7-Day Gmail Alerts** | `GMAIL_ALERT_EMAIL`, `GMAIL_APP_PASSWORD`, `GMAIL_ALERT_TO` | Gmail SMTP sender, App Password, and alert recipient |
| **External VPS Offload** | `VPS_HOST`, `VPS_USER`, `VPS_PORT`, `VPS_SSH_KEY`, `VPS_WORK_DIR` | SSH connection details when `CLIPFORGE_USE_VPS == 'true'` |
| **Instant Auto-Sync (Optional)** | `PRIVATE_SYNC_TOKEN`, `PRIVATE_SYNC_REPO` | Fine-grained PAT (`Contents: Read & write`) and target `owner/repo` on the upstream repo for instant `repository_dispatch` sync |
| **Workflow Self-Healing (Optional)** | `HEALER_PAT` | Optional PAT with `workflow` scope only if you want `ClipForge Fix` to auto-PR edits inside `.github/workflows/` (standard code fixes work zero-config via default `GITHUB_TOKEN`) |

### Built-In Self-Healing CI (`ClipForge Fix`)

When you click **Use this template** to create your private repository, [`.github/workflows/clipforge-fix.yml`](.github/workflows/clipforge-fix.yml) enables self-healing CI out of the box using GitHub Actions' built-in `GITHUB_TOKEN` (no extra PAT required for standard Python/`config.json` fixes):

- **Automatic Trigger (Private Repos Only):** Watches failures from `edit-pipeline.yml`, `upload-scheduler.yml`, `manual-clip.yml`, and `backlog-alert.yml` on `main` (skipped on the public template repo unless triggered manually via `workflow_dispatch`; exits `0` cleanly if no AI API key secret is configured yet).
- **Auth & Secret Safety:** Logs are scrubbed via `clipforge/security.py` before reaching any LLM. Missing credentials, expired OAuth tokens (`invalid_grant`, `401/403`), or YouTube cookie/CAPTCHA checks are classified as `auth_or_config_error` — code patching is skipped and an actionable Gmail alert is sent instead (never automating logins or scraping cookies).
- **Guardrails & Verification Gate:** Protected paths (`.env*`, `reeeee/`, `*keys.txt`, `credentials*`, `token*`, `cookies*`, `scripts/secret_scan.py`, `clipforge/security.py`, `clipforge/healer/`, `clipforge-fix.yml`) are hard-blocked. Candidate patches must pass `py_compile`, full `pytest -v`, and `scripts/secret_scan.py` (with 1 retry before reverting).
- **Hybrid Rollout & Loop Lock:** Safe diffs (`<= 3` files, `<= 120` changed lines, no workflow edits) auto-commit (`[clipforge-fix]`) and re-trigger the failed workflow; larger diffs open a Pull Request (`clipforge-fix/run-<id>`). A 24-hour loop lock (`max_attempts_per_error: 2` in `config.json` → `"healer"`) prevents infinite retries and escalates to Gmail.

### Auto-Sync Your Private Repo

Private repositories created from this template stay up to date with zero merge conflicts:

- **Daily & 1-Click Manual Sync (No Token Required):** [`.github/workflows/sync-from-upstream.yml`](.github/workflows/sync-from-upstream.yml) runs automatically every day at `09:00 UTC` (or anytime via **Actions → Sync Updates from Upstream ClipForge → Run workflow**). It shallow-clones upstream `main`, syncs core code/app directories (`clipforge/`, `web/`, `landing/`, `scripts/`, `tests/`, and shared manifests), and runs [`scripts/merge_config_defaults.py`](scripts/merge_config_defaults.py) to insert **only newly added keys** into `config.json`. Your private `channels`, `timezone`, `platforms`, `editor` styling, `.github/workflows/` cron schedules, `.env`, `temp/`, and credential files are never overwritten, and the workflow automatically skips itself when running on the public upstream repo.
- **Optional Instant-Sync Setup (Repo Owners):** If you maintain both an upstream public repo and a private deployment repo, add two Actions secrets in your **public** upstream repo (`Settings → Secrets and variables → Actions`):
  1. `PRIVATE_SYNC_TOKEN`: a fine-grained GitHub PAT scoped to your private repo with **Contents: Read and write** (or **Metadata + Contents** to trigger `repository_dispatch`).
  2. `PRIVATE_SYNC_REPO`: your private repo slug in `owner/repo` format.
  Whenever you push to `main` on the public repo, [`.github/workflows/notify-private-sync.yml`](.github/workflows/notify-private-sync.yml) triggers `upstream-clipforge-updated` so your private repo syncs within seconds. (Forks/clones without those secrets skip silently with exit `0`.)

### External Linux VPS Setup (`scripts/vps_runner.sh`)

On an Ubuntu/Debian VPS with Python 3.12, `ffmpeg`, and `node` installed:

```bash
git clone <your-private-repo-url> ~/ClipForge
cd ~/ClipForge
cp .env.example .env   # populate your credentials & chmod 600 .env

bash scripts/vps_runner.sh setup
bash scripts/vps_runner.sh status
```

`vps_runner.sh` manages `.venv` activation, `flock` concurrency locks, and daily logs under `temp/logs/`. Trigger it automatically from GitHub Actions (`CLIPFORGE_USE_VPS=true`) or directly via `crontab -e` on the VPS:

```cron
0 5 * * * cd ~/ClipForge && bash scripts/vps_runner.sh edit
0,10,20,30,40,50 7 * * * cd ~/ClipForge && bash scripts/vps_runner.sh upload-slot
0 8 * * * cd ~/ClipForge && bash scripts/vps_runner.sh check-backlog
```

---

## Verification & Quality Checks

Run the full test suite, dry-run simulators, and frontend checks before pushing changes:

```bash
# 1. Automated Python test suite (runs offline/mocked without live API keys)
pytest -v

# 2. End-to-end offline dry-run scripts
python scripts/dry_run_phase2.py --whisper-model tiny
python scripts/dry_run_phase3.py
python scripts/dry_run_phase4.py

# 3. Companion Studio (`web/`) lint & production build
cd web && npm run lint && npm run build

# 4. Public Showcase (`landing/`) lint & production build
cd ../landing && npm run lint && npm run build
```

---

## Documentation, Security & Legal

- **Security Policy:** [SECURITY.md](SECURITY.md) — private deployment checklist, credential rules, and private advisory reporting.
- **Contributing Guide:** [CONTRIBUTING.md](CONTRIBUTING.md) — local setup, PR checklists, and CI verification steps.
- **Changelog:** [CHANGELOG.md](CHANGELOG.md) — release notes for `v1.0.0`.
- **License:** [MIT License](LICENSE).

### Copyright & Platform ToS Notice

ClipForge automates discovering, re-clipping, editing, and re-publishing content from creator channels. Before enabling live uploads, ensure you hold explicit permission, licenses, or valid transformative fair-use rights for all source material and comply with YouTube, Instagram, and Facebook Terms of Service and monetization policies.

---

## Star History & Contributing

[![Star History Chart](https://api.star-history.com/svg?repos=bhavyavyas6554w2-netizen/ClipForge&type=Date)](https://www.star-history.com/#bhavyavyas6554w2-netizen/ClipForge&Date)

- Contributions, bug reports, and feature ideas are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a PR.
- If ClipForge saves you $30–$99/mo in clipping subscriptions, consider giving the repo a **Star**!
