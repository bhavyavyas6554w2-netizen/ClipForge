# Changelog

All notable changes to **ClipForge** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.0.0] - 2026-12-30

### Full-Bleed 9:16 Rendering & Video Composition
- **Full-Bleed 9:16 Center-Crop PiP & Fullscreen (`clipforge/editor/facecam.py`, `web/src/components/ShortsPreviewCanvas.tsx`):** Replaced 16:9 letterboxed blur bars with crisp `scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1` vertical center-crop across `round`/`circle`, `square`/`rounded`/`pip`, and no-facecam fullscreen renders, maintaining 1:1 Web Studio preview parity and split-screen (`top_half`, `bottom_half`, `left_split`, `right_split`) layouts.
- **Facecam Detection & Filter Ordering (`clipforge/editor/facecam.py`, `clipforge/editor/pipeline.py`):** Overhauled MediaPipe/Haar corner & edge-zone facecam detection with talking-head rejection and `fps=30` normalization prior to overlays.

### Branding Panel Overhaul & Dynamic Base Creator Name Tag
- **Base Creator Name Tag Across All 6 Layouts (`clipforge/editor/branding.py`, `clipforge/editor/facecam.py`, `web/src/components/panels/BrandingPanel.tsx`, `web/src/components/ShortsPreviewCanvas.tsx`):** Moved Creator Name Tag controls into `BrandingPanel`, removed hardcoded mock badges from preview, and added `strip_creator_name_suffixes()` / `resolve_base_creator_name()` to strip `@` and trailing generic suffixes (`Gaming`, `Gamer`, `Games`, `Vlog`, `Vlogs`, `Live`, `Clips`, `Shorts`, `Plays`, `Reacts`, `Streams`, `Official`, `TV`, `YT`, `HD`) with FFmpeg `drawtext=expansion=none` and interactive canvas drag parity.
- **Independent 0–100% Background Banner Opacity Controls:** Added `watermark_bg_opacity` and `creator_tag_bg_opacity` (`0.0–1.0`) sliders in `BrandingPanel` synced to Web Studio preview and FFmpeg (`box=0` at `0%` / `boxcolor=black@opacity` + transparent PNG pill backing).
- **Custom Brand Logo Upload, Music Pool, Campaigns & Profanity Sanitizer:** Added custom PNG/WebP/JPEG logo upload (`logo_data_url`/`logo_path`), YouTube Studio Audio Library background music pool with Auto Duck/Manual mixing (`clipforge/editor/music.py`), Campaign Mode (`clipforge/campaigns/`), and brand-safe profanity & adult-content filtering (`clipforge/utils/profanity.py`).

### Pipeline Reliability, Zero-Runner-Storage DAG & Auto-Healer
- **CLI & Workflow Re-Run Reliability (`clipforge/cli.py`, `clipforge/scheduler/pipeline_stages.py`, `.github/workflows/edit-pipeline.yml`):** Restored `stage2-plan` CLI subcommand dispatch, enforced line-buffered flushed logging (`_FlushedStreamHandler`) + secret-redacted stderr tracebacks, and propagated `stage1-ingest` `run_id` output (with `PYTHONUNBUFFERED=1`) to fix `Re-run failed jobs` mismatches.
- **Zero-Runner-Storage 3-Stage Pipeline & Drive Hardening (`clipforge/storage/`, `clipforge/scanner/`, `clipforge/manual.py`):** Added `StorageQuotaGuard`, Drive `_clipforge_state/` delta merging, HTTP 308 resumable upload fix + transport retries, cookie-less PO-token downloads, `CVideo` direct-upload mode, manual single-video clipping mode, and 100% live multi-platform analytics (`analytics-data` branch + `analytics-sync`).
- **ClipForge Fix Auto-Healer (`clipforge/healer/`):** Added provider-agnostic self-healing CI workflow with persistent incident/playbook memory, 16 pre-seeded AI playbooks, strict `human_action_required` auth boundaries, and LLM JSON-validation failover.

### Security & Schema Hardening
- **Security & Isolation Audit:** Enforced strict URL hostname validation, `require_https=True` + `allow_redirects=False`, CSRF protections on the local analytics server, symlink-safe healer patch guards, TLS SMTP context for backlog/healer alerts, public-template vs private-repo workflow isolation, and `scripts/secret_scan.py` zero-leak verification.
- **Expanded Verification Suites:** Expanded automated verification to 218 `pytest` tests and 5 `web/tests/chaos_schema.test.mjs` schema/chaos tests.

### Previously Added (Post-1.0.0)
- **Background Music / YouTube Studio Audio Library System (`clipforge/editor/music.py`, `web/src/components/panels/MusicPanel.tsx`):**
  - Added `editor.music` configuration (`config.json`, `clipforge/config.py`, `web/src/types/config.ts`, `web/src/utils/configSchema.ts`) with a 4–6 track YouTube Studio Audio Library preset pool, `assets/music/*.mp3` + `assets/music/*.wav` `.gitignore` rules, and optional `DRIVE_MUSIC_FOLDER_ID` / Google Drive `Music/` support (`clipforge/storage/gdrive.py`).
  - Added `select_music_track()` (`energy_match`, `round_robin`, `random_no_repeat`, `fixed` persisted in `temp/music_history.json`), `resolve_music_file()` (local-first with Drive fallback and safe missing-file skip), and `build_music_audio_filter()` supporting **Auto** (`loudnorm` + speech-triggered `sidechaincompress` ducking) and **Manual** (`0%–100%` music / `0%–150%` voice + fade in/out) FFmpeg audio mixing.
  - Integrated music mixing + JSON sidecar metadata (`music_track`, `music_volume_mode`) into `clipforge/editor/pipeline.py`, CLI overrides (`--music-mode`, `--music-volume-mode`, `--music-volume`) in `clipforge/cli.py`, and the Companion Studio **Music** panel + `ShortsPreviewCanvas.tsx` badge.
