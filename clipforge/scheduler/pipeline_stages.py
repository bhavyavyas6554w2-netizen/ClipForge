"""Zero-Runner-Storage 3-stage pipeline orchestration (Stage 1 ingest, Stage 2 matrix DAG)."""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import time
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from clipforge.campaigns import CampaignBrief, resolve_campaign_for_clip
from clipforge.config import AppConfig, ChannelConfig
from clipforge.scanner import (
    ClipHistoryEntry,
    DownloadPlanDecision,
    ExtractedClip,
    IngestionStateStore,
    IngestionVideoState,
    ScannedVideo,
    YouTubeDownloadError,
    download_video,
    download_video_section,
    extract_best_moments,
    extract_youtube_metadata_resilient,
    get_video_duration,
    load_extraction_dedup_history,
    plan_video_download_strategy,
    scan_channel,
    scan_channels_sequentially,
    select_top_clips_from_drive,
    split_into_chunks,
)
from clipforge.scheduler.manager import get_timezone, is_after_start_time
from clipforge.security import ensure_within_dir, redact_secrets, sanitize_filename_component
from clipforge.storage.gdrive import DriveQuotaInfo, GoogleDriveClient
from clipforge.storage.quota import QuotaEvaluation, StorageQuotaGuard
from clipforge.storage.state_store import DriveStateStore

logger = logging.getLogger(__name__)

# Resolved lazily so CLI startup and Stage 1 never import OpenCV/MediaPipe eagerly.
edit_clip: Any = None
preassign_music_tracks: Any = None


def _get_edit_clip() -> Any:
    if edit_clip is not None:
        return edit_clip
    from clipforge.editor.pipeline import edit_clip as real_edit_clip

    return real_edit_clip


def _get_preassign_music_tracks() -> Any:
    if preassign_music_tracks is not None:
        return preassign_music_tracks
    from clipforge.editor.music import preassign_music_tracks as real_preassign

    return real_preassign


@dataclass(frozen=True)
class _IngestCandidate:
    video_id: str
    url: str
    channel_id: str
    channel_name: str
    platform: str
    title: str
    duration_seconds: float | None
    campaign: CampaignBrief | None = None
    resumed: bool = False


def _find_campaign_by_id(cfg: AppConfig, campaign_id: str) -> CampaignBrief | None:
    if not campaign_id or not cfg.campaigns or not cfg.campaigns.enabled:
        return None
    for camp in cfg.campaigns.active_campaigns:
        if camp.id == campaign_id:
            return camp
    return None


def _resolve_effective_campaign(cfg: AppConfig, campaign: CampaignBrief | None) -> CampaignBrief | None:
    if (
        campaign is not None
        and cfg.editor is not None
        and cfg.editor.branding.enabled
        and cfg.editor.branding.end_card_enabled
        and cfg.editor.branding.end_card_seconds > 0
    ):
        adjusted_max = campaign.max_seconds - float(cfg.editor.branding.end_card_seconds)
        if adjusted_max >= campaign.min_seconds:
            return replace(campaign, max_seconds=adjusted_max)
    return campaign


def _discover_stage1_videos(cfg: AppConfig) -> tuple[list[ScannedVideo], dict[str, CampaignBrief]]:
    videos = scan_channels_sequentially(
        channels=cfg.channels,
        scanner_config=cfg.scanner,
        cookies_file=cfg.download.cookies_file,
        download_config=cfg.download,
    )
    video_campaign_map: dict[str, CampaignBrief] = {}
    if cfg.campaigns and cfg.campaigns.enabled:
        channel_url_to_ids: dict[str, set[str]] = {}
        for ch in cfg.channels:
            if not ch.enabled:
                continue
            keys: list[str] = []
            if ch.source_url:
                keys.append(ch.source_url.strip().rstrip("/").lower())
            if ch.handle:
                handle_clean = ch.handle.strip().lstrip("@").lower()
                if handle_clean:
                    keys.append(f"https://www.youtube.com/@{handle_clean}")
                    keys.append(f"https://youtube.com/@{handle_clean}")
            if ch.channel_id:
                keys.append(f"https://www.youtube.com/channel/{ch.channel_id.strip().lower()}")
            for k in keys:
                if k:
                    channel_url_to_ids.setdefault(k, set()).add(ch.channel_id)

        known_urls = {
            (ch.source_url or "").strip().lower()
            for ch in cfg.channels
            if ch.enabled and ch.source_url
        }
        seen_video_ids = {v.video_id for v in videos}
        for v in videos:
            matched = resolve_campaign_for_clip(
                cfg.campaigns,
                sidecar={"source_url": v.url, "channel_id": v.channel_id, "video_id": v.video_id},
            )
            if matched is not None:
                video_campaign_map[v.video_id] = matched

        for camp in cfg.campaigns.active_campaigns:
            if not camp.enabled:
                continue
            for src_url in camp.source_urls:
                clean_src = src_url.strip()
                norm_src = clean_src.rstrip("/").lower()
                matched_channel_ids = channel_url_to_ids.get(norm_src, set())
                if matched_channel_ids:
                    for v in videos:
                        if v.channel_id in matched_channel_ids:
                            video_campaign_map.setdefault(v.video_id, camp)
                if not clean_src or clean_src.lower() in known_urls:
                    continue
                known_urls.add(clean_src.lower())
                is_direct_video = any(
                    tok in clean_src.lower()
                    for tok in ("watch?", "youtu.be/", "/shorts/", "/videos/", "/video/")
                )
                camp_scanner_cfg = (
                    replace(cfg.scanner, lookback_hours=max(cfg.scanner.lookback_hours, 24 * 365))
                    if is_direct_video
                    else cfg.scanner
                )
                src_channel = ChannelConfig(
                    name=camp.name,
                    channel_id=camp.id,
                    enabled=True,
                    platform="custom",
                    source_url=clean_src,
                )
                try:
                    camp_videos = scan_channel(
                        channel=src_channel,
                        scanner_config=camp_scanner_cfg,
                        cookies_file=cfg.download.cookies_file,
                        download_config=cfg.download,
                    )
                except Exception as exc:
                    logger.warning(
                        "Failed scanning campaign '%s' source '%s': %s",
                        camp.name,
                        clean_src,
                        exc,
                    )
                    continue
                for cv in camp_videos:
                    video_campaign_map.setdefault(cv.video_id, camp)
                    if cv.video_id not in seen_video_ids:
                        seen_video_ids.add(cv.video_id)
                        videos.append(cv)
    return videos, video_campaign_map


