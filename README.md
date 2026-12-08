# ClipForge — Automated YouTube Clipping, Editing & Multi-Platform Upload Pipeline

**ClipForge** monitors 8 YouTube channels for new uploads and ended livestreams (last 24h), splits long VODs into 1-hour chunks, extracts top moments using audio energy + `faster-whisper` + FreeLLMAPI scoring, auto-edits vertical `9:16` Shorts/Reels with facecam layout, animated subtitles, and ClipForge branding, and publishes on a daily schedule to **YouTube Shorts**, **Instagram Reels**, and **Facebook Reels**.

> **Template Repo:** Click **"Use this template"** on GitHub to create your own **private** repository, then configure your secrets in **Settings → Secrets and variables → Actions** (or on an external VPS).

---

## Architecture Overview

```text
Google Drive
 ├── Aclips/    ← Raw best-moment clips (Stage 1)
 ├── Cclips/    ← Fully edited 9:16 clips ready to upload (Stage 2)
 ├── Pclips/    ← Overflow backlog (>6/day cap, max 7 days before Gmail alert)
 └── Uploaded/  ← Archived after successful social upload

Daily Schedule (configurable in config.json)
 ├── 05:00  Edit window: scan 8 channels → chunk → extract moments → Top-6 → edit → Cclips/
 ├── 07:00  Upload window starts (1 video every 10 min: 07:00..07:50, max 6/day)
 ├── 50/50  Backlog rule: 3 fresh from Cclips/ + 3 oldest from Pclips/ (when available)
 └── 08:00  7-day backlog check: Gmail email alert if any clip sits in Pclips/ >= 7 days
```

---

## 1. Local Setup (Python 3.12 `.venv`)

### Prerequisites
- **Python 3.12**
- **FFmpeg** (`ffmpeg` and `ffprobe` on `PATH`)
- **Node.js** (recommended runtime for `yt-dlp` YouTube extraction)

### Install

```bash
git clone <your-private-repo-url>
cd ClipForge

python3.12 -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1

pip install --upgrade pip
pip install -r requirements.txt
pip install -e .
```

### Configure `.env`

Copy `.env.example` to `.env` (never commit `.env`, `credentials.json`, `token.json`, or `cookies.txt`):

```bash
cp .env.example .env
```

Fill in the credentials you use:

| Variable | Purpose |
|---|---|
| `FREELLM_API_KEY`, `FREELLM_BASE_URL`, `FREELLM_MODEL` | OpenAI-compatible LLM scoring for best-moment selection |
| `GOOGLE_DRIVE_CREDENTIALS_FILE`, `GOOGLE_TOKEN_FILE` | Google Drive v3 (`Aclips/`, `Cclips/`, `Pclips/`) |
| `DRIVE_ACLIPS_FOLDER_ID`, `DRIVE_CCLIPS_FOLDER_ID`, `DRIVE_PCLIPS_FOLDER_ID` | Optional pre-created Drive folder IDs |
| `YOUTUBE_CLIENT_SECRETS_FILE`, `YOUTUBE_TOKEN_FILE` | YouTube Data API v3 OAuth2 (`youtube.upload` scope) |
| `INSTAGRAM_ACCESS_TOKEN`, `INSTAGRAM_IG_USER_ID`, `PUBLIC_VIDEO_BASE_URL` | Instagram Graph API Reels publishing |
| `FACEBOOK_ACCESS_TOKEN`, `FACEBOOK_PAGE_ID` | Facebook Page Reels Graph API |
| `GMAIL_ALERT_EMAIL`, `GMAIL_APP_PASSWORD`, `GMAIL_ALERT_TO` | 7-day `Pclips/` backlog Gmail alert notifications |
| `YT_COOKIES_FILE` | Optional Netscape `cookies.txt` for `yt-dlp` |
| `CLIPFORGE_TIMEZONE` | IANA timezone for 5 AM / 7 AM windows (default `UTC`) |

---

## 2. CLI Quick Reference

