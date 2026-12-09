"""ClipForge CLI entrypoint (Phase 1-4: ingest, moments, edit-clip, upload-clip, scheduler)."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import asdict, replace
from pathlib import Path

from clipforge.analytics import collect_analytics_snapshot, serve_analytics_api
from clipforge.config import DEFAULT_CONFIG_PATH, load_config
from clipforge.editor import edit_clip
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
    check_backlog_and_alert,
    list_queued_clips_from_drive,
    list_queued_clips_from_local,
    plan_daily_uploads,
    run_daily_upload_batch,
    run_edit_window,
    run_next_upload_slot,
)
from clipforge.storage import GoogleDriveClient
from clipforge.uploader import build_upload_metadata, upload_to_platforms


def _configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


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
        "--upload-drive",
        action="store_true",
        help="Upload extracted clips and metadata JSON to Drive Aclips/",
    )

    subparsers.add_parser("drive-init", help="Ensure Aclips/, Cclips/, Pclips/ exist on Google Drive")

    drive_list_parser = subparsers.add_parser("drive-list", help="List files in a Drive stage folder")
    drive_list_parser.add_argument(
        "--folder",
        type=str,
        default="Aclips",
        help="Stage folder (Aclips, Cclips, Pclips) or folder ID",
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
    edit_parser.add_argument("--no-end-card", action="store_true", help="Disable ClipForge end card")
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
        help="Target platforms (default: config schedule.platforms)",
    )
    upload_parser.add_argument("--video-url", type=str, default=None, help="Public video URL for Instagram Reels")
    upload_parser.add_argument("--dry-run", action="store_true", help="Validate and simulate uploads without API calls")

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

    # Phase 6 commands (Analytics)
    analytics_sync_parser = subparsers.add_parser(
        "analytics-sync",
        help="Fetch YouTube, Instagram, and Facebook analytics into a unified analytics.json snapshot",
    )
    analytics_sync_parser.add_argument(
        "--range",
        dest="date_range",
        choices=["24h", "7d", "28d", "90d", "365d", "since_published"],
        default="28d",
        help="Reporting window (default: 28d)",
    )
    analytics_sync_parser.add_argument(
        "--output",
        type=Path,
        default=Path("temp/analytics.json"),
        help="Output JSON file path (default: temp/analytics.json)",
    )
    analytics_sync_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate offline demo snapshot from config.json without external API calls",
    )

    analytics_serve_parser = subparsers.add_parser(
        "analytics-serve",
        help="Run lightweight local HTTP API server for live web Analytics syncing",
    )
    analytics_serve_parser.add_argument("--host", type=str, default="127.0.0.1")
    analytics_serve_parser.add_argument("--port", type=int, default=8765)

    args = parser.parse_args(argv)
    _configure_logging(args.verbose)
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
            )
        else:
            videos = scan_channels_sequentially(
                channels=cfg.channels,
                scanner_config=scanner_cfg,
                cookies_file=cfg.download.cookies_file,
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

        drive_client = GoogleDriveClient.from_config(cfg.drive) if args.upload_drive else None
        clips = extract_best_moments(
            chunk_path=args.chunk_path,
            moments_cfg=moments_cfg,
            freellm_cfg=cfg.freellm,
            channel_name=ch_name,
            channel_id=ch_id,
            video_id=args.video_id,
            video_title=args.video_title,
            drive_client=drive_client,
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
        folders = drive.ensure_stage_folders()
        print(json.dumps(folders, indent=2))
        return 0

    if args.command == "drive-list":
        assert cfg.drive is not None
        drive = GoogleDriveClient.from_config(cfg.drive)
        files = drive.list_files(args.folder)
        print(json.dumps([asdict(f) for f in files], indent=2))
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

        drive_client = None
        if args.upload_drive:
            assert cfg.drive is not None
            drive_client = GoogleDriveClient.from_config(cfg.drive)

        edited = edit_clip(
            clip_path=args.clip_path,
            editor_cfg=editor_cfg,
            metadata_path=args.metadata,
            drive_client=drive_client,
            upload_to_drive=args.upload_drive,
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
                    "drive_video_file_id": edited.drive_video_file_id,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    if args.command == "upload-clip":
        assert cfg.uploader is not None and cfg.schedule is not None
        meta = build_upload_metadata(
            video_path=args.clip_path,
            metadata_path=args.metadata,
            brand_name=cfg.brand_name,
            video_url=args.video_url,
        )
        target_platforms = args.platforms or cfg.schedule.platforms
        results = upload_to_platforms(
            video_path=args.clip_path,
            metadata=meta,
            uploader_cfg=cfg.uploader,
            platforms=target_platforms,
            dry_run=args.dry_run,
            allow_interactive_oauth=True,
        )
        print(json.dumps([r.to_dict() for r in results], indent=2, ensure_ascii=False))
        return 0 if all(r.success for r in results) else 1

    if args.command == "schedule-plan":
        assert cfg.schedule is not None
        if args.source == "drive":
            assert cfg.drive is not None
            drive_client = GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False)
            cclips = list_queued_clips_from_drive(drive_client, "Cclips")
            pclips = list_queued_clips_from_drive(drive_client, "Pclips")
        else:
            c_dir = args.cclips_dir or (cfg.editor.output_dir if cfg.editor else Path("temp/cclips"))
            p_dir = args.pclips_dir or (c_dir.parent / "pclips")
            cclips = list_queued_clips_from_local(c_dir, "Cclips")
            pclips = list_queued_clips_from_local(p_dir, "Pclips")

        plan = plan_daily_uploads(cclips=cclips, pclips=pclips, schedule_cfg=cfg.schedule)
        print(json.dumps(plan.to_dict(), indent=2, ensure_ascii=False))
        return 0

    if args.command == "schedule-slot":
        report = run_next_upload_slot(
            cfg=cfg,
            source=args.source,
            local_cclips_dir=args.cclips_dir,
            local_pclips_dir=args.pclips_dir,
            platforms=args.platforms,
            force_window=args.force_window,
            dry_run=args.dry_run,
        )
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        return 0

    if args.command == "schedule-day":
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
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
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

    if args.command == "analytics-sync":
        snapshot = collect_analytics_snapshot(
            cfg=cfg,
            date_range=args.date_range,
            dry_run=args.dry_run,
        )
        out_path: Path = args.output
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
        print(
            json.dumps(
                {
                    "output": str(out_path),
                    "date_range": snapshot["date_range"],
                    "data_mode": snapshot["data_mode"],
                    "total_views": snapshot["total"]["kpis"]["views"]["value"],
                    "connected_sources": snapshot["connected_sources"],
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    if args.command == "analytics-serve":
        serve_analytics_api(config_path=args.config, host=args.host, port=args.port)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
