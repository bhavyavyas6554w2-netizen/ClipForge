# Contributing to ClipForge

Thank you for your interest in contributing to **ClipForge**!

## Prerequisites

- **Python 3.12**
- **FFmpeg** (`ffmpeg` and `ffprobe` available on `PATH`)
- **Node.js 22** (with `npm`)

## Local Setup

### 1. Python Pipeline (`clipforge/`)

```bash
git clone https://github.com/bhavyavyas6554w2-netizen/ClipForge.git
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

Copy `.env.example` to `.env` if you need local environment variables for testing (all core tests run offline/mocked without live API keys).

### 2. Companion Studio Web App (`web/`)

```bash
cd web
npm ci
npm run dev
```

### 3. Public Showcase Landing Page (`landing/`)

```bash
cd landing
npm ci
npm run dev
```

## Required Checks Before Opening a PR

All pull requests are verified by CI (`.github/workflows/ci.yml`). Run these locally before pushing:

```bash
# Python test suite & secret scan (from repo root, inside .venv)
pytest -v
python scripts/secret_scan.py

# Studio web app
cd web
npm run lint
npm run build
npm test

# Landing page
cd ../landing
npm run lint
npm run build
```

## Branch Naming & PR Expectations

- **Branch naming:** Use descriptive prefixes such as:
  - `feat/<short-topic>` for new features
  - `fix/<short-topic>` for bug fixes
  - `docs/<short-topic>` for documentation updates
  - `chore/<short-topic>` for maintenance or CI updates
- **Keep PRs focused and clean:**
  - Never commit `.env`, `credentials.json`, `token.json`, `youtube_token.json`, `cookies.txt`, or API keys.
  - Never commit temporary downloads, rendered clips, or large raw media files (`temp/`, `*.mp4`, `*.mkv`, `*.wav`).
  - Include tests for Python changes and verify `web/` or `landing/` changes with `npm run lint && npm run build`.
  - Use the provided Pull Request template and fill out the verification and security checklists.