```bash
# Phase 1: Scan 8 channels & download/chunk
python -m clipforge.cli scan
python -m clipforge.cli ingest

# Phase 2: Extract best moments, init Drive folders, select Top-6
python -m clipforge.cli drive-init
python -m clipforge.cli extract-moments temp/chunks/chunk_000.mp4 --upload-drive
python -m clipforge.cli select-top --source drive --tag-drive

# Phase 3: Edit 9:16 vertical clip (facecam + subtitles + branding)
python -m clipforge.cli edit-clip temp/aclips/clip_01.mp4 --upload-drive

# Phase 4: Upload, preview schedule, execute 10-min slot, check 7-day backlog
python -m clipforge.cli upload-clip temp/cclips/clip_01_edited.mp4 --dry-run
python -m clipforge.cli schedule-plan --source drive
python -m clipforge.cli schedule-slot --source drive --dry-run
python -m clipforge.cli schedule-day --source drive --dry-run
python -m clipforge.cli check-backlog --source drive --dry-run
python -m clipforge.cli run-edit-window --dry-run
```

---

## 3. GitHub Actions + External VPS Setup

Heavy video processing (`faster-whisper`, `mediapipe`, `ffmpeg`) runs faster and without free-runner limits on an external Linux VPS, while GitHub Actions orchestrates the schedule.

### Repository Secrets (Settings → Secrets and variables → Actions)

Add these **Secrets**:
- `GOOGLE_DRIVE_CREDENTIALS` (contents of `credentials.json`)
- `GOOGLE_TOKEN_JSON` (contents of `token.json` with Drive + YouTube scopes)
- `FREELLM_API_KEY`, `FREELLM_BASE_URL`, `FREELLM_MODEL`
- `INSTAGRAM_ACCESS_TOKEN`, `INSTAGRAM_IG_USER_ID`, `PUBLIC_VIDEO_BASE_URL`
- `FACEBOOK_ACCESS_TOKEN`, `FACEBOOK_PAGE_ID`
- `GMAIL_ALERT_EMAIL`, `GMAIL_APP_PASSWORD`, `GMAIL_ALERT_TO`
- Optional for VPS offload: `VPS_HOST`, `VPS_USER`, `VPS_PORT`, `VPS_SSH_KEY`, `VPS_WORK_DIR`

Add these **Variables** (optional):
- `CLIPFORGE_USE_VPS`: set to `true` to offload `.github/workflows/edit-pipeline.yml` and `.github/workflows/upload-scheduler.yml` to your VPS over SSH.
- `CLIPFORGE_TIMEZONE`: e.g. `UTC` or `America/New_York`.

### External VPS Setup

On your Ubuntu/Debian VPS:

```bash
git clone <your-private-repo-url> ~/ClipForge
cd ~/ClipForge
cp .env.example .env   # populate secrets on VPS
bash scripts/vps_runner.sh setup
bash scripts/vps_runner.sh status
```

You can either trigger `vps_runner.sh` from GitHub Actions (`CLIPFORGE_USE_VPS=true`) or run it directly via VPS `crontab`:

```cron
0 5 * * * cd /home/ubuntu/ClipForge && bash scripts/vps_runner.sh edit >> temp/logs/cron.log 2>&1
0,10,20,30,40,50 7 * * * cd /home/ubuntu/ClipForge && bash scripts/vps_runner.sh upload-slot >> temp/logs/cron.log 2>&1
0 8 * * * cd /home/ubuntu/ClipForge && bash scripts/vps_runner.sh check-backlog >> temp/logs/cron.log 2>&1
```

---

## 4. Verification & Dry-Run Scripts

```bash
# Run full automated test suite
pytest -v

# Run Phase 4 scheduler + multi-platform dry-run simulation
python scripts/dry_run_phase4.py
```

---

## 5. Copyright & Platform ToS Notice

ClipForge automates re-clipping and re-publishing third-party creator content. Ensure you have proper rights, licenses, or transformative fair-use justification and comply with YouTube, Instagram, and Facebook Terms of Service before enabling live uploads.
