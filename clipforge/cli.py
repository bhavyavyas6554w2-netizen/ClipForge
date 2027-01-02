"""ClipForge CLI entrypoint (Phase 1-4: ingest, moments, edit-clip, upload-clip, scheduler)."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import traceback
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

from clipforge.analytics import collect_analytics_snapshot, serve_analytics_api
from clipforge.campaigns import (
    CampaignDiscoveryFilters,
    append_campaign_submission,
    discover_campaigns_report,
    evaluate_clip_compliance,
    load_campaign_submissions,
    resolve_campaign_for_clip,
    update_submission_status,
)
from clipforge.config import DEFAULT_CONFIG_PATH, load_config
from clipforge.healer.memory import record_repo_activity
from clipforge.scanner import (
    download_video,
    extract_best_moments,
    scan_channel,
    scan_channels_sequentially,
    select_top_clips_from_drive,
    select_top_clips_from_local,
    split_into_chunks,
)
from clipforge.scheduler import (
    SchedulerState,
    check_backlog_and_alert,
    get_timezone,
    list_queued_clips_from_drive,
    list_queued_clips_from_local,
    plan_daily_uploads,
    run_daily_upload_batch,
    run_edit_window,
    run_next_upload_slot,
    run_stage1_ingest,
    stage2_finalize,
    stage2_plan,
    stage2_worker,
)
from clipforge.security import redact_secrets
from clipforge.storage import DriveStateStore, GoogleDriveClient, StorageQuotaGuard
from clipforge.uploader import build_upload_metadata, run_direct_upload, upload_to_platforms

logger = logging.getLogger(__name__)


class _FlushedStreamHandler(logging.StreamHandler):
    """Console StreamHandler that flushes immediately so CI logs are never lost."""

    def emit(self, record: logging.LogRecord) -> None:
        super().emit(record)
        self.flush()


def _flush_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass


def _print_fatal_error(exc: BaseException, context: str = "") -> None:
    if getattr(exc, "_clipforge_logged", False):
        return
    try:
        setattr(exc, "_clipforge_logged", True)
    except Exception:
        pass
    prefix = f"[{context}] " if context else ""
    tb = traceback.format_exc()
    msg = redact_secrets(f"{prefix}{type(exc).__name__}: {exc}")
    if tb and tb.strip() != "NoneType: None":
        msg = redact_secrets(f"{prefix}Fatal error:\n{tb}")
    try:
        sys.stderr.write(msg.rstrip("\n") + "\n")
        sys.stderr.flush()
    except Exception:
        pass


def _configure_logging(verbose: bool) -> None:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(line_buffering=True, write_through=True)
            except Exception:
                pass
    level = logging.DEBUG if verbose else logging.INFO
    root = logging.getLogger()
    root.setLevel(level)
    has_console_handler = any(
        isinstance(h, logging.StreamHandler) and not type(h).__name__.endswith("CaptureHandler")
        for h in root.handlers
    )
    if not has_console_handler:
        handler = _FlushedStreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        root.addHandler(handler)


def _record_cli_activity(
    *,
    cfg: object,
    config_path: Path | None,
    event_type: str,
    workflow: str,
    status: str,
    summary: str,
    dry_run: bool = False,
    details: dict[str, object] | None = None,
) -> None:
    """Fail-safe CLI activity timeline recorder for healer context."""
    if dry_run:
        return
    try:
        repo_root = config_path.resolve().parent if config_path is not None else Path.cwd()
        record_repo_activity(
            event_type=event_type,
            workflow=workflow,
            status=status,
            summary=summary,
            details=details,
            cfg=cfg,  # type: ignore[arg-type]
            repo_root=repo_root,
        )
    except Exception:
        pass


def _serialize_item(obj: object) -> str:
    if isinstance(obj, Path):
        return str(obj)
    if hasattr(obj, "isoformat"):
        return obj.isoformat()  # type: ignore[no-any-return]
    return str(obj)


def main(argv: list[str] | None = None) -> int:
    """Run ClipForge CLI commands."""
    parser = argparse.ArgumentParser(prog="clipforge", description="ClipForge pipeline CLI")
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help="Path to config.json (default: ./config.json)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")

    subparsers = parser.add_subparsers(dest="command", required=True)

    # Phase 1 commands
    scan_parser = subparsers.add_parser("scan", help="Scan channel(s) for 24h uploads/ended lives")
    scan_parser.add_argument("--channel", type=str, help="Single channel name, handle, or ID")
    scan_parser.add_argument("--hours", type=int, help="Override lookback hours (default from config)")
    scan_parser.add_argument("--json", action="store_true", help="Output JSON")

    ingest_parser = subparsers.add_parser(
        "ingest",
        help="Sequentially scan, download, and 1-hour chunk videos",
    )
    ingest_parser.add_argument("--channel", type=str, help="Single channel name, handle, or ID")
    ingest_parser.add_argument("--hours", type=int, help="Override lookback hours (default from config)")
    ingest_parser.add_argument("--chunk-seconds", type=int, help="Override chunk duration seconds")
    ingest_parser.add_argument("--overwrite", action="store_true", help="Re-download and re-chunk")

    dl_parser = subparsers.add_parser("download", help="Download a single YouTube URL")
    dl_parser.add_argument("url", type=str, help="YouTube video URL")
    dl_parser.add_argument("--channel-id", type=str, default=None, help="Optional channel subfolder")
    dl_parser.add_argument("--overwrite", action="store_true", help="Overwrite existing file")

    chunk_parser = subparsers.add_parser("chunk", help="Split a local video into 1-hour chunks")
    chunk_parser.add_argument("video_path", type=Path, help="Path to local video file")
    chunk_parser.add_argument("--chunk-seconds", type=int, help="Override chunk duration seconds")
    chunk_parser.add_argument("--overwrite", action="store_true", help="Overwrite existing chunks")

    # Phase 2 commands
    moments_parser = subparsers.add_parser(
        "extract-moments",
        help="Extract best short-form moments from a local video chunk",
    )
    moments_parser.add_argument("chunk_path", type=Path, help="Path to local video chunk")
    moments_parser.add_argument("--channel", type=str, default="Local", help="Channel name/handle/ID")
    moments_parser.add_argument("--video-id", type=str, default=None, help="Source video ID")
    moments_parser.add_argument("--video-title", type=str, default="", help="Source video title")
    moments_parser.add_argument("--min-seconds", type=float, default=None, help="Override min clip seconds")
    moments_parser.add_argument("--max-seconds", type=float, default=None, help="Override max clip seconds")
    moments_parser.add_argument("--min-score", type=float, default=None, help="Override min composite score")
    moments_parser.add_argument("--whisper-model", type=str, default=None, help="Override Whisper model")
    moments_parser.add_argument(
        "--campaign",
        type=str,
        default=None,
        help="Optional active campaign ID or name for brief-aware scoring and duration bounds",
    )
    moments_parser.add_argument(
        "--upload-drive",
        action="store_true",
        help="Upload extracted clips and metadata JSON to Drive Aclips/",
    )

    drive_init_parser = subparsers.add_parser(
        "drive-init",
        help="Ensure Aclips/, Cclips/, Pclips/ (and optional Music/) exist on Google Drive",
    )
    drive_init_parser.add_argument(
        "--include-music",
        action="store_true",
        help="Also ensure the Music/ folder exists on Drive",
    )

    drive_list_parser = subparsers.add_parser("drive-list", help="List files in a Drive stage folder")
    drive_list_parser.add_argument(
        "--folder",
        type=str,
        default="Aclips",
        help="Stage folder (Aclips, Cclips, Pclips, Music) or folder ID",
    )

    subparsers.add_parser(
        "drive-quota",
        help="Inspect Google Drive storageQuota and resolved adaptive mode (lite_15gb vs high_capacity)",
    )

    select_parser = subparsers.add_parser(
        "select-top",
        help="Select Top-K (default 6) best clips across all channels from Aclips",
    )
    select_parser.add_argument(
        "--source",
        choices=["local", "drive"],
        default="local",
        help="Read Aclips pool from local temp/aclips or Google Drive",
    )
    select_parser.add_argument("--clips-dir", type=Path, default=None, help="Local Aclips dir override")
    select_parser.add_argument("--top-k", type=int, default=None, help="Number of clips to select")
    select_parser.add_argument("--tag-drive", action="store_true", help="Tag selected files on Drive")
    select_parser.add_argument("--manifest", type=Path, default=None, help="Save selection manifest JSON")

    # Phase 3 commands
    edit_parser = subparsers.add_parser(
        "edit-clip",
        help="Edit a local raw clip into a 9:16 MP4 (facecam, subtitles, branding, optional Cclips/ upload)",
    )
    edit_parser.add_argument("clip_path", type=Path, help="Path to local raw MP4 clip")
    edit_parser.add_argument("--metadata", type=Path, default=None, help="Optional sidecar JSON path")
    edit_parser.add_argument("--output-dir", type=Path, default=None, help="Output directory (default: temp/cclips)")
    edit_parser.add_argument("--layout", type=str, default=None, help="Override facecam layout (round, square, top_half, bottom_half, left_split, right_split)")
    edit_parser.add_argument("--font", type=str, default=None, help="Override subtitle font preset")
    edit_parser.add_argument("--animation", type=str, default=None, help="Override subtitle animation")
    edit_parser.add_argument("--filter", dest="sub_filter", type=str, default=None, help="Override subtitle visual filter")
    edit_parser.add_argument("--campaign", type=str, default=None, help="Optional active campaign ID or name")
    edit_parser.add_argument("--no-end-card", action="store_true", help="Disable ClipForge end card")
    edit_parser.add_argument(
        "--music-mode",
        choices=["off", "auto_pool", "fixed"],
        default=None,
        help="Override background music mode (off, auto_pool, fixed)",
    )
    edit_parser.add_argument(
        "--music-volume-mode",
        choices=["auto", "manual"],
        default=None,
        help="Override background music volume mode (auto ducking vs manual level)",
    )
    edit_parser.add_argument(
        "--music-volume",
        type=float,
        default=None,
        help="Override manual background music volume (0.0 to 1.0)",
    )
    edit_parser.add_argument("--upload-drive", action="store_true", help="Upload edited clip & JSON to Drive Cclips/")

    # Phase 4 commands
    upload_parser = subparsers.add_parser(
        "upload-clip",
        help="Upload a local edited 9:16 MP4 clip to YouTube Shorts, Instagram Reels, and Facebook Reels",
    )
    upload_parser.add_argument("clip_path", type=Path, help="Path to local edited MP4 clip")
    upload_parser.add_argument("--metadata", type=Path, default=None, help="Optional sidecar JSON path")
    upload_parser.add_argument(
        "--platforms",
        nargs="+",
        default=None,
        help="Target platforms (default: config schedule.platforms + enabled custom_platforms)",
    )
    upload_parser.add_argument(
        "--platform",
        dest="single_platform",
        type=str,
        default=None,
        help="Single target platform (e.g. youtube, instagram, facebook, or custom platform id)",
    )
    upload_parser.add_argument("--video-url", type=str, default=None, help="Public video URL for Instagram Reels")
    upload_parser.add_argument("--campaign", type=str, default=None, help="Optional active campaign ID or name")
    upload_parser.add_argument("--dry-run", action="store_true", help="Validate and simulate uploads without API calls")

    direct_parser = subparsers.add_parser(
        "direct-upload",
        help="Upload ready-made videos directly from a Google Drive folder (default: CVideo) with anti-repeat history",
    )
    direct_parser.add_argument("--folder", type=str, default=None, help="Override Google Drive folder name (default: CVideo)")
    direct_parser.add_argument("--max-uploads", type=int, default=None, help="Max videos to upload per run")
    direct_parser.add_argument("--platforms", nargs="+", default=None, help="Override target upload platforms")
    direct_parser.add_argument(
        "--delete-after-upload",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Override delete_after_upload setting",
    )
    direct_parser.add_argument("--dry-run", action="store_true", help="Simulate direct uploads without mutating Drive or history")

    plan_parser = subparsers.add_parser(
        "schedule-plan",
        help="Preview today's 6/day 50/50 Cclips+Pclips upload plan and 7-day backlog aging",
    )
    plan_parser.add_argument("--source", choices=["drive", "local"], default="drive")
    plan_parser.add_argument("--cclips-dir", type=Path, default=None)
    plan_parser.add_argument("--pclips-dir", type=Path, default=None)

    slot_parser = subparsers.add_parser(
        "schedule-slot",
        help="Execute the single next 10-minute upload slot",
    )
    slot_parser.add_argument("--source", choices=["drive", "local"], default="drive")
    slot_parser.add_argument("--cclips-dir", type=Path, default=None)
    slot_parser.add_argument("--pclips-dir", type=Path, default=None)
    slot_parser.add_argument("--platforms", nargs="+", default=None)
    slot_parser.add_argument("--force-window", action="store_true", help="Ignore 07:00 start window check")
    slot_parser.add_argument("--dry-run", action="store_true", help="Simulate upload without mutating state/Drive")

    day_parser = subparsers.add_parser(
        "schedule-day",
        help="Execute today's full 6-clip upload batch (with optional 10-min cadence wait)",
    )
    day_parser.add_argument("--source", choices=["drive", "local"], default="drive")
    day_parser.add_argument("--cclips-dir", type=Path, default=None)
    day_parser.add_argument("--pclips-dir", type=Path, default=None)
    day_parser.add_argument("--platforms", nargs="+", default=None)
    day_parser.add_argument("--wait-cadence", action="store_true", help="Sleep upload_interval_minutes between uploads")
    day_parser.add_argument("--force-window", action="store_true", help="Ignore 07:00 start window check")
    day_parser.add_argument("--dry-run", action="store_true", help="Simulate uploads without mutating state/Drive")

    backlog_parser = subparsers.add_parser(
        "check-backlog",
        help="Check Pclips/ for clips >= 7 days old and send Gmail alert",
    )
    backlog_parser.add_argument("--source", choices=["drive", "local"], default="drive")
    backlog_parser.add_argument("--pclips-dir", type=Path, default=None)
    backlog_parser.add_argument("--dry-run", action="store_true", help="Format alert without sending Gmail")

    edit_win_parser = subparsers.add_parser(
        "run-edit-window",
        help="Run the 5:00 AM daily pipeline (scan -> chunk -> moments -> Top-6 -> edit -> Cclips/)",
    )
    edit_win_parser.add_argument("--force-window", action="store_true", help="Ignore 05:00 start window check")
    edit_win_parser.add_argument("--local-only", action="store_true", help="Skip Google Drive uploads")
    edit_win_parser.add_argument("--dry-run", action="store_true", help="Scan only without downloading or editing")

    stage1_parser = subparsers.add_parser(
        "stage1-ingest",
        help="Stage 1: resumable full-video / 1.5h-section ingest -> instant Aclips/ upload -> cleanup",
    )
    stage1_parser.add_argument("--force-window", action="store_true", help="Ignore 05:00 start window check")
    stage1_parser.add_argument("--local-only", action="store_true", help="Skip Google Drive uploads")
    stage1_parser.add_argument("--dry-run", action="store_true", help="Plan only without downloading or uploading")
    stage1_parser.add_argument(
        "--max-wall-minutes",
        type=float,
        default=None,
        help="Soft runtime budget in minutes before saving ingestion_state.json and pausing",
    )

    stage2_plan_parser = subparsers.add_parser(
        "stage2-plan",
        help="Stage 2 Fan-Out: select Top-K Aclips, pre-assign music, and shard across matrix workers",
    )
    stage2_plan_parser.add_argument("--run-id", type=str, default=None, help="Run ID identifier")
    stage2_plan_parser.add_argument("--max-clips", type=int, default=None, help="Override Top-K clip limit")
    stage2_plan_parser.add_argument("--manifest", type=Path, default=None, help="Optional local plan JSON path")
    stage2_plan_parser.add_argument(
        "--github-output",
        type=Path,
        default=None,
        help="Optional GITHUB_OUTPUT file to write matrix outputs",
    )
    stage2_plan_parser.add_argument("--dry-run", action="store_true", help="Plan only without pushing to Drive")

    stage2_worker_parser = subparsers.add_parser(
        "stage2-worker",
        help="Stage 2 Worker: edit one disjoint Aclips/ shard 1-by-1 -> Cclips/ -> delete Aclips/",
    )
    stage2_worker_parser.add_argument("--run-id", required=True, type=str, help="Run ID from stage2-plan")
    stage2_worker_parser.add_argument("--worker-index", required=True, type=int, help="0-based worker index")
    stage2_worker_parser.add_argument("--plan-file", type=Path, default=None, help="Optional local plan JSON path")
    stage2_worker_parser.add_argument("--dry-run", action="store_true", help="Simulate worker shard without edits")

    stage2_fin_parser = subparsers.add_parser(
        "stage2-finalize",
        help="Stage 2 Fan-In: merge worker delta_*.json files into Drive _clipforge_state/",
    )
    stage2_fin_parser.add_argument("--run-id", required=True, type=str, help="Run ID from stage2-plan")
    stage2_fin_parser.add_argument("--dry-run", action="store_true", help="Merge dry run without deleting deltas")
    stage2_fin_parser.add_argument(
        "--keep-plan",
        action="store_true",
        help="Retain stage2_plan_<run_id>.json after merging (e.g. when a worker shard failed and may be retried)",
    )

    # Phase 6 commands (Analytics)
    analytics_sync_parser = subparsers.add_parser(
        "analytics-sync",
        help="Fetch live YouTube, Instagram, and Facebook analytics into analytics_snapshot.json",
    )
    for p in (analytics_sync_parser,):
        p.add_argument(
            "--range",
            dest="date_range",
            choices=["24h", "7d", "28d", "90d", "365d", "since_published"],
            default="28d",
            help="Reporting window (default: 28d)",
        )
        p.add_argument(
            "--output",
            type=Path,
            default=Path("temp/analytics_snapshot.json"),
            help="Output JSON file path (default: temp/analytics_snapshot.json)",
        )
        p.add_argument(
            "--save-drive",
            action="store_true",
            help="Also save snapshot to Google Drive _clipforge_state/analytics_snapshot.json when Drive credentials exist",
        )
        p.add_argument(
            "--dry-run",
            action="store_true",
            help="Generate an honest zero/not_connected snapshot without calling external APIs",
        )

    analytics_group_parser = subparsers.add_parser(
        "analytics",
        help="Analytics commands (sync, serve)",
    )
    analytics_sub = analytics_group_parser.add_subparsers(dest="analytics_action", required=True)
    analytics_group_sync = analytics_sub.add_parser(
        "sync",
        help="Fetch live YouTube, Instagram, and Facebook analytics into analytics_snapshot.json",
    )
    analytics_group_sync.add_argument(
        "--range",
        dest="date_range",
        choices=["24h", "7d", "28d", "90d", "365d", "since_published"],
        default="28d",
        help="Reporting window (default: 28d)",
    )
    analytics_group_sync.add_argument(
        "--output",
        type=Path,
        default=Path("temp/analytics_snapshot.json"),
        help="Output JSON file path (default: temp/analytics_snapshot.json)",
    )
    analytics_group_sync.add_argument(
        "--save-drive",
        action="store_true",
        help="Also save snapshot to Google Drive _clipforge_state/analytics_snapshot.json when Drive credentials exist",
    )
    analytics_group_sync.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate an honest zero/not_connected snapshot without calling external APIs",
    )
    analytics_group_serve = analytics_sub.add_parser(
        "serve",
        help="Run lightweight local HTTP API server for live web Analytics syncing",
    )
    analytics_group_serve.add_argument("--host", type=str, default="127.0.0.1")
    analytics_group_serve.add_argument("--port", type=int, default=8765)
    analytics_group_serve.add_argument(
        "--web-dist",
        type=Path,
        default=None,
        help="Optional path to built web/dist bundle (auto-detected if present)",
    )
    analytics_group_serve.add_argument(
        "--api-only",
        action="store_true",
        help="Serve /api/* endpoints only without static Web Studio files",
    )

    analytics_serve_parser = subparsers.add_parser(
        "analytics-serve",
        help="Run lightweight local HTTP API server for live web Analytics syncing",
    )
    analytics_serve_parser.add_argument("--host", type=str, default="127.0.0.1")
    analytics_serve_parser.add_argument("--port", type=int, default=8765)
    analytics_serve_parser.add_argument(
        "--web-dist",
        type=Path,
        default=None,
        help="Optional path to built web/dist bundle (auto-detected if present)",
    )
    analytics_serve_parser.add_argument(
        "--api-only",
        action="store_true",
        help="Serve /api/* endpoints only without static Web Studio files",
    )

    # Campaign Mode commands
    camp_discover_parser = subparsers.add_parser(
        "campaigns-discover",
        help="Discover, filter, and rank Whop/Vyro pay-per-view clipping campaigns",
    )
    camp_discover_parser.add_argument(
        "--feed",
        type=str,
        default=None,
        help="Optional JSON feed URL or local JSON file path overriding discovery_feed_url",
    )
    camp_discover_parser.add_argument("--min-cpm", type=float, default=None, help="Override min CPM USD")
    camp_discover_parser.add_argument("--min-budget", type=float, default=None, help="Override min remaining budget USD")
    camp_discover_parser.add_argument(
        "--platform",
        action="append",
        dest="platforms",
        default=None,
        help="Allowed platform filter (repeatable)",
    )
    camp_discover_parser.add_argument(
        "--include-closed",
        action="store_true",
        help="Include closed or paused campaigns",
    )
    camp_discover_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Return sample Whop/Vyro fixtures when no discovery feed URL is configured",
    )
    camp_discover_parser.add_argument("--json", action="store_true", help="Output JSON")

    camp_sub_parser = subparsers.add_parser(
        "campaign-submissions",
        help="List or update manual submission status in temp/campaign_submissions.json",
    )
    camp_sub_parser.add_argument("--mark-submitted", type=str, default=None, help="Submission ID to mark submitted")
    camp_sub_parser.add_argument("--mark-ready", type=str, default=None, help="Submission ID to mark ready_to_submit")
    camp_sub_parser.add_argument("--json", action="store_true", help="Output JSON")

    # Manual Single-Video Clipping Mode
    manual_parser = subparsers.add_parser(
        "manual",
        help="Clip and edit a single video URL without channels, schedules, or background music",
    )
    manual_parser.add_argument(
        "--url",
        required=True,
        type=str,
        help="Single YouTube or supported video URL (http:// or https://)",
    )
    manual_parser.add_argument(
        "--max-clips",
        type=int,
        default=3,
        help="Maximum top-ranked clips to edit from the video (default: 3)",
    )
    manual_parser.add_argument(
        "--min-duration",
        type=float,
        default=None,
        help="Minimum clip duration in seconds (default: from config)",
    )
    manual_parser.add_argument(
        "--max-duration",
        type=float,
        default=None,
        help="Maximum clip duration in seconds (default: from config)",
    )
    manual_parser.add_argument(
        "--config-override",
        type=str,
        default=None,
        help="Optional JSON string or path to override JSON for subtitle/layout/branding settings",
    )
    manual_parser.add_argument(
        "--no-music",
        action="store_true",
        default=True,
        dest="no_music",
        help="Disable background music mixing (default: true in manual mode)",
    )
    manual_parser.add_argument(
        "--music",
        "--no-no-music",
        action="store_false",
        dest="no_music",
        help="Enable background music mixing in manual mode",
    )
    manual_parser.add_argument(
        "--whisper-model",
        type=str,
        default=None,
        help="Override Whisper speech-to-text model (e.g. tiny, base, small)",
    )
    manual_parser.add_argument(
        "--privacy-status",
        choices=["public", "unlisted", "private"],
        default=None,
        help="Override YouTube upload privacy status (public, unlisted, private)",
    )
    manual_parser.add_argument(
        "--skip-dedup",
        action="store_true",
        default=False,
        help="Bypass clip timestamp deduplication to allow re-clipping a manual URL",
    )
    manual_parser.add_argument(
        "--upload-drive",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Upload edited clips to Google Drive Cclips/ when credentials exist (saves locally otherwise)",
    )
    manual_parser.add_argument(
        "--auto-upload",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Auto-publish generated clips to YouTube Shorts (default: false)",
    )
    manual_parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Local output directory for manual edited clips (default: temp/manual)",
    )
    manual_parser.add_argument(
        "--cleanup-source",
        action="store_true",
        default=False,
        help="Immediately unlink downloaded source/chunk files and uploaded local outputs to conserve runner disk",
    )

    # Built-in Self-Healing CI Bug Fixer (ClipForge Fix)
    heal_parser = subparsers.add_parser(
        "heal-run",
        help="Diagnose and self-heal a failed GitHub Actions workflow run",
    )
    heal_parser.add_argument(
        "--repo",
        required=True,
        type=str,
        help="GitHub repository slug (owner/repo)",
    )
    heal_parser.add_argument(
        "--run-id",
        required=True,
        type=int,
        help="Failed GitHub Actions workflow run ID",
    )
    heal_parser.add_argument(
        "--mode",
        choices=["hybrid", "pr", "auto_push", "dry_run"],
        default=None,
        help="Override healer rollout mode from config.json",
    )

    # Local System Doctor
    doctor_parser = subparsers.add_parser(
        "doctor",
        help="Check local Python, .venv, FFmpeg/NVENC, Node/npm, web/, and .env health",
    )
    doctor_parser.add_argument("--json", action="store_true", help="Output JSON report")
    doctor_parser.add_argument(
        "--strict",
        action="store_true",
        help="Return non-zero exit code on warnings as well as failures",
    )
    doctor_parser.add_argument("--no-color", action="store_true", help="Disable ANSI colors")

    args = parser.parse_args(argv)
    _configure_logging(args.verbose)

    if args.command == "doctor":
        from clipforge.doctor import format_doctor_report, run_doctor

        repo_root = Path(args.config).resolve().parent
        report = run_doctor(repo_root=repo_root)
        if args.json:
            print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        else:
            use_color = (not args.no_color) and sys.stdout.isatty()
            print(format_doctor_report(report, use_color=use_color))
        if report.fail_count > 0 or (args.strict and report.warn_count > 0):
            return 1
        return 0

    cfg = load_config(args.config)

    if args.command in {"scan", "ingest"}:
        scanner_cfg = cfg.scanner
        if args.hours is not None:
            scanner_cfg = replace(cfg.scanner, lookback_hours=args.hours)

        if args.channel:
            ch = cfg.get_channel(args.channel)
            if ch is None:
                print(f"Channel not found in config.json: {args.channel}", file=sys.stderr)
                return 1
            videos = scan_channel(
                channel=ch,
                scanner_config=scanner_cfg,
                cookies_file=cfg.download.cookies_file,
                download_config=cfg.download,
            )
        else:
            videos = scan_channels_sequentially(
                channels=cfg.channels,
                scanner_config=scanner_cfg,
                cookies_file=cfg.download.cookies_file,
                download_config=cfg.download,
            )

        if args.command == "scan":
            if args.json:
                print(json.dumps([asdict(v) for v in videos], indent=2, default=_serialize_item))
            else:
                if not videos:
                    print(f"No new uploads or ended livestreams found in last {scanner_cfg.lookback_hours}h.")
                for v in videos:
                    dur = f"{v.duration_seconds:.0f}s" if v.duration_seconds is not None else "unknown"
                    print(
                        f"[{v.channel_name}] {v.title} ({v.video_id}) | "
                        f"status={v.live_status} | duration={dur} | at={v.effective_at.isoformat()} | {v.url}"
                    )
            return 0

        chunk_secs = args.chunk_seconds or cfg.download.chunk_duration_seconds
        processed = []
        for video in videos:
            local_path = download_video(
                url=video.url,
                download_config=cfg.download,
                channel_id=video.channel_id,
                overwrite=args.overwrite,
                scanner_config=scanner_cfg,
            )
            chunk_result = split_into_chunks(
                video_path=local_path,
                chunks_dir=cfg.download.chunks_dir,
                chunk_duration_seconds=chunk_secs,
                overwrite=args.overwrite,
            )
            processed.append(
                {
                    "video_id": video.video_id,
                    "channel": video.channel_name,
                    "title": video.title,
                    "downloaded_path": str(local_path),
                    "duration_seconds": chunk_result.duration_seconds,
                    "was_split": chunk_result.was_split,
                    "chunks": [str(p) for p in chunk_result.chunks],
                }
            )
        print(json.dumps(processed, indent=2))
        return 0

    if args.command == "download":
        path = download_video(
            url=args.url,
            download_config=cfg.download,
            channel_id=args.channel_id,
            overwrite=args.overwrite,
            scanner_config=cfg.scanner,
        )
        print(path)
        return 0

    if args.command == "chunk":
        chunk_secs = args.chunk_seconds or cfg.download.chunk_duration_seconds
        result = split_into_chunks(
            video_path=args.video_path,
            chunks_dir=cfg.download.chunks_dir,
            chunk_duration_seconds=chunk_secs,
            overwrite=args.overwrite,
        )
        print(
            json.dumps(
                {
                    "source_path": str(result.source_path),
                    "duration_seconds": result.duration_seconds,
                    "was_split": result.was_split,
                    "chunks": [str(p) for p in result.chunks],
                },
                indent=2,
            )
        )
        return 0

    if args.command == "extract-moments":
        assert cfg.moments is not None
        moments_cfg = cfg.moments
        if args.min_seconds is not None:
            moments_cfg = replace(moments_cfg, min_clip_seconds=args.min_seconds)
        if args.max_seconds is not None:
            moments_cfg = replace(moments_cfg, max_clip_seconds=args.max_seconds)
        if args.min_score is not None:
            moments_cfg = replace(moments_cfg, min_score_threshold=args.min_score)
        if args.whisper_model is not None:
            moments_cfg = replace(moments_cfg, whisper_model=args.whisper_model)

        matched_ch = cfg.get_channel(args.channel)
        ch_name = matched_ch.name if matched_ch else args.channel
        ch_id = matched_ch.channel_id if matched_ch else args.channel.lower()
        linked_campaign = (
            cfg.get_campaign(args.campaign)
            if args.campaign
            else resolve_campaign_for_clip(
                cfg.campaigns,
                sidecar={"channel_id": ch_id, "video_id": args.video_id or ""},
            )
        )
        if args.campaign and linked_campaign is None:
            print(f"Campaign not found in config.json: {args.campaign}", file=sys.stderr)
            return 1

        drive_client = GoogleDriveClient.from_config(cfg.drive) if args.upload_drive else None
        clips = extract_best_moments(
            chunk_path=args.chunk_path,
            moments_cfg=moments_cfg,
            freellm_cfg=cfg.freellm,
            ai_cfg=cfg.ai,
            channel_name=ch_name,
            channel_id=ch_id,
            video_id=args.video_id,
            video_title=args.video_title,
            drive_client=drive_client,
            campaign=linked_campaign,
        )

        drive_uploads = []
        if args.upload_drive and clips:
            assert drive_client is not None
            for clip in clips:
                vf, mf = drive_client.upload_clip_with_metadata(clip, folder="Aclips")
                drive_uploads.append({"clip_id": clip.clip_id, "video_file_id": vf.id, "meta_file_id": mf.id})

        print(
            json.dumps(
                {
                    "chunk": str(args.chunk_path),
                    "clips_extracted": len(clips),
                    "clips": [
                        {
                            "clip_id": c.clip_id,
                            "clip_path": str(c.clip_path),
                            "start_seconds": c.start_seconds,
                            "end_seconds": c.end_seconds,
                            "duration_seconds": c.duration_seconds,
                            "composite_score": c.composite_score,
                            "scoring_mode": c.scoring_mode,
                            "hook_title": c.hook_title,
                            "word_count": len(c.words),
                        }
                        for c in clips
                    ],
                    "drive_uploads": drive_uploads,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    if args.command == "drive-init":
        assert cfg.drive is not None
        drive = GoogleDriveClient.from_config(cfg.drive)
        include_music = bool(args.include_music or (cfg.editor and cfg.editor.music.enabled))
        folders = drive.ensure_stage_folders(include_music=include_music)
        print(json.dumps(folders, indent=2))
        return 0

    if args.command == "drive-list":
        assert cfg.drive is not None
        drive = GoogleDriveClient.from_config(cfg.drive)
        files = drive.list_files(args.folder)
        print(json.dumps([asdict(f) for f in files], indent=2))
        return 0

    if args.command == "drive-quota":
        assert cfg.drive is not None
        drive = GoogleDriveClient.from_config(cfg.drive)
        evaluation = StorageQuotaGuard(cfg.storage).inspect_drive(drive, include_aclips=True)
        print(json.dumps(evaluation.to_dict(), indent=2))
        return 0

    if args.command == "select-top":
        assert cfg.drive is not None and cfg.moments is not None
        top_k = args.top_k if args.top_k is not None else cfg.drive.top_k
        if args.source == "drive":
            drive = GoogleDriveClient.from_config(cfg.drive)
            sel = select_top_clips_from_drive(
                drive_client=drive,
                top_k=top_k,
                target_clip_seconds=cfg.moments.target_clip_seconds,
                tag_selected_on_drive=args.tag_drive,
                manifest_output=args.manifest,
                deduplicate_clips=cfg.moments.deduplicate_clips,
                dedup_overlap_ratio=cfg.moments.dedup_overlap_ratio,
                clip_history_file=cfg.moments.clip_history_file,
                local_stage_dirs=[
                    cfg.editor.output_dir if cfg.editor else Path("temp/cclips"),
                    (cfg.editor.output_dir.parent if cfg.editor else Path("temp")) / "pclips",
                    (cfg.editor.output_dir.parent if cfg.editor else Path("temp")) / "uploaded",
                ],
            )
        else:
            sel = select_top_clips_from_local(
                clips_dir=args.clips_dir or cfg.moments.clips_dir,
                top_k=top_k,
                target_clip_seconds=cfg.moments.target_clip_seconds,
                manifest_output=args.manifest,
                deduplicate_clips=cfg.moments.deduplicate_clips,
                dedup_overlap_ratio=cfg.moments.dedup_overlap_ratio,
                clip_history_file=cfg.moments.clip_history_file,
            )
        print(json.dumps(sel.to_dict(), indent=2, ensure_ascii=False))
        return 0

    if args.command == "edit-clip":
        assert cfg.editor is not None
        editor_cfg = cfg.editor
        if args.output_dir is not None:
            editor_cfg = replace(editor_cfg, output_dir=args.output_dir)
        if args.layout is not None:
            editor_cfg = replace(editor_cfg, facecam=replace(editor_cfg.facecam, layout=args.layout))
        sub_cfg = editor_cfg.subtitles
        if args.font is not None:
            sub_cfg = replace(sub_cfg, font=args.font)
        if args.animation is not None:
            sub_cfg = replace(sub_cfg, animation=args.animation)
        if args.sub_filter is not None:
            sub_cfg = replace(sub_cfg, filter=args.sub_filter)
        editor_cfg = replace(editor_cfg, subtitles=sub_cfg)
        if args.no_end_card:
            editor_cfg = replace(editor_cfg, branding=replace(editor_cfg.branding, end_card_enabled=False))

        music_cfg = editor_cfg.music
        if args.music_mode == "off":
            music_cfg = replace(music_cfg, enabled=False)
        elif args.music_mode in {"auto_pool", "fixed"}:
            music_cfg = replace(music_cfg, enabled=True, selection_mode=args.music_mode)
        if args.music_volume_mode is not None:
            music_cfg = replace(music_cfg, volume_mode=args.music_volume_mode)
        if args.music_volume is not None:
            if not (0.0 <= args.music_volume <= 1.0):
                parser.error("--music-volume must be between 0.0 and 1.0")
            music_cfg = replace(music_cfg, manual_volume=float(args.music_volume))
        editor_cfg = replace(editor_cfg, music=music_cfg)

        linked_campaign = cfg.get_campaign(args.campaign) if args.campaign else None
        if args.campaign and linked_campaign is None:
            print(f"Campaign not found in config.json: {args.campaign}", file=sys.stderr)
            return 1

        drive_client = None
        if args.upload_drive:
            assert cfg.drive is not None
            drive_client = GoogleDriveClient.from_config(cfg.drive)
        elif (
            editor_cfg.music.enabled
            and editor_cfg.music.source in {"drive", "local_or_drive"}
            and cfg.drive is not None
        ):
            try:
                drive_client = GoogleDriveClient.from_config(
                    cfg.drive, allow_interactive_oauth=False
                )
            except Exception:
                drive_client = None

        from clipforge.editor.pipeline import edit_clip

        edited = edit_clip(
            clip_path=args.clip_path,
            editor_cfg=editor_cfg,
            metadata_path=args.metadata,
            drive_client=drive_client,
            upload_to_drive=args.upload_drive,
            campaign=linked_campaign,
            channels=cfg.channels,
        )
        print(
            json.dumps(
                {
                    "clip_id": edited.clip_id,
                    "output_path": str(edited.output_path),
                    "metadata_path": str(edited.metadata_path),
                    "resolution": f"{edited.width}x{edited.height}",
                    "duration_seconds": edited.duration_seconds,
                    "facecam_detected": edited.facecam_detected,
                    "facecam_layout": edited.facecam_layout,
                    "subtitle_font": edited.subtitle_font,
                    "subtitle_animation": edited.subtitle_animation,
                    "subtitle_filter": edited.subtitle_filter,
                    "word_count": edited.word_count,
                    "end_card_applied": edited.end_card_applied,
                    "music_track": edited.music_track,
                    "music_volume_mode": edited.music_volume_mode,
                    "drive_video_file_id": edited.drive_video_file_id,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    if args.command == "upload-clip":
        assert cfg.uploader is not None and cfg.schedule is not None
        sidecar_data: dict = {}
        sidecar_candidate = args.metadata or args.clip_path.with_suffix(".json")
        if sidecar_candidate.is_file():
            try:
                loaded_sc = json.loads(sidecar_candidate.read_text(encoding="utf-8"))
                if isinstance(loaded_sc, dict):
                    sidecar_data = loaded_sc
            except Exception:
                sidecar_data = {}

        linked_campaign = resolve_campaign_for_clip(
            cfg.campaigns,
            sidecar=sidecar_data,
            explicit_campaign=args.campaign,
        )
        if args.campaign and linked_campaign is None:
            print(f"Campaign not found in config.json: {args.campaign}", file=sys.stderr)
            return 1

        meta = build_upload_metadata(
            video_path=args.clip_path,
            sidecar=sidecar_data or None,
            metadata_path=args.metadata,
            brand_name=cfg.brand_name,
            video_url=args.video_url,
            campaign=linked_campaign,
        )
        if args.single_platform:
            target_platforms = [args.single_platform]
        elif args.platforms:
            target_platforms = args.platforms
        else:
            target_platforms = list(cfg.schedule.platforms) + [
                cp.id for cp in cfg.custom_platforms if cp.enabled and cp.upload.enabled
            ]
            if linked_campaign is not None and linked_campaign.allowed_platforms:
                allowed = {p.lower() for p in linked_campaign.allowed_platforms}
                filtered = [p for p in target_platforms if p.lower() in allowed]
                if filtered:
                    target_platforms = filtered

        compliance_score: int | None = None
        if linked_campaign is not None:
            dur_val = sidecar_data.get("duration_seconds")
            if dur_val in (None, "") and args.clip_path.is_file():
                try:
                    from clipforge.editor.pipeline import probe_video_info

                    _, _, probed_dur, _ = probe_video_info(args.clip_path)
                    dur_val = probed_dur if probed_dur > 0 else None
                except Exception:
                    dur_val = None
            judge_meta: dict = {
                "clip_id": meta.clip_id,
                "title": meta.title,
                "description": meta.description,
                "tags": list(meta.tags),
                "platforms": list(target_platforms),
            }
            if dur_val not in (None, ""):
                judge_meta["duration_seconds"] = float(dur_val)
            transcript = str(sidecar_data.get("transcript") or sidecar_data.get("hook_title") or "")
            judgment = evaluate_clip_compliance(
                clip_metadata=judge_meta,
                transcript=transcript,
                campaign=linked_campaign,
                freellm_cfg=cfg.freellm,
                ai_cfg=cfg.ai,
                min_compliance_score=cfg.campaigns.min_compliance_score,
                target_platforms=target_platforms,
            )
            compliance_score = int(judgment["score"])
            if not judgment["passed"]:
                print(
                    json.dumps(
                        {
                            "blocked": True,
                            "clip_id": meta.clip_id,
                            "campaign_id": linked_campaign.id,
                            "campaign_name": linked_campaign.name,
                            "compliance": judgment,
                        },
                        indent=2,
                        ensure_ascii=False,
                    )
                )
                return 1

        results = upload_to_platforms(
            video_path=args.clip_path,
            metadata=meta,
            uploader_cfg=cfg.uploader,
            platforms=target_platforms,
            dry_run=args.dry_run,
            allow_interactive_oauth=True,
            custom_platforms=cfg.custom_platforms,
        )
        if linked_campaign is not None and not args.dry_run:
            for res in results:
                if res.success and res.remote_url:
                    append_campaign_submission(
                        submissions_file=cfg.campaigns.submissions_file,
                        clip_id=meta.clip_id,
                        campaign=linked_campaign,
                        platform=res.platform,
                        published_url=res.remote_url,
                        remote_id=res.remote_id,
                        compliance_score=compliance_score,
                        status="ready_to_submit",
                    )
        print(json.dumps([r.to_dict() for r in results], indent=2, ensure_ascii=False))
        return 0 if all(r.success for r in results) else 1

    if args.command == "direct-upload":
        assert cfg.drive is not None
        try:
            report = run_direct_upload(
                cfg=cfg,
                folder_override=args.folder,
                max_uploads_override=args.max_uploads,
                platforms_override=args.platforms,
                delete_after_upload_override=args.delete_after_upload,
                dry_run=args.dry_run,
            )
        except Exception as exc:
            _record_cli_activity(
                cfg=cfg,
                config_path=args.config,
                event_type="direct-upload",
                workflow="ClipForge Direct Upload",
                status="failure",
                summary=f"direct-upload crashed: {type(exc).__name__}: {exc}",
                dry_run=args.dry_run,
            )
            raise
        _record_cli_activity(
            cfg=cfg,
            config_path=args.config,
            event_type="direct-upload",
            workflow="ClipForge Direct Upload",
            status="success" if report.failed_count == 0 else "partial_failure",
            summary=(
                f"Direct upload folder={args.folder or 'CVideo'} processed={report.processed_count} "
                f"uploaded={report.uploaded_count} failed={report.failed_count}."
            ),
            dry_run=args.dry_run,
        )
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        return 0 if report.failed_count == 0 else 1

    if args.command == "schedule-plan":
        assert cfg.schedule is not None
        drive_client = None
        if args.source == "drive":
            assert cfg.drive is not None
            drive_client = GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False)
            if cfg.drive.state_folder_name:
                try:
                    DriveStateStore(drive_client, cfg.drive.state_folder_name).sync_down_to_paths(
                        {"scheduler_state": cfg.schedule.state_file}
                    )
                except Exception as exc:
                    logger.warning("Could not sync scheduler_state from Drive for schedule-plan: %s", exc)
            cclips = list_queued_clips_from_drive(drive_client, "Cclips")
            pclips = list_queued_clips_from_drive(drive_client, "Pclips")
        else:
            c_dir = args.cclips_dir or (cfg.editor.output_dir if cfg.editor else Path("temp/cclips"))
            p_dir = args.pclips_dir or (c_dir.parent / "pclips")
            cclips = list_queued_clips_from_local(c_dir, "Cclips")
            pclips = list_queued_clips_from_local(p_dir, "Pclips")

        tz = get_timezone(cfg.schedule.timezone)
        now_local = datetime.now(tz)
        sched_state = SchedulerState(cfg.schedule.state_file)
        _, fresh_today, backlog_today = sched_state.counts_for_date(now_local.date().isoformat())
        plan = plan_daily_uploads(
            cclips=cclips,
            pclips=pclips,
            schedule_cfg=cfg.schedule,
            fresh_uploaded_today=fresh_today,
            backlog_uploaded_today=backlog_today,
            now=now_local,
        )
        print(json.dumps(plan.to_dict(), indent=2, ensure_ascii=False))
        return 0

    if args.command == "schedule-slot":
        try:
            report = run_next_upload_slot(
                cfg=cfg,
                source=args.source,
                local_cclips_dir=args.cclips_dir,
                local_pclips_dir=args.pclips_dir,
                platforms=args.platforms,
                force_window=args.force_window,
                dry_run=args.dry_run,
            )
        except Exception as exc:
            _record_cli_activity(
                cfg=cfg,
                config_path=args.config,
                event_type="upload-scheduler",
                workflow="ClipForge Upload Scheduler",
                status="failure",
                summary=f"schedule-slot crashed: {type(exc).__name__}: {exc}",
                dry_run=args.dry_run,
            )
            raise
        _record_cli_activity(
            cfg=cfg,
            config_path=args.config,
            event_type="upload-scheduler",
            workflow="ClipForge Upload Scheduler",
            status="completed" if report.executed else "skipped",
            summary=(
                f"schedule-slot source={args.source} clip={report.clip_id or 'none'} "
                f"executed={report.executed} reason={report.reason}."
            ),
            dry_run=args.dry_run,
        )
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        if not args.dry_run and report.reason in {"all_platforms_failed", "partial_platform_failure"}:
            return 1
        return 0

    if args.command == "schedule-day":
        try:
            report = run_daily_upload_batch(
                cfg=cfg,
                source=args.source,
                local_cclips_dir=args.cclips_dir,
                local_pclips_dir=args.pclips_dir,
                platforms=args.platforms,
                force_window=args.force_window,
                wait_cadence=args.wait_cadence,
                dry_run=args.dry_run,
            )
        except Exception as exc:
            _record_cli_activity(
                cfg=cfg,
                config_path=args.config,
                event_type="upload-scheduler",
                workflow="ClipForge Upload Scheduler",
                status="failure",
                summary=f"schedule-day crashed: {type(exc).__name__}: {exc}",
                dry_run=args.dry_run,
            )
            raise
        _record_cli_activity(
            cfg=cfg,
            config_path=args.config,
            event_type="upload-scheduler",
            workflow="ClipForge Upload Scheduler",
            status="success",
            summary=f"schedule-day source={args.source} processed={len(report.slot_reports)} slots.",
            dry_run=args.dry_run,
        )
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        if not args.dry_run and any(
            sr.reason in {"all_platforms_failed", "partial_platform_failure"}
            for sr in report.slot_reports
        ):
            return 1
        return 0

    if args.command == "check-backlog":
        aged, alert_res = check_backlog_and_alert(
            cfg=cfg,
            source=args.source,
            local_pclips_dir=args.pclips_dir,
            dry_run=args.dry_run,
        )
        print(
            json.dumps(
                {
                    "aged_count": len(aged),
                    "aged_items": [a.to_dict() for a in aged],
                    "alert_result": alert_res.to_dict() if alert_res else None,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        if not args.dry_run and aged and (alert_res is None or not alert_res.sent):
            return 1
        return 0

    if args.command == "run-edit-window":
        report = run_edit_window(
            cfg=cfg,
            force_window=args.force_window,
            upload_drive=not args.local_only,
            dry_run=args.dry_run,
        )
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    if args.command == "stage1-ingest":
        wall_mins = (
            float(args.max_wall_minutes)
            if args.max_wall_minutes is not None
            else float(cfg.storage.soft_timeout_minutes if cfg.storage else 270.0)
        )
        try:
            report = run_stage1_ingest(
                cfg=cfg,
                force_window=args.force_window,
                upload_drive=not args.local_only,
                dry_run=args.dry_run,
                max_wall_minutes=wall_mins,
            )
        except Exception as exc:
            _record_cli_activity(
                cfg=cfg,
                config_path=args.config,
                event_type="stage1-ingest",
                workflow="ClipForge Daily Edit Window (5 AM)",
                status="failure",
                summary=f"stage1-ingest crashed: {type(exc).__name__}: {exc}",
                dry_run=args.dry_run,
            )
            raise
        _record_cli_activity(
            cfg=cfg,
            config_path=args.config,
            event_type="stage1-ingest",
            workflow="ClipForge Daily Edit Window (5 AM)",
            status=str(report.get("status") or "completed"),
            summary=(
                f"stage1-ingest clips={report.get('raw_clips_extracted', report.get('clips_extracted', 0))} "
                f"uploaded={report.get('uploaded_to_aclips', report.get('aclips_uploaded', 0))}."
            ),
            dry_run=args.dry_run,
        )
        print(json.dumps(report, indent=2, ensure_ascii=False))
        if not args.dry_run and report.get("upload_failures"):
            print(
                f"stage1-ingest finished with {len(report['upload_failures'])} upload failure(s).",
                file=sys.stderr,
                flush=True,
            )
            return 1
        return 0

    if args.command == "stage2-plan":
        try:
            report = stage2_plan(
                cfg=cfg,
                run_id=args.run_id,
                max_clips=args.max_clips,
                manifest_output=args.manifest,
                github_output_path=args.github_output,
                dry_run=args.dry_run,
            )
        except Exception as exc:
            _print_fatal_error(exc, context="stage2-plan")
            _record_cli_activity(
                cfg=cfg,
                config_path=args.config,
                event_type="stage2-edit",
                workflow="ClipForge Daily Edit Window (5 AM)",
                status="failure",
                summary=f"stage2-plan crashed: {type(exc).__name__}: {exc}",
                dry_run=args.dry_run,
            )
            raise
        print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
        return 0

    if args.command == "stage2-worker":
        try:
            report = stage2_worker(
                cfg=cfg,
                run_id=args.run_id,
                worker_index=args.worker_index,
                plan_file=args.plan_file,
                dry_run=args.dry_run,
            )
        except Exception as exc:
            _print_fatal_error(exc, context=f"stage2-worker w{args.worker_index}")
            _record_cli_activity(
                cfg=cfg,
                config_path=args.config,
                event_type="stage2-edit",
                workflow="ClipForge Daily Edit Window (5 AM)",
                status="failure",
                summary=f"stage2-worker w{args.worker_index} crashed: {type(exc).__name__}: {exc}",
                dry_run=args.dry_run,
            )
            raise
        print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
        if not args.dry_run and report.get("failed_clips"):
            print(
                f"stage2-worker {args.worker_index} finished with {len(report['failed_clips'])} failed clip(s).",
                file=sys.stderr,
                flush=True,
            )
            return 1
        return 0

    if args.command == "stage2-finalize":
        try:
            report = stage2_finalize(
                cfg=cfg,
                run_id=args.run_id,
                dry_run=args.dry_run,
                keep_plan=args.keep_plan,
            )
        except Exception as exc:
            _print_fatal_error(exc, context="stage2-finalize")
            _record_cli_activity(
                cfg=cfg,
                config_path=args.config,
                event_type="stage2-edit",
                workflow="ClipForge Daily Edit Window (5 AM)",
                status="failure",
                summary=f"stage2-finalize crashed: {type(exc).__name__}: {exc}",
                dry_run=args.dry_run,
            )
            raise
        _record_cli_activity(
            cfg=cfg,
            config_path=args.config,
            event_type="stage2-edit",
            workflow="ClipForge Daily Edit Window (5 AM)",
            status="success",
            summary=(
                f"stage2-finalize run_id={args.run_id} merged_deltas={report.get('deltas_merged', 0)} "
                f"new_clips={report.get('new_clip_entries', 0)}."
            ),
            dry_run=args.dry_run,
        )
        print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
        return 0

    if args.command == "analytics-sync" or (
        args.command == "analytics" and getattr(args, "analytics_action", None) == "sync"
    ):
        try:
            snapshot = collect_analytics_snapshot(
                cfg=cfg,
                date_range=args.date_range,
                dry_run=args.dry_run,
            )
        except Exception as exc:
            _record_cli_activity(
                cfg=cfg,
                config_path=args.config,
                event_type="analytics-sync",
                workflow="ClipForge Analytics Sync",
                status="failure",
                summary=f"analytics-sync crashed: {type(exc).__name__}: {exc}",
                dry_run=args.dry_run,
            )
            raise
        out_path: Path = args.output
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")

        saved_to_drive = False
        if getattr(args, "save_drive", False) and not args.dry_run and cfg.drive is not None:
            try:
                from clipforge.storage.state_store import DriveStateStore

                drive_client = GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False)
                DriveStateStore(drive_client).push_json("analytics_snapshot", snapshot)
                saved_to_drive = True
            except Exception as exc:
                logger.warning("Could not save analytics_snapshot.json to Drive _clipforge_state: %s", exc)

        _record_cli_activity(
            cfg=cfg,
            config_path=args.config,
            event_type="analytics-sync",
            workflow="ClipForge Analytics Sync",
            status="success",
            summary=(
                f"analytics-sync range={snapshot['date_range']} views={snapshot['total']['kpis']['views']['value']} "
                f"sources={','.join(snapshot.get('connected_sources') or []) or 'none'}."
            ),
            dry_run=args.dry_run,
        )

        print(
            json.dumps(
                {
                    "output": str(out_path),
                    "saved_to_drive": saved_to_drive,
                    "date_range": snapshot["date_range"],
                    "mode": snapshot.get("mode", snapshot["data_mode"]),
                    "data_mode": snapshot["data_mode"],
                    "updated_at": snapshot.get("updated_at", snapshot.get("generated_at")),
                    "total_views": snapshot["total"]["kpis"]["views"]["value"],
                    "connected_sources": snapshot["connected_sources"],
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    if args.command == "analytics-serve" or (
        args.command == "analytics" and getattr(args, "analytics_action", None) == "serve"
    ):
        serve_analytics_api(
            config_path=args.config,
            host=args.host,
            port=args.port,
            web_dist_dir=getattr(args, "web_dist", None),
            serve_web=not bool(getattr(args, "api_only", False)),
        )
        return 0

    if args.command == "campaigns-discover":
        base_filters = cfg.campaigns.filters
        eff_filters = CampaignDiscoveryFilters(
            min_cpm_usd=args.min_cpm if args.min_cpm is not None else base_filters.min_cpm_usd,
            min_remaining_budget_usd=(
                args.min_budget
                if args.min_budget is not None
                else base_filters.min_remaining_budget_usd
            ),
            allowed_platforms=(
                tuple(p.strip().lower() for p in args.platforms if p.strip())
                if args.platforms
                else base_filters.allowed_platforms
            ),
            open_only=False if args.include_closed else base_filters.open_only,
        )
        report = discover_campaigns_report(
            campaigns_cfg=cfg.campaigns,
            feed_override=args.feed,
            filters_override=eff_filters,
            dry_run=args.dry_run,
        )
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            camps = report["campaigns"]
            if not camps:
                print("No matching campaigns found.")
            for c in camps:
                plats = ",".join(c["platforms"])
                print(
                    f"[{c['marketplace'].upper()}] {c['title']} | "
                    f"score={c['opportunity_score']} | CPM=${c['cpm_usd']:.2f} | "
                    f"budget=${c['budget_remaining_usd']:,.0f} | platforms={plats} | {c['campaign_url']}"
                )
        return 0

    if args.command == "campaign-submissions":
        if args.mark_submitted:
            updated = update_submission_status(
                cfg.campaigns.submissions_file,
                submission_id=args.mark_submitted,
                status="submitted",
            )
            if updated is None:
                print(f"Submission ID not found: {args.mark_submitted}", file=sys.stderr)
                return 1
        elif args.mark_ready:
            updated = update_submission_status(
                cfg.campaigns.submissions_file,
                submission_id=args.mark_ready,
                status="ready_to_submit",
            )
            if updated is None:
                print(f"Submission ID not found: {args.mark_ready}", file=sys.stderr)
                return 1

        records = load_campaign_submissions(cfg.campaigns.submissions_file)
        if args.json:
            print(json.dumps(records, indent=2, ensure_ascii=False))
        else:
            if not records:
                print(f"No campaign submissions logged yet ({cfg.campaigns.submissions_file}).")
            for rec in records:
                print(
                    f"[{rec['status']}] {rec['campaign_name']} ({rec['platform']}) | "
                    f"clip={rec['clip_id']} | published={rec['published_url']} | "
                    f"submit_at={rec['submission_page_url']}"
                )
        return 0

    if args.command == "manual":
        from clipforge.manual import run_manual_clip

        try:
            report = run_manual_clip(
                cfg=cfg,
                url=args.url,
                max_clips=args.max_clips,
                min_duration=args.min_duration,
                max_duration=args.max_duration,
                config_override=args.config_override,
                no_music=bool(args.no_music),
                skip_dedup=bool(args.skip_dedup),
                upload_drive=bool(args.upload_drive),
                auto_upload=bool(args.auto_upload),
                output_dir=args.output_dir,
                whisper_model_name=args.whisper_model,
                privacy_status=args.privacy_status,
                cleanup_source=bool(args.cleanup_source),
            )
        except (ValueError, json.JSONDecodeError, FileNotFoundError) as exc:
            _record_cli_activity(
                cfg=cfg,
                config_path=args.config,
                event_type="manual-clip",
                workflow="ClipForge Manual Single-Video Clip",
                status="failure",
                summary=f"manual-clip failed: {type(exc).__name__}: {exc}",
            )
            print(f"Manual clip error: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:
            _record_cli_activity(
                cfg=cfg,
                config_path=args.config,
                event_type="manual-clip",
                workflow="ClipForge Manual Single-Video Clip",
                status="failure",
                summary=f"manual-clip crashed: {type(exc).__name__}: {exc}",
            )
            raise
        yt_ok = not (
            report.auto_upload
            and report.youtube_uploads
            and any(not u.get("success") for u in report.youtube_uploads)
        )
        _record_cli_activity(
            cfg=cfg,
            config_path=args.config,
            event_type="manual-clip",
            workflow="ClipForge Manual Single-Video Clip",
            status="success" if yt_ok else "partial_failure",
            summary=f"manual-clip edited={len(report.edited_clips)} upload_drive={bool(args.upload_drive)}.",
        )
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        if not yt_ok:
            return 1
        return 0

    if args.command == "heal-run":
        from clipforge.healer.agent import heal_failed_run

        try:
            report = heal_failed_run(
                cfg=cfg,
                repo=args.repo,
                run_id=args.run_id,
                mode_override=args.mode,
                repo_root=Path(args.config).resolve().parent,
            )
        except Exception as exc:
            print(json.dumps({"status": "error", "error": str(exc)}, indent=2), file=sys.stderr)
            return 1
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        if report.status in {
            "auto_pushed",
            "pr_opened",
            "dry_run_passed",
            "rerun_transient",
            "no_ai_configured",
            "disabled",
            "escalated_auth_error",
            "human_action_required",
            "loop_locked",
            "rollout_fallback_alert",
        }:
            return 0
        return 1

    print(f"Unhandled ClipForge CLI command: {args.command}", file=sys.stderr, flush=True)
    return 1


if __name__ == "__main__":
    try:
        exit_code = main()
    except SystemExit as exc:
        _flush_streams()
        raise exc
    except Exception as exc:
        _print_fatal_error(exc)
        _flush_streams()
        raise SystemExit(1)
    _flush_streams()
    raise SystemExit(exit_code)