def _probe_video_metadata_for_planning(
    cand: _IngestCandidate,
    cfg: AppConfig,
) -> dict[str, Any]:
    """Fetch yt-dlp metadata when available; fall back gracefully to known duration."""
    if cand.duration_seconds is not None and cand.duration_seconds > 0:
        fallback_info: dict[str, Any] = {"id": cand.video_id, "duration": float(cand.duration_seconds)}
    else:
        fallback_info = {"id": cand.video_id}
    try:
        info = extract_youtube_metadata_resilient(
            cand.url,
            download_config=cfg.download,
            cookies_file=cfg.download.cookies_file,
        )
        if isinstance(info, dict):
            if info.get("duration") in (None, "") and cand.duration_seconds:
                info = dict(info)
                info["duration"] = float(cand.duration_seconds)
            return info
    except Exception as exc:
        logger.debug("Metadata probe unavailable for %s (%s); using fallback info.", cand.video_id, exc)
    return fallback_info


def _download_full_with_lang_fallback(
    url: str,
    cfg: AppConfig,
    channel_id: str,
    max_height: int | None,
) -> Path:
    try:
        return download_video(
            url=url,
            download_config=cfg.download,
            channel_id=channel_id,
            scanner_config=cfg.scanner,
            max_height=max_height,
        )
    except YouTubeDownloadError as exc:
        if cfg.scanner.english_only and "NO MATCHING VIDEO/AUDIO FORMATS" in str(exc):
            logger.info("Retrying full download without English-only filter for %s.", url)
            return download_video(
                url=url,
                download_config=cfg.download,
                channel_id=channel_id,
                scanner_config=replace(cfg.scanner, english_only=False),
                max_height=max_height,
            )
        raise


def _download_section_with_lang_fallback(
    url: str,
    cfg: AppConfig,
    *,
    start_seconds: float,
    end_seconds: float,
    channel_id: str,
    part_index: int,
    max_height: int | None,
) -> Any:
    try:
        return download_video_section(
            url=url,
            download_config=cfg.download,
            start_seconds=start_seconds,
            end_seconds=end_seconds,
            channel_id=channel_id,
            part_index=part_index,
            max_height=max_height,
            scanner_config=cfg.scanner,
        )
    except YouTubeDownloadError as exc:
        if cfg.scanner.english_only and "NO MATCHING VIDEO/AUDIO FORMATS" in str(exc):
            logger.info("Retrying section download without English-only filter for %s.", url)
            return download_video_section(
                url=url,
                download_config=cfg.download,
                start_seconds=start_seconds,
                end_seconds=end_seconds,
                channel_id=channel_id,
                part_index=part_index,
                max_height=max_height,
                scanner_config=replace(cfg.scanner, english_only=False),
            )
        raise