- **Campaign Mode (`clipforge/campaigns/`, `web/src/components/panels/CampaignsPanel.tsx`):**
  - Added Whop/Vyro campaign discovery, brief-aware moment scoring, deterministic Policy Judge compliance evaluation, CLI commands (`campaigns-discover`, `campaign-submissions`), and Studio queue tracking (`temp/campaign_submissions.json`).
- **Multi-Source Video Channels & Custom Platform API Connectors (`clipforge/scanner/`, `clipforge/uploader/custom_api.py`, `clipforge/analytics/custom_api.py`):**
  - Added Kick, Twitch, and custom `yt-dlp` source channel scanning alongside zero-quota YouTube RSS, plus plug-and-play custom REST upload & analytics platform connectors with strict env-var-name secret validation.

## [1.0.0] - 2026-12-08

### Added
- **Automated Channel Scanner, Downloader & Chunker (`clipforge/scanner/`):**
  - Sequential 24-hour YouTube channel scanner using zero-quota Atom RSS feeds (`feeds/videos.xml`) paired with `yt-dlp` metadata checks to detect new uploads and ended livestreams (`was_live`) while skipping live/upcoming streams.
  - Resilient `yt-dlp` downloader with optional Netscape `cookies.txt` support and H.264/MP4 stream selection.
  - FFmpeg 1-hour VOD chunker (`ffprobe` duration check + lossless `-f segment -segment_time 3600` splitting).
- **Hybrid Best-Moment Extractor & Top-6 Selector (`clipforge/scanner/`, `clipforge/storage/`):**
  - Hybrid moment detection combining FFmpeg 16 kHz WAV extraction, `librosa` RMS energy + onset-strength peaks, `faster-whisper` word-level transcripts, and OpenAI-compatible FreeLLMAPI scoring with an offline heuristic fallback.
  - Google Drive v3 integration (`Aclips/`, `Cclips/`, `Pclips/`, `Uploaded/`) supporting Service Account and OAuth2 credentials.
  - Cross-channel Top-6 clip selector ranking extracted candidates across all monitored channels.
- **9:16 Auto-Editor (`clipforge/editor/`):**
  - MediaPipe + OpenCV facecam auto-detector (BlazeFace Tasks API with Haar cascade fallback and Sobel edge refinement) supporting 6 configurable layouts (`round`, `square`, `top_half`, `bottom_half`, `left_split`, `right_split`) with adjustable radius, size, and position.
  - Word-level ASS subtitle engine powered by `faster-whisper` with 20 font presets (including `Cinzel`), 10 selectable text animations, core FFmpeg/ASS visual filters, and an optional overlay filter renderer.
  - ClipForge corner watermark branding and vertical `9:16` end highlight card renderer.
- **Multi-Platform Uploaders, Scheduler & Backlog Alerts (`clipforge/uploader/`, `clipforge/scheduler/`):**
  - Sequential uploaders for YouTube Shorts (`google-api-python-client`), Instagram Reels (Graph API), and Facebook Page Reels (3-step Graph API), plus `--dry-run` support.
  - Daily scheduler with a 5:00 AM edit window, 7:00 AM upload window at 10-minute intervals (`07:00..07:50`), 6/day upload cap, 50/50 split (`3` fresh `Cclips/` + `3` oldest `Pclips/`), and overflow queueing to `Pclips/`.
  - 7-day `Pclips/` backlog aging monitor with Gmail SMTP App Password alerts, GitHub Actions automation workflows, and `scripts/vps_runner.sh` for external Linux VPS execution.
- **Companion Studio Web App (`web/`):**
  - React + TypeScript + Tailwind CSS customization studio with live `9:16` Shorts preview canvas, facecam/subtitle/branding/schedule panels, and schema-validated `config.json` import/export.
- **Multi-Platform Analytics Engine & Dashboard (`clipforge/analytics/`, `web/`):**
  - Analytics aggregator, CLI (`analytics-sync`, `analytics-serve`), and Studio dashboard views for `Total`, `YouTube`, `Instagram`, and `Facebook` with retention curves, active-hour heatmaps, `Cclips` vs `Pclips` telemetry, and clip drill-down modals.
- **Public Showcase Landing Page (`landing/`):**
  - Standalone public showcase site for the GitHub template repository with interactive pipeline walkthroughs, 8-channel mosaic, schedule scrubber, deployment guide, and GitHub Pages deployment workflow (`.github/workflows/deploy-landing.yml`).

[2.0.0]: https://github.com/bhavyavyas6554w2-netizen/ClipForge/releases/tag/v2.0.0
[1.0.0]: https://github.com/bhavyavyas6554w2-netizen/ClipForge/releases/tag/v1.0.0
