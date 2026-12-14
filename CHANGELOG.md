# Changelog

All notable changes to **ClipForge** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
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

[1.0.0]: https://github.com/bhavyavyas6554w2-netizen/ClipForge/releases/tag/v1.0.0