def _clean_github_output_scalar(value: Any) -> str:
    """Format a scalar for $GITHUB_OUTPUT without brackets/braces/newlines (immune to JSON secret scrubbing)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str("" if value is None else value)
    return text.translate(str.maketrans("", "", "\r\n{}[]"))


def _append_github_outputs(output_path: Path, values: dict[str, Any]) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for k, v in values.items():
        if isinstance(v, (dict, list)):
            lines.append(f"{k}={json.dumps(v)}")
        elif isinstance(v, bool):
            lines.append(f"{k}={'true' if v else 'false'}")
        else:
            lines.append(f"{k}={v}")
    with output_path.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def run_stage1_ingest(
    cfg: AppConfig,
    *,
    now: datetime | None = None,
    force_window: bool = False,
    upload_drive: bool = True,
    dry_run: bool = False,
    drive_client: GoogleDriveClient | None = None,
    max_wall_minutes: float = 270.0,
    groq_api_key: str | None = None,
    whisper_model: Any | None = None,
) -> dict[str, Any]:
    """Stage 1: resumable full-video / 1.5h-part ingest -> instant 1-by-1 Aclips upload -> runner cleanup."""
    assert cfg.schedule is not None and cfg.moments is not None and cfg.drive is not None and cfg.editor is not None
    tz = get_timezone(cfg.schedule.timezone)
    now_local = now.astimezone(tz) if now else datetime.now(tz)

    if not force_window and not is_after_start_time(now_local, cfg.schedule.edit_start_time):
        return {
            "executed": False,
            "reason": f"Before edit window start ({cfg.schedule.edit_start_time} {cfg.schedule.timezone}).",
            "date": now_local.date().isoformat(),
        }

    if cfg.direct_upload.enabled and cfg.direct_upload.skip_clipping_pipeline:
        logger.info(
            "Direct-Upload Only mode active (direct_upload.enabled=true, "
            "skip_clipping_pipeline=true); skipping stage1-ingest cleanly."
        )
        return {
            "executed": False,
            "skipped": True,
            "reason": "Direct-upload-only mode enabled (direct_upload.skip_clipping_pipeline=true).",
            "date": now_local.date().isoformat(),
            "videos_found": 0,
            "raw_clips_extracted": 0,
            "uploaded_to_aclips": 0,
        }

    client = drive_client or (
        GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False) if upload_drive else None
    )
    state_store = (
        DriveStateStore(client, cfg.drive.state_folder_name)
        if (upload_drive and client is not None)
        else None
    )

    clip_history_path = Path(cfg.moments.clip_history_file or Path("temp/clip_history.json"))
    ingestion_state_path = clip_history_path.parent / "ingestion_state.json"

    if state_store is not None and not dry_run:
        state_store.sync_down_to_paths(
            {
                "clip_history": clip_history_path,
                "ingestion_state": ingestion_state_path,
            }
        )

    ingestion = IngestionStateStore(ingestion_state_path)
    ingestion.prune_old_completed(max_age_days=14)

    guard = StorageQuotaGuard(cfg.storage)
    if upload_drive and client is not None:
        quota_eval = guard.inspect_drive(client, include_aclips=True)
    else:
        local_quota = DriveQuotaInfo(
            limit_bytes=None,
            usage_bytes=0,
            usage_in_drive_bytes=0,
            usage_in_trash_bytes=0,
            free_bytes=None,
            is_unlimited=True,
        )
        quota_eval = guard.evaluate(local_quota)

    videos, video_campaign_map = _discover_stage1_videos(cfg)

    # Queue resumable videos FIRST (even if older than lookback_hours=24), then new discoveries.
    queue: list[_IngestCandidate] = []
    seen_ids: set[str] = set()

    for st in ingestion.resumable_videos():
        if ingestion.is_completed(st.video_id):
            continue
        camp = _find_campaign_by_id(cfg, st.campaign_id) or resolve_campaign_for_clip(
            cfg.campaigns,
            sidecar={"source_url": st.url, "channel_id": st.channel_id, "video_id": st.video_id},
        )
        queue.append(
            _IngestCandidate(
                video_id=st.video_id,
                url=st.url,
                channel_id=st.channel_id,
                channel_name=st.channel_name,
                platform=st.platform,
                title=st.title,
                duration_seconds=st.total_duration_sec,
                campaign=camp,
                resumed=True,
            )
        )
        seen_ids.add(st.video_id)

    for v in videos:
        if v.video_id in seen_ids or ingestion.is_completed(v.video_id):
            continue
        queue.append(
            _IngestCandidate(
                video_id=v.video_id,
                url=v.url,
                channel_id=v.channel_id,
                channel_name=v.channel_name,
                platform=v.platform,
                title=v.title,
                duration_seconds=v.duration_seconds,
                campaign=video_campaign_map.get(v.video_id),
                resumed=False,
            )
        )
        seen_ids.add(v.video_id)

    if dry_run:
        return {
            "executed": True,
            "dry_run": True,
            "date": now_local.date().isoformat(),
            "storage_mode": quota_eval.mode,
            "quota": quota_eval.to_dict(),
            "videos_found": len(videos),
            "resumable_videos": sum(1 for q in queue if q.resumed),
            "queued_videos": [
                {
                    "video_id": q.video_id,
                    "channel": q.channel_name,
                    "title": q.title,
                    "resumed": q.resumed,
                }
                for q in queue
            ],
        }

    if not quota_eval.can_ingest_more:
        for q in queue:
            ingestion.upsert_discovered(
                video_id=q.video_id,
                url=q.url,
                channel_id=q.channel_id,
                channel_name=q.channel_name,
                platform=q.platform,
                title=q.title,
                total_duration_sec=q.duration_seconds,
                part_duration_sec=cfg.download.section_duration_seconds,
                campaign_id=q.campaign.id if q.campaign else "",
                now=now_local.astimezone(timezone.utc),
            )
            ingestion.mark_paused(
                q.video_id,
                status="paused_quota_cap",
                reason=quota_eval.pause_reason or "Storage quota or rolling Aclips cap reached.",
                now=now_local.astimezone(timezone.utc),
            )
        if state_store is not None:
            state_store.push_from_path("ingestion_state", ingestion_state_path)
        return {
            "executed": True,
            "dry_run": False,
            "date": now_local.date().isoformat(),
            "storage_mode": quota_eval.mode,
            "quota": quota_eval.to_dict(),
            "paused_reason": quota_eval.pause_reason,
            "videos_found": len(videos),
            "resumed_count": sum(1 for q in queue if q.resumed),
            "raw_clips_extracted": 0,
            "uploaded_to_aclips": 0,
        }

    stage_root = Path(cfg.moments.clips_dir).parent
    known_history: list[ClipHistoryEntry] = (
        load_extraction_dedup_history(
            history_file=clip_history_path,
            local_stage_dirs=[
                cfg.moments.clips_dir,
                stage_root / "aclips",
                stage_root / "cclips",
                stage_root / "pclips",
                stage_root / "uploaded",
            ],
            drive_client=client,
        )
        if cfg.moments.deduplicate_clips
        else []
    )

    run_started = time.monotonic()
    wall_budget_secs = max(60.0, float(max_wall_minutes) * 60.0)
    pending_aclips_count = quota_eval.pending_aclips_count
    aclips_cap = quota_eval.aclips_cap
    extracted_count = 0
    uploaded_count = 0
    upload_failures: list[dict[str, str]] = []
    paused_videos: list[dict[str, str]] = []
    completed_video_ids: list[str] = []

    def _sync_state() -> None:
        ingestion.save()
        if state_store is None:
            return
        if clip_history_path.is_file():
            try:
                state_store.push_from_path("clip_history", clip_history_path)
            except Exception as exc:
                logger.warning(
                    "Failed syncing clip_history.json checkpoint to Drive: %s",
                    redact_secrets(str(exc)),
                )
        try:
            state_store.push_from_path("ingestion_state", ingestion_state_path)
        except Exception as exc:
            logger.warning(
                "Failed syncing ingestion_state.json checkpoint to Drive: %s",
                redact_secrets(str(exc)),
            )

    def _process_single_chunk(
        chunk_path: Path,
        *,
        cand: _IngestCandidate,
        eff_campaign: CampaignBrief | None,
        offset_seconds: float,
    ) -> list[ExtractedClip]:
        nonlocal pending_aclips_count, extracted_count, uploaded_count

        def _on_clip(clip: ExtractedClip) -> bool:
            nonlocal pending_aclips_count, uploaded_count
            uploaded_ok = True
            if upload_drive and client is not None:
                try:
                    client.upload_clip_with_metadata(clip, folder="Aclips")
                    uploaded_count += 1
                    pending_aclips_count += 1
                except Exception as exc:
                    uploaded_ok = False
                    safe_err = redact_secrets(str(exc))
                    logger.error(
                        "Failed uploading clip %s to Drive Aclips/ after retries (%s); "
                        "persisting ingestion_state.json checkpoint.",
                        clip.clip_id,
                        safe_err,
                    )
                    upload_failures.append(
                        {
                            "clip_id": clip.clip_id,
                            "video_id": cand.video_id,
                            "error": safe_err,
                        }
                    )
                    ingestion.save()
                    if state_store is not None:
                        try:
                            state_store.push_from_path("ingestion_state", ingestion_state_path)
                        except Exception as sync_exc:
                            logger.warning(
                                "Checkpoint upload to Drive failed after clip error (%s); "
                                "local ingestion_state.json preserved.",
                                redact_secrets(str(sync_exc)),
                            )
                if uploaded_ok:
                    clip.clip_path.unlink(missing_ok=True)
                    clip.metadata_path.unlink(missing_ok=True)
            if uploaded_ok:
                known_history.append(
                    ClipHistoryEntry(
                        video_id=cand.video_id,
                        start_sec=clip.start_sec if clip.start_sec is not None else (offset_seconds + clip.start_seconds),
                        end_sec=clip.end_sec if clip.end_sec is not None else (offset_seconds + clip.end_seconds),
                        clip_name=clip.clip_id,
                        created_at=clip.created_at,
                        stage="aclips",
                    )
                )
            return uploaded_ok

        clips = extract_best_moments(
            chunk_path=chunk_path,
            moments_cfg=cfg.moments,
            freellm_cfg=cfg.freellm,
            ai_cfg=cfg.ai,
            channel_name=cand.channel_name,
            channel_id=cand.channel_id,
            video_id=cand.video_id,
            video_title=cand.title,
            source_url=cand.url,
            chunk_offset_seconds=offset_seconds,
            drive_client=client,
            campaign=eff_campaign,
            preloaded_history=known_history,
            on_clip_extracted=_on_clip,
            groq_api_key=groq_api_key,
            whisper_model=whisper_model,
        )
        extracted_count += len(clips)
        return clips

    for cand in queue:
        if (time.monotonic() - run_started) >= wall_budget_secs:
            ingestion.upsert_discovered(
                video_id=cand.video_id,
                url=cand.url,
                channel_id=cand.channel_id,
                channel_name=cand.channel_name,
                platform=cand.platform,
                title=cand.title,
                total_duration_sec=cand.duration_seconds,
                part_duration_sec=cfg.download.section_duration_seconds,
                campaign_id=cand.campaign.id if cand.campaign else "",
            )
            ingestion.mark_paused(
                cand.video_id,
                status="paused_timeout",
                reason=f"Soft wall-clock guard ({max_wall_minutes:.0f}m) reached before video start.",
            )
            paused_videos.append({"video_id": cand.video_id, "reason": "paused_timeout"})
            break

        if quota_eval.mode == "lite_15gb" and pending_aclips_count >= aclips_cap:
            ingestion.upsert_discovered(
                video_id=cand.video_id,
                url=cand.url,
                channel_id=cand.channel_id,
                channel_name=cand.channel_name,
                platform=cand.platform,
                title=cand.title,
                total_duration_sec=cand.duration_seconds,
                part_duration_sec=cfg.download.section_duration_seconds,
                campaign_id=cand.campaign.id if cand.campaign else "",
            )
            ingestion.mark_paused(
                cand.video_id,
                status="paused_quota_cap",
                reason=f"Rolling lite_15gb Aclips cap ({pending_aclips_count}/{aclips_cap}) reached.",
            )
            paused_videos.append({"video_id": cand.video_id, "reason": "paused_quota_cap"})
            break

        info = _probe_video_metadata_for_planning(cand, cfg)
        plan: DownloadPlanDecision = plan_video_download_strategy(
            info,
            cfg.download,
            cfg.download.output_dir,
            storage_mode=quota_eval.mode,
        )
        eff_campaign = _resolve_effective_campaign(cfg, cand.campaign)
        st = ingestion.upsert_discovered(
            video_id=cand.video_id,
            url=cand.url,
            channel_id=cand.channel_id,
            channel_name=cand.channel_name,
            platform=cand.platform,
            title=cand.title or str(info.get("title") or ""),
            total_duration_sec=plan.duration_seconds or cand.duration_seconds,
            part_duration_sec=plan.section_duration_seconds,
            campaign_id=cand.campaign.id if cand.campaign else "",
        )

        overlap_secs = max(0.0, float(cfg.moments.section_overlap_seconds))

        if plan.use_sections:
            start_sec = float(st.next_start_sec)
            part_idx = int(st.next_part_index)
            total_dur = st.total_duration_sec or plan.duration_seconds
            finished_video = False

            while True:
                if total_dur is not None and start_sec >= max(0.0, total_dur - 2.0):
                    finished_video = True
                    break

                if (time.monotonic() - run_started) >= wall_budget_secs:
                    ingestion.mark_paused(
                        cand.video_id,
                        status="paused_timeout",
                        reason=f"Soft wall-clock guard ({max_wall_minutes:.0f}m) reached at {start_sec:.0f}s.",
                    )
                    paused_videos.append({"video_id": cand.video_id, "reason": "paused_timeout"})
                    break

                if quota_eval.mode == "lite_15gb" and pending_aclips_count >= aclips_cap:
                    ingestion.mark_paused(
                        cand.video_id,
                        status="paused_quota_cap",
                        reason=(
                            f"Rolling lite_15gb Aclips cap ({pending_aclips_count}/{aclips_cap}) "
                            f"reached at {start_sec:.0f}s."
                        ),
                    )
                    paused_videos.append({"video_id": cand.video_id, "reason": "paused_quota_cap"})
                    break

                part_len = float(plan.section_duration_seconds)
                end_sec = min(total_dur, start_sec + part_len) if total_dur else (start_sec + part_len)
                if end_sec <= start_sec + 1.0:
                    finished_video = True
                    break

                sec_res = _download_section_with_lang_fallback(
                    cand.url,
                    cfg,
                    start_seconds=start_sec,
                    end_seconds=end_sec,
                    channel_id=cand.channel_id,
                    part_index=part_idx,
                    max_height=plan.max_height,
                )

                if sec_res.ignored_sections:
                    # Extractor ignored --download-sections and fetched full video; chunk cleanly and cleanup.
                    try:
                        chunk_res = split_into_chunks(
                            video_path=sec_res.file_path,
                            chunks_dir=cfg.download.chunks_dir,
                            chunk_duration_seconds=cfg.download.chunk_duration_seconds,
                        )
                        running_offset = 0.0
                        resume_sec = float(st.next_start_sec) if st is not None else 0.0
                        all_chunks_ok = True
                        try:
                            for idx_chunk, chunk_path in enumerate(chunk_res.chunks):
                                try:
                                    part_dur = get_video_duration(chunk_path)
                                except Exception:
                                    part_dur = float(cfg.download.chunk_duration_seconds)
                                chunk_end = running_offset + part_dur
                                try:
                                    if chunk_end > resume_sec + 1.0:
                                        failures_before = len(upload_failures)
                                        _process_single_chunk(
                                            chunk_path,
                                            cand=cand,
                                            eff_campaign=eff_campaign,
                                            offset_seconds=running_offset,
                                        )
                                        if len(upload_failures) == failures_before:
                                            ingestion.mark_part_completed(
                                                cand.video_id,
                                                part_index=idx_chunk,
                                                next_start_sec=chunk_end,
                                                total_duration_sec=total_dur,
                                            )
                                            _sync_state()
                                        else:
                                            all_chunks_ok = False
                                finally:
                                    running_offset = chunk_end
                                    if upload_drive:
                                        chunk_path.unlink(missing_ok=True)
                        finally:
                            if upload_drive:
                                for cp in chunk_res.chunks:
                                    cp.unlink(missing_ok=True)
                        finished_video = all_chunks_ok
                    finally:
                        sec_res.file_path.unlink(missing_ok=True)
                    break

                try:
                    _process_single_chunk(
                        sec_res.file_path,
                        cand=cand,
                        eff_campaign=eff_campaign,
                        offset_seconds=start_sec,
                    )
                finally:
                    sec_res.file_path.unlink(missing_ok=True)

                reached_eof = (
                    (total_dur is not None and end_sec >= total_dur - 1.0)
                    or (
                        total_dur is None
                        and sec_res.actual_duration_sec > 0
                        and sec_res.actual_duration_sec < (end_sec - start_sec) * 0.6
                    )
                )
                if reached_eof:
                    finished_video = True
                    break

                next_start = max(start_sec + 60.0, end_sec - overlap_secs)
                ingestion.mark_part_completed(
                    cand.video_id,
                    part_index=part_idx,
                    next_start_sec=next_start,
                    total_duration_sec=total_dur,
                )
                _sync_state()
                start_sec = next_start
                part_idx += 1

            if finished_video:
                ingestion.mark_completed(cand.video_id)
                completed_video_ids.append(cand.video_id)
                _sync_state()
            elif paused_videos:
                # Stop processing more videos when paused due to timeout or quota cap
                _sync_state()
                if paused_videos[-1]["reason"] in {"paused_timeout", "paused_quota_cap"}:
                    break
        else:
            local_video = _download_full_with_lang_fallback(
                cand.url,
                cfg,
                channel_id=cand.channel_id,
                max_height=plan.max_height,
            )
            try:
                chunk_res = split_into_chunks(
                    video_path=local_video,
                    chunks_dir=cfg.download.chunks_dir,
                    chunk_duration_seconds=cfg.download.chunk_duration_seconds,
                )
                running_offset = 0.0
                paused_mid_video = False
                try:
                    for idx_chunk, chunk_path in enumerate(chunk_res.chunks):
                        if idx_chunk > st.next_part_index and (
                            (time.monotonic() - run_started) >= wall_budget_secs
                        ):
                            ingestion.mark_paused(
                                cand.video_id,
                                status="paused_timeout",
                                reason=f"Soft wall-clock guard reached at chunk {idx_chunk}.",
                            )
                            paused_videos.append({"video_id": cand.video_id, "reason": "paused_timeout"})
                            paused_mid_video = True
                            break

                        if (
                            idx_chunk > 0
                            and quota_eval.mode == "lite_15gb"
                            and pending_aclips_count >= aclips_cap
                        ):
                            ingestion.mark_paused(
                                cand.video_id,
                                status="paused_quota_cap",
                                reason=f"Rolling lite_15gb Aclips cap ({pending_aclips_count}/{aclips_cap}) reached.",
                            )
                            paused_videos.append({"video_id": cand.video_id, "reason": "paused_quota_cap"})
                            paused_mid_video = True
                            break

                        try:
                            try:
                                chunk_dur = get_video_duration(chunk_path)
                            except Exception:
                                chunk_dur = float(cfg.download.chunk_duration_seconds)

                            if idx_chunk >= st.next_part_index:
                                _process_single_chunk(
                                    chunk_path,
                                    cand=cand,
                                    eff_campaign=eff_campaign,
                                    offset_seconds=running_offset,
                                )
                                ingestion.mark_part_completed(
                                    cand.video_id,
                                    part_index=idx_chunk,
                                    next_start_sec=running_offset + chunk_dur,
                                    total_duration_sec=plan.duration_seconds,
                                )
                            running_offset += chunk_dur
                        finally:
                            if upload_drive:
                                chunk_path.unlink(missing_ok=True)
                finally:
                    if upload_drive:
                        for cp in chunk_res.chunks:
                            cp.unlink(missing_ok=True)

                if not paused_mid_video:
                    ingestion.mark_completed(cand.video_id)
                    completed_video_ids.append(cand.video_id)
                    _sync_state()
                else:
                    _sync_state()
                    break
            finally:
                local_video.unlink(missing_ok=True)

    _sync_state()
    return {
        "executed": True,
        "dry_run": False,
        "date": now_local.date().isoformat(),
        "storage_mode": quota_eval.mode,
        "quota": quota_eval.to_dict(),
        "videos_found": len(videos),
        "queued_count": len(queue),
        "completed_videos": completed_video_ids,
        "paused_videos": paused_videos,
        "raw_clips_extracted": extracted_count,
        "uploaded_to_aclips": uploaded_count,
        "upload_failures": upload_failures,
        "pending_aclips_after": pending_aclips_count,
    }


def stage2_plan(
    cfg: AppConfig,
    *,
    run_id: str | None = None,
    max_clips: int | None = None,
    manifest_output: Path | None = None,
    github_output_path: Path | None = None,
    dry_run: bool = False,
    drive_client: GoogleDriveClient | None = None,
) -> dict[str, Any]:
    """Select Top-K Aclips, pre-assign music sequentially, and build disjoint worker matrix shards."""
    assert cfg.drive is not None and cfg.moments is not None and cfg.editor is not None
    resolved_run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe_run = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in resolved_run_id)
    logger.info("stage2_plan starting (run_id=%s, safe_run=%s, dry_run=%s).", resolved_run_id, safe_run, dry_run)
    client = drive_client or GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False)
    state_store = DriveStateStore(client, cfg.drive.state_folder_name)

    clip_history_path = Path(cfg.moments.clip_history_file or Path("temp/clip_history.json"))
    music_history_path = cfg.editor.music.history_file or (cfg.editor.output_dir.parent / "music_history.json")
    scheduler_state_path = (
        cfg.schedule.state_file if cfg.schedule is not None else Path("temp/scheduler_state.json")
    )

    synced = state_store.sync_down_to_paths(
        {
            "clip_history": clip_history_path,
            "music_history": music_history_path,
            "scheduler_state": scheduler_state_path,
        }
    )
    logger.info("stage2_plan Drive state sync: %s", synced)

    guard = StorageQuotaGuard(cfg.storage)
    quota_eval = guard.inspect_drive(client, include_aclips=True)
    eff_top_k = max_clips if max_clips is not None else cfg.drive.top_k
    logger.info(
        "stage2_plan quota mode=%s pending_aclips=%d top_k=%d.",
        quota_eval.mode,
        quota_eval.pending_aclips_count,
        eff_top_k,
    )

    # Evaluate selection using a scratch copy of clip_history so canonical clip_history.json is
    # only updated in stage2-finalize after workers finish editing and uploading to Cclips/.
    with tempfile.TemporaryDirectory(prefix="clipforge_plan_hist_") as hist_tmp:
        scratch_history = Path(hist_tmp) / "clip_history.json"
        if clip_history_path.is_file():
            scratch_history.write_text(clip_history_path.read_text(encoding="utf-8"), encoding="utf-8")
        scratch_music_history = Path(hist_tmp) / "music_history.json"
        if music_history_path.is_file():
            scratch_music_history.write_text(
                music_history_path.read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        selection = select_top_clips_from_drive(
            drive_client=client,
            top_k=eff_top_k,
            target_clip_seconds=cfg.moments.target_clip_seconds,
            tag_selected_on_drive=False,
            fetch_sidecar_json=True,
            deduplicate_clips=cfg.moments.deduplicate_clips,
            dedup_overlap_ratio=cfg.moments.dedup_overlap_ratio,
            clip_history_file=scratch_history,
            local_stage_dirs=[],
        )

        selected_items = [r.clip for r in selection.selected if r.clip.drive_file_id]
        worker_count = guard.worker_count_for_items(quota_eval, len(selected_items))

        assigned_tracks: list[str | None]
        if selected_items and cfg.editor.music.enabled:
            preassign_fn = _get_preassign_music_tracks()
            assigned_tracks = preassign_fn(
                cfg.editor.music,
                selected_items,
                history_path=scratch_music_history,
                drive_client=client,
            )
        else:
            assigned_tracks = [None] * len(selected_items)

    shards: list[list[dict[str, Any]]] = [[] for _ in range(worker_count)]
    for idx, clip_rec in enumerate(selected_items):
        worker_idx = idx % worker_count
        shards[worker_idx].append(
            {
                "clip_id": clip_rec.clip_id,
                "filename": clip_rec.filename,
                "drive_file_id": clip_rec.drive_file_id,
                "drive_metadata_file_id": clip_rec.drive_metadata_file_id,
                "channel_id": clip_rec.channel_id,
                "channel_name": clip_rec.channel_name,
                "video_id": clip_rec.video_id,
                "start_sec": clip_rec.start_sec if clip_rec.start_sec is not None else clip_rec.start_seconds,
                "end_sec": clip_rec.end_sec if clip_rec.end_sec is not None else clip_rec.end_seconds,
                "composite_score": clip_rec.composite_score,
                "assigned_music_track_id": assigned_tracks[idx],
            }
        )

    plan_filename = f"stage2_plan_{safe_run}.json"
    plan_payload: dict[str, Any] = {
        "run_id": resolved_run_id,
        "safe_run_id": safe_run,
        "plan_filename": plan_filename,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "storage_mode": quota_eval.mode,
        "permanent_delete": quota_eval.permanent_delete,
        "worker_count": worker_count,
        "selected_count": len(selected_items),
        "quota": quota_eval.to_dict(),
        "workers": [
            {"worker_index": w_idx, "clips": shards[w_idx]}
            for w_idx in range(worker_count)
        ],
    }

    plan_file_id = ""
    if not dry_run and worker_count > 0:
        uploaded_plan = state_store.push_json(
            plan_filename,
            plan_payload,
            app_properties={"kind": "stage2_plan", "run_id": safe_run[:64]},
        )
        plan_file_id = _clean_github_output_scalar(getattr(uploaded_plan, "id", "") or "")
    plan_payload["plan_file_id"] = plan_file_id
    logger.info(
        "stage2_plan complete (selected=%d, workers=%d, plan_filename=%s, plan_file_id=%s).",
        len(selected_items),
        worker_count,
        plan_filename,
        plan_file_id or "none",
    )

    if manifest_output is not None:
        manifest_output = Path(manifest_output)
        manifest_output.parent.mkdir(parents=True, exist_ok=True)
        manifest_output.write_text(json.dumps(plan_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    if github_output_path is not None:
        worker_csv = ",".join(str(i) for i in range(worker_count))
        _append_github_outputs(
            Path(github_output_path),
            {
                "run_id": _clean_github_output_scalar(resolved_run_id),
                "plan_filename": _clean_github_output_scalar(plan_filename),
                "plan_file_id": plan_file_id,
                "worker_count": int(worker_count),
                "selected_count": int(len(selected_items)),
                "has_work": worker_count > 0,
                "worker_csv": worker_csv,
            },
        )

    return plan_payload


def stage2_worker(
    cfg: AppConfig,
    *,
    run_id: str,
    worker_index: int,
    plan_file: Path | None = None,
    dry_run: bool = False,
    drive_client: GoogleDriveClient | None = None,
    whisper_model: Any | None = None,
) -> dict[str, Any]:
    """Process one disjoint shard from Aclips/ 1-by-1 -> Cclips/ -> permanent delete Aclips/ -> delta JSON."""
    assert cfg.drive is not None and cfg.editor is not None
    safe_run = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(run_id or "run"))
    client = drive_client or GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False)
    state_store = DriveStateStore(client, cfg.drive.state_folder_name)

    plan_data: dict[str, Any] | None = None
    if plan_file is not None and Path(plan_file).is_file():
        plan_data = json.loads(Path(plan_file).read_text(encoding="utf-8"))
    if plan_data is None:
        pulled = state_store.pull_json(f"stage2_plan_{safe_run}.json")
        if isinstance(pulled, dict):
            plan_data = pulled
    if plan_data is None:
        raise FileNotFoundError(
            f"Stage 2 plan 'stage2_plan_{safe_run}.json' not found locally or in Drive _clipforge_state/."
        )

    shard_clips: list[dict[str, Any]] = []
    for entry in plan_data.get("workers") or []:
        if int(entry.get("worker_index", -1)) == int(worker_index):
            shard_clips = list(entry.get("clips") or [])
            break

    permanent_delete = bool(plan_data.get("permanent_delete", True))
    clip_entries: list[ClipHistoryEntry] = []
    music_events: list[dict[str, Any]] = []
    edited_clip_ids: list[str] = []
    deleted_aclips_ids: list[str] = []
    failed_clips: list[dict[str, str]] = []
    editor_fn = _get_edit_clip()

    for item in shard_clips:
        clip_id = str(item.get("clip_id") or "")
        drive_vid_id = str(item.get("drive_file_id") or "")
        drive_meta_id = item.get("drive_metadata_file_id")
        if not drive_vid_id:
            continue

        if dry_run:
            edited_clip_ids.append(clip_id)
            continue

        with tempfile.TemporaryDirectory(prefix=f"clipforge_w{worker_index}_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            safe_name = sanitize_filename_component(
                str(item.get("filename") or f"{clip_id}.mp4"),
                fallback="clip.mp4",
                allow_spaces=True,
            )
            raw_mp4 = ensure_within_dir(tmp_dir / safe_name, tmp_dir)
            raw_meta: Path | None = None
            out_dir = tmp_dir / "edited_out"
            out_dir.mkdir(parents=True, exist_ok=True)
            edited = None

            try:
                client.download_file(drive_vid_id, raw_mp4)
                sidecar_data: dict[str, Any] = {}
                if drive_meta_id:
                    raw_meta = ensure_within_dir(tmp_dir / f"{raw_mp4.stem}.json", tmp_dir)
                    client.download_file(str(drive_meta_id), raw_meta)
                    try:
                        parsed_sidecar = json.loads(raw_meta.read_text(encoding="utf-8"))
                        if isinstance(parsed_sidecar, dict):
                            sidecar_data = parsed_sidecar
                    except Exception:
                        sidecar_data = {}

                camp = resolve_campaign_for_clip(cfg.campaigns, sidecar_data)
                edited = editor_fn(
                    clip_path=raw_mp4,
                    editor_cfg=cfg.editor,
                    metadata_path=raw_meta,
                    output_dir=out_dir,
                    drive_client=client,
                    upload_to_drive=True,
                    campaign=camp,
                    whisper_model=whisper_model,
                    assigned_music_track_id=item.get("assigned_music_track_id"),
                    record_music_history=False,
                    channels=cfg.channels,
                )

                edited_clip_ids.append(edited.clip_id)
                now_iso = datetime.now(timezone.utc).isoformat()
                clip_entries.append(
                    ClipHistoryEntry(
                        video_id=str(item.get("video_id") or edited.video_id or ""),
                        start_sec=float(item.get("start_sec") or edited.start_sec or 0.0),
                        end_sec=float(item.get("end_sec") or edited.end_sec or 0.0),
                        clip_name=edited.clip_id,
                        created_at=edited.created_at or now_iso,
                        stage="cclips",
                    )
                )
                if edited.music_track and edited.music_track.get("id"):
                    music_events.append(
                        {
                            "track_id": str(edited.music_track["id"]),
                            "title": str(edited.music_track.get("title") or ""),
                            "clip_id": edited.clip_id,
                            "recorded_at": edited.created_at or now_iso,
                        }
                    )

                if edited.drive_video_file_id:
                    client.delete_clip_pair(
                        drive_vid_id,
                        str(drive_meta_id) if drive_meta_id else None,
                        permanent=permanent_delete,
                    )
                    deleted_aclips_ids.append(drive_vid_id)
            except Exception as exc:
                safe_err = redact_secrets(str(exc))
                logger.error("Worker %d failed editing clip %s: %s", worker_index, clip_id, safe_err)
                failed_clips.append({"clip_id": clip_id, "error": safe_err})
            finally:
                raw_mp4.unlink(missing_ok=True)
                if raw_meta is not None:
                    raw_meta.unlink(missing_ok=True)
                if edited is not None:
                    Path(edited.output_path).unlink(missing_ok=True)
                    Path(edited.metadata_path).unlink(missing_ok=True)

    delta_file_id: str | None = None
    if not dry_run and (clip_entries or music_events or edited_clip_ids or deleted_aclips_ids):
        merged_clips: list[Any] = []
        merged_music: list[dict[str, Any]] = []
        merged_edited: list[str] = []
        merged_deleted: list[str] = []
        existing_delta = state_store.pull_json(f"delta_{safe_run}_w{int(worker_index):03d}.json")
        if isinstance(existing_delta, dict):
            for prev_clip in existing_delta.get("clip_entries") or []:
                if isinstance(prev_clip, dict):
                    merged_clips.append(dict(prev_clip))
            for prev_m in existing_delta.get("music_events") or []:
                if isinstance(prev_m, dict):
                    merged_music.append(dict(prev_m))
            for prev_cid in existing_delta.get("edited_clip_ids") or []:
                cid_str = str(prev_cid)
                if cid_str and cid_str not in merged_edited:
                    merged_edited.append(cid_str)
            for prev_did in existing_delta.get("deleted_aclips_ids") or []:
                did_str = str(prev_did)
                if did_str and did_str not in merged_deleted:
                    merged_deleted.append(did_str)
        merged_clips.extend(clip_entries)
        merged_music.extend(music_events)
        for cid in edited_clip_ids:
            if cid and cid not in merged_edited:
                merged_edited.append(cid)
        for did in deleted_aclips_ids:
            if did and did not in merged_deleted:
                merged_deleted.append(did)
        uploaded_delta = state_store.write_worker_delta(
            run_id=safe_run,
            worker_index=worker_index,
            clip_entries=merged_clips,
            music_events=merged_music,
            edited_clip_ids=merged_edited,
            deleted_aclips_ids=merged_deleted,
        )
        delta_file_id = uploaded_delta.id

    return {
        "executed": True,
        "dry_run": dry_run,
        "run_id": safe_run,
        "worker_index": worker_index,
        "shard_size": len(shard_clips),
        "edited_count": len(edited_clip_ids),
        "edited_clip_ids": edited_clip_ids,
        "deleted_aclips_count": len(deleted_aclips_ids),
        "failed_clips": failed_clips,
        "delta_file_id": delta_file_id,
    }


def stage2_finalize(
    cfg: AppConfig,
    *,
    run_id: str,
    dry_run: bool = False,
    keep_plan: bool = False,
    drive_client: GoogleDriveClient | None = None,
) -> dict[str, Any]:
    """Merge parallel worker deltas into _clipforge_state/ and remove temporary plan JSON."""
    assert cfg.drive is not None and cfg.moments is not None and cfg.editor is not None
    safe_run = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(run_id or "run"))
    client = drive_client or GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False)
    state_store = DriveStateStore(client, cfg.drive.state_folder_name)

    clip_history_path = Path(cfg.moments.clip_history_file or Path("temp/clip_history.json"))
    music_history_path = cfg.editor.music.history_file or (cfg.editor.output_dir.parent / "music_history.json")

    merge_summary = state_store.merge_worker_deltas(
        run_id=safe_run,
        clip_history_path=clip_history_path,
        music_history_path=music_history_path,
        delete_merged_deltas=not dry_run,
        commit_changes=not dry_run,
    )

    plan_deleted = False
    if not dry_run and not keep_plan:
        state_folder_id = state_store.ensure_state_folder()
        plan_file = client.find_file_in_folder(state_folder_id, f"stage2_plan_{safe_run}.json")
        if plan_file is not None:
            client.delete_file(plan_file.id, trash_fallback=True)
            plan_deleted = True

    return {
        "executed": True,
        "dry_run": dry_run,
        "plan_deleted": plan_deleted,
        **merge_summary,
    }
