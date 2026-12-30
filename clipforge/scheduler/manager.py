"""Phase 4: Upload scheduler (5 AM edit, 7 AM upload, 10-min cadence, 6/day cap, 50/50 Pclips backlog)."""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import time
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any, Callable, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from clipforge.campaigns import (
    CampaignBrief,
    append_campaign_submission,
    evaluate_clip_compliance,
    resolve_campaign_for_clip,
)
from clipforge.config import AppConfig, ChannelConfig, ScheduleConfig
from clipforge.security import (
    ensure_within_dir,
    redact_secrets,
    sanitize_filename_component,
)
from clipforge.scanner import (
    ClipHistoryEntry,
    download_video,
    extract_best_moments,
    get_video_duration,
    load_clip_history_file,
    parse_history_entry,
    record_clips_in_history,
    scan_channel,
    scan_channels_sequentially,
    select_top_clips_from_drive,
    select_top_clips_from_local,
    split_into_chunks,
)
from clipforge.scheduler.alerts import (
    AgedBacklogItem,
    GmailAlertResult,
    find_aged_backlog_items,
    format_backlog_alert_message,
    parse_iso_datetime,
    send_gmail_alert,
)
from clipforge.storage.gdrive import DriveFile, GoogleDriveClient
from clipforge.storage.quota import StorageQuotaGuard
from clipforge.storage.state_store import DriveStateStore
from clipforge.uploader import PlatformUploadResult, build_upload_metadata, run_direct_upload, upload_to_platforms

logger = logging.getLogger(__name__)

UNCONFIGURED_PLATFORM_STATUSES = frozenset(
    {
        "missing_credentials",
        "missing_public_url",
        "disabled",
        "credentials_missing",
        "not_configured",
    }
)

# Resolved lazily when needed so scheduler upload/backlog commands do not load OpenCV/MediaPipe.
edit_clip: Any = None
probe_video_info: Any = None


def _get_edit_clip() -> Any:
    if edit_clip is not None:
        return edit_clip
    from clipforge.editor.pipeline import edit_clip as real_edit_clip

    return real_edit_clip


def _get_probe_video_info() -> Any:
    if probe_video_info is not None:
        return probe_video_info
    from clipforge.editor.pipeline import probe_video_info as real_probe_video_info

    return real_probe_video_info


@dataclass(frozen=True)
class QueuedClip:
    """Normalized edited clip waiting in Cclips/ (fresh) or Pclips/ (backlog)."""

    clip_id: str
    filename: str
    source_folder: str  # "Cclips" or "Pclips"
    created_at: datetime
    queued_at: datetime | None = None
    drive_video_file_id: str | None = None
    drive_metadata_file_id: str | None = None
    local_video_path: Path | None = None
    local_metadata_path: Path | None = None
    sidecar: dict[str, Any] = field(default_factory=dict)
    app_properties: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ScheduledUploadItem:
    """One slot in the daily upload plan."""

    slot_index: int
    scheduled_at: str
    source_folder: str
    clip: QueuedClip


@dataclass(frozen=True)
class DailyUploadPlan:
    """Computed daily upload plan applying 6/day cap and 50/50 Cclips+Pclips split."""

    plan_date: str
    daily_cap: int
    already_uploaded_today: int
    remaining_cap: int
    scheduled: list[ScheduledUploadItem]
    overflow_to_pclips: list[QueuedClip]
    aged_backlog: list[AgedBacklogItem]

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_date": self.plan_date,
            "daily_cap": self.daily_cap,
            "already_uploaded_today": self.already_uploaded_today,
            "remaining_cap": self.remaining_cap,
            "scheduled_count": len(self.scheduled),
            "scheduled": [
                {
                    "slot_index": s.slot_index,
                    "scheduled_at": s.scheduled_at,
                    "source_folder": s.source_folder,
                    "clip_id": s.clip.clip_id,
                    "filename": s.clip.filename,
                }
                for s in self.scheduled
            ],
            "overflow_to_pclips": [
                {"clip_id": c.clip_id, "filename": c.filename} for c in self.overflow_to_pclips
            ],
            "aged_backlog": [a.to_dict() for a in self.aged_backlog],
        }


@dataclass(frozen=True)
class SlotExecutionReport:
    """Result of executing one scheduled upload slot."""

    executed: bool
    reason: str
    plan_date: str
    clip_id: str | None = None
    source_folder: str | None = None
    uploads_today_after: int = 0
    platform_results: list[PlatformUploadResult] = field(default_factory=list)
    overflow_moved_count: int = 0
    alert_result: GmailAlertResult | None = None
    compliance: dict[str, Any] | None = None
    campaign_submissions: list[dict[str, Any]] = field(default_factory=list)
    direct_upload: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "executed": self.executed,
            "reason": self.reason,
            "plan_date": self.plan_date,
            "clip_id": self.clip_id,
            "source_folder": self.source_folder,
            "uploads_today_after": self.uploads_today_after,
            "platform_results": [r.to_dict() for r in self.platform_results],
            "overflow_moved_count": self.overflow_moved_count,
            "alert_result": self.alert_result.to_dict() if self.alert_result else None,
        }
        if self.compliance is not None:
            payload["compliance"] = self.compliance
        if self.campaign_submissions:
            payload["campaign_submissions"] = self.campaign_submissions
        if self.direct_upload is not None:
            payload["direct_upload"] = self.direct_upload
        return payload


@dataclass(frozen=True)
class DailyRunReport:
    """Result of running a full daily upload schedule and backlog maintenance."""

    plan: DailyUploadPlan
    slot_reports: list[SlotExecutionReport]
    overflow_moved_count: int
    alert_result: GmailAlertResult | None
    direct_upload: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "plan": self.plan.to_dict(),
            "slot_reports": [r.to_dict() for r in self.slot_reports],
            "overflow_moved_count": self.overflow_moved_count,
            "alert_result": self.alert_result.to_dict() if self.alert_result else None,
        }
        if self.direct_upload is not None:
            payload["direct_upload"] = self.direct_upload
        return payload


class SchedulerState:
    """JSON-persisted daily upload count & source split tracker."""

    def __init__(self, state_file: Path) -> None:
        self.state_file = Path(state_file)
        self.data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if self.state_file.is_file():
            try:
                loaded = json.loads(self.state_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    loaded.setdefault("uploads_by_date", {})
                    return loaded
            except Exception as exc:
                logger.warning("Could not load scheduler state %s: %s", self.state_file, exc)
        return {"uploads_by_date": {}, "last_alert_date": None, "last_edit_run_date": None}

    def save(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.data, indent=2)
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{self.state_file.stem}_",
            suffix=".tmp",
            dir=str(self.state_file.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp_name, self.state_file)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def entries_for_date(self, day_str: str) -> list[dict[str, Any]]:
        by_date = self.data.setdefault("uploads_by_date", {})
        entries = by_date.get(day_str)
        return list(entries) if isinstance(entries, list) else []

    def counts_for_date(self, day_str: str) -> tuple[int, int, int]:
        """Return (total, fresh_cclips_count, backlog_pclips_count) for day_str."""
        entries = self.entries_for_date(day_str)
        fresh = sum(1 for e in entries if str(e.get("source_folder")) == "Cclips")
        backlog = sum(1 for e in entries if str(e.get("source_folder")) == "Pclips")
        return len(entries), fresh, backlog

    def uploaded_clip_ids(self, day_str: str | None = None) -> set[str]:
        """Return clip_ids already recorded as uploaded (for day_str or all dates)."""
        by_date = self.data.get("uploads_by_date") or {}
        if day_str is not None:
            return {str(e.get("clip_id")) for e in self.entries_for_date(day_str) if e.get("clip_id")}
        ids: set[str] = set()
        for entries in by_date.values():
            if isinstance(entries, list):
                for e in entries:
                    if e.get("clip_id"):
                        ids.add(str(e["clip_id"]))
        return ids

    def record_upload(
        self,
        day_str: str,
        clip_id: str,
        source_folder: str,
        platforms: Sequence[str],
        dry_run: bool,
    ) -> None:
        if dry_run:
            return
        by_date = self.data.setdefault("uploads_by_date", {})
        day_list = by_date.setdefault(day_str, [])
        day_list.append(
            {
                "clip_id": clip_id,
                "source_folder": source_folder,
                "platforms": list(platforms),
                "uploaded_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        self.save()


def get_timezone(tz_name: str) -> tzinfo:
    """Resolve an IANA timezone name, falling back cleanly to UTC if tzdata is missing."""
    clean = (tz_name or "UTC").strip()
    if clean.upper() == "UTC":
        return timezone.utc
    try:
        return ZoneInfo(clean)
    except ZoneInfoNotFoundError:
        logger.warning("Timezone '%s' not available on host; falling back to UTC.", clean)
        return timezone.utc


def parse_hhmm(hhmm: str) -> tuple[int, int]:
    """Parse 'HH:MM' 24-hour string into (hour, minute)."""
    parts = hhmm.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Expected HH:MM time string, got '{hhmm}'")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Invalid HH:MM time values: '{hhmm}'")
    return hour, minute


def is_after_start_time(now_local: datetime, start_hhmm: str) -> bool:
    """Return True if now_local's wall-clock time is >= start_hhmm."""
    hour, minute = parse_hhmm(start_hhmm)
    return (now_local.hour, now_local.minute) >= (hour, minute)


def compute_upload_slots(
    day: date,
    tz: tzinfo,
    upload_start_time: str = "07:00",
    interval_minutes: int = 10,
    count: int = 6,
) -> list[datetime]:
    """Compute upload slot timestamps starting at upload_start_time spaced by interval_minutes."""
    hour, minute = parse_hhmm(upload_start_time)
    start_dt = datetime(day.year, day.month, day.day, hour, minute, 0, tzinfo=tz)
    return [start_dt + timedelta(minutes=interval_minutes * i) for i in range(count)]


def _stem_base(name: str) -> str:
    stem = Path(name).stem
    return stem[:-7] if stem.endswith("_edited") else stem


def _pair_sidecars(files: Sequence[DriveFile]) -> tuple[list[DriveFile], dict[str, DriveFile]]:
    mp4s: list[DriveFile] = []
    jsons: dict[str, DriveFile] = {}
    for f in files:
        if f.app_properties.get("upload_status") == "uploaded":
            continue
        lower = f.name.lower()
        if lower.endswith(".mp4"):
            mp4s.append(f)
        elif lower.endswith(".json"):
            jsons[Path(f.name).stem] = f
            jsons[_stem_base(f.name)] = f
    return mp4s, jsons


def list_queued_clips_from_drive(
    drive_client: GoogleDriveClient,
    folder: str,
) -> list[QueuedClip]:
    """List pending edited MP4 clips and paired JSON metadata from Drive Cclips/ or Pclips/."""
    files = drive_client.list_files(folder, order_by="createdTime asc")
    mp4s, jsons = _pair_sidecars(files)
    clips: list[QueuedClip] = []
    for vf in mp4s:
        stem = Path(vf.name).stem
        base = _stem_base(vf.name)
        meta_file = jsons.get(stem) or jsons.get(base)
        sidecar: dict[str, Any] = {}
        if meta_file is not None:
            try:
                sidecar = drive_client.read_json_file(meta_file.id)
            except Exception as exc:
                logger.warning("Failed reading Drive sidecar %s: %s", meta_file.name, redact_secrets(str(exc)))

        clip_id = str(vf.app_properties.get("clip_id") or sidecar.get("clip_id") or base)
        created_dt = (
            parse_iso_datetime(sidecar.get("created_at"))
            or parse_iso_datetime(vf.created_time)
            or datetime.now(timezone.utc)
        )
        queued_dt = (
            parse_iso_datetime(vf.app_properties.get("queued_at"))
            or parse_iso_datetime(sidecar.get("queued_at"))
            or (created_dt if folder.lower() == "pclips" else None)
        )
        clips.append(
            QueuedClip(
                clip_id=clip_id,
                filename=vf.name,
                source_folder=folder,
                created_at=created_dt,
                queued_at=queued_dt,
                drive_video_file_id=vf.id,
                drive_metadata_file_id=meta_file.id if meta_file else None,
                sidecar=sidecar,
                app_properties=dict(vf.app_properties),
            )
        )
    return clips


def list_queued_clips_from_local(folder_dir: Path, source_folder: str) -> list[QueuedClip]:
    """List pending edited MP4 clips and paired JSON metadata from a local directory."""
    if not folder_dir.is_dir():
        return []
    clips: list[QueuedClip] = []
    for mp4 in sorted(folder_dir.glob("*.mp4")):
        meta = mp4.with_suffix(".json")
        sidecar: dict[str, Any] = {}
        if meta.is_file():
            try:
                loaded = json.loads(meta.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    sidecar = loaded
            except Exception:
                sidecar = {}
        if sidecar.get("upload_status") == "uploaded":
            continue

        stat_mtime = datetime.fromtimestamp(mp4.stat().st_mtime, tz=timezone.utc)
        created_dt = parse_iso_datetime(sidecar.get("created_at")) or stat_mtime
        queued_dt = (
            parse_iso_datetime(sidecar.get("queued_at"))
            or (stat_mtime if source_folder.lower() == "pclips" else None)
        )
        clip_id = str(sidecar.get("clip_id") or _stem_base(mp4.name))
        clips.append(
            QueuedClip(
                clip_id=clip_id,
                filename=mp4.name,
                source_folder=source_folder,
                created_at=created_dt,
                queued_at=queued_dt,
                local_video_path=mp4,
                local_metadata_path=meta if meta.is_file() else None,
                sidecar=sidecar,
            )
        )
    return clips


def plan_daily_uploads(
    cclips: Sequence[QueuedClip],
    pclips: Sequence[QueuedClip],
    schedule_cfg: ScheduleConfig,
    fresh_uploaded_today: int = 0,
    backlog_uploaded_today: int = 0,
    now: datetime | None = None,
) -> DailyUploadPlan:
    """Build today's upload plan respecting 6/day cap, 50/50 Cclips/Pclips split, and 10-min cadence."""
    tz = get_timezone(schedule_cfg.timezone)
    now_local = (now.astimezone(tz) if now else datetime.now(tz))
    day_str = now_local.date().isoformat()

    daily_cap = max(0, int(schedule_cfg.daily_upload_cap))
    already_today = fresh_uploaded_today + backlog_uploaded_today
    remaining_cap = max(0, daily_cap - already_today)

    sorted_cclips = sorted(cclips, key=lambda c: (c.created_at, c.filename))
    sorted_pclips = sorted(pclips, key=lambda c: (c.queued_at or c.created_at, c.filename))

    day_backlog_target = daily_cap // 2
    day_fresh_target = daily_cap - day_backlog_target

    need_backlog = min(len(sorted_pclips), max(0, day_backlog_target - backlog_uploaded_today), remaining_cap)
    need_fresh = min(len(sorted_cclips), max(0, day_fresh_target - fresh_uploaded_today), remaining_cap - need_backlog)

    chosen_fresh = list(sorted_cclips[:need_fresh])
    chosen_backlog = list(sorted_pclips[:need_backlog])

    # Fill any unused daily capacity if one pool has fewer items than its 50% share
    leftover_cap = remaining_cap - (len(chosen_fresh) + len(chosen_backlog))
    if leftover_cap > 0 and len(sorted_cclips) > len(chosen_fresh):
        extra_fresh = sorted_cclips[len(chosen_fresh) : len(chosen_fresh) + leftover_cap]
        chosen_fresh.extend(extra_fresh)
        leftover_cap -= len(extra_fresh)
    if leftover_cap > 0 and len(sorted_pclips) > len(chosen_backlog):
        extra_backlog = sorted_pclips[len(chosen_backlog) : len(chosen_backlog) + leftover_cap]
        chosen_backlog.extend(extra_backlog)

    # Interleave fresh & backlog clips one at a time
    ordered: list[QueuedClip] = []
    i = j = 0
    while i < len(chosen_fresh) or j < len(chosen_backlog):
        if i < len(chosen_fresh):
            ordered.append(chosen_fresh[i])
            i += 1
        if j < len(chosen_backlog):
            ordered.append(chosen_backlog[j])
            j += 1

    all_slots = compute_upload_slots(
        day=now_local.date(),
        tz=tz,
        upload_start_time=schedule_cfg.upload_start_time,
        interval_minutes=schedule_cfg.upload_interval_minutes,
        count=daily_cap,
    )
    start_slot_idx = already_today
    scheduled: list[ScheduledUploadItem] = []
    for offset, clip in enumerate(ordered):
        slot_idx = start_slot_idx + offset
        slot_dt = (
            all_slots[slot_idx]
            if slot_idx < len(all_slots)
            else now_local + timedelta(minutes=schedule_cfg.upload_interval_minutes * offset)
        )
        scheduled.append(
            ScheduledUploadItem(
                slot_index=slot_idx,
                scheduled_at=slot_dt.isoformat(),
                source_folder=clip.source_folder,
                clip=clip,
            )
        )

    chosen_fresh_objs = {id(c) for c in chosen_fresh}
    overflow = [c for c in sorted_cclips if id(c) not in chosen_fresh_objs]

    aged = find_aged_backlog_items(
        sorted_pclips,
        max_age_days=schedule_cfg.backlog_alert_days,
        now=now_local.astimezone(timezone.utc),
    )

    return DailyUploadPlan(
        plan_date=day_str,
        daily_cap=daily_cap,
        already_uploaded_today=already_today,
        remaining_cap=remaining_cap,
        scheduled=scheduled,
        overflow_to_pclips=overflow,
        aged_backlog=aged,
    )


def move_overflow_clips_to_pclips(
    overflow_clips: Sequence[QueuedClip],
    drive_client: GoogleDriveClient | None = None,
    local_pclips_dir: Path | None = None,
    queued_at: datetime | None = None,
    dry_run: bool = False,
) -> int:
    """Move excess Cclips beyond daily quota into Pclips/ and stamp queued_at."""
    if not overflow_clips:
        return 0
    stamp = (queued_at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    moved = 0

    for clip in overflow_clips:
        if dry_run:
            logger.info("[DRY-RUN] Would move overflow clip %s from Cclips -> Pclips (queued_at=%s)", clip.clip_id, stamp)
            moved += 1
            continue

        if drive_client is not None and clip.drive_video_file_id:
            drive_client.move_file(clip.drive_video_file_id, "Pclips", remove_from_folder="Cclips")
            drive_client.update_app_properties(
                clip.drive_video_file_id,
                {"stage": "pclips", "queued_at": stamp},
            )
            if clip.drive_metadata_file_id:
                drive_client.move_file(clip.drive_metadata_file_id, "Pclips", remove_from_folder="Cclips")
            moved += 1
        elif clip.local_video_path and local_pclips_dir is not None:
            local_pclips_dir.mkdir(parents=True, exist_ok=True)
            safe_mp4_name = sanitize_filename_component(clip.local_video_path.name, fallback="clip.mp4", allow_spaces=True)
            dest_mp4 = ensure_within_dir(local_pclips_dir / safe_mp4_name, local_pclips_dir)
            shutil.move(str(clip.local_video_path), str(dest_mp4))
            if clip.local_metadata_path and clip.local_metadata_path.is_file():
                meta_payload = dict(clip.sidecar)
                meta_payload["queued_at"] = stamp
                safe_meta_name = sanitize_filename_component(clip.local_metadata_path.name, fallback="clip.json", allow_spaces=True)
                dest_meta = ensure_within_dir(local_pclips_dir / safe_meta_name, local_pclips_dir)
                dest_meta.write_text(json.dumps(meta_payload, indent=2, ensure_ascii=False), encoding="utf-8")
                clip.local_metadata_path.unlink(missing_ok=True)
            moved += 1

    return moved


def _parse_uploaded_platforms(clip: QueuedClip) -> set[str]:
    done: set[str] = set()
    raw_sidecar = clip.sidecar.get("uploaded_platforms")
    if isinstance(raw_sidecar, (list, tuple, set)):
        done.update(str(p).strip().lower() for p in raw_sidecar if str(p).strip())
    elif isinstance(raw_sidecar, str) and raw_sidecar.strip():
        done.update(p.strip().lower() for p in raw_sidecar.split(",") if p.strip())

    raw_props = clip.app_properties.get("uploaded_platforms")
    if isinstance(raw_props, str) and raw_props.strip():
        done.update(p.strip().lower() for p in raw_props.split(",") if p.strip())
    return done


def _summarize_upload_completion(
    results: Sequence[PlatformUploadResult],
    already_done: set[str],
) -> tuple[bool, bool, list[str]]:
    succeeded_now = [
        r
        for r in results
        if r.success and (r.status or "").strip().lower() not in UNCONFIGURED_PLATFORM_STATUSES
    ]
    active_failures = [
        r
        for r in results
        if not r.success
        and (r.status or "").strip().lower() not in UNCONFIGURED_PLATFORM_STATUSES
    ]
    any_success = bool(succeeded_now)
    completed = sorted(already_done | {r.platform.strip().lower() for r in succeeded_now})
    all_configured_succeeded = bool(completed) and (len(active_failures) == 0)
    return any_success, all_configured_succeeded, completed


def _record_partial_platforms(
    clip: QueuedClip,
    completed_platforms: Sequence[str],
    drive_client: GoogleDriveClient | None,
) -> None:
    if not completed_platforms:
        return
    clean_list = sorted({p.strip().lower() for p in completed_platforms if p.strip()})
    if drive_client is not None and clip.drive_video_file_id:
        drive_client.update_app_properties(
            clip.drive_video_file_id,
            {"uploaded_platforms": ",".join(clean_list)},
        )
    if clip.local_metadata_path and clip.local_metadata_path.is_file():
        payload = dict(clip.sidecar)
        payload["uploaded_platforms"] = clean_list
        payload["updated_at"] = datetime.now(timezone.utc).isoformat()
        clip.local_metadata_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )


def _record_uploaded_clip_history(clip: QueuedClip, history_file: Path | None) -> None:
    if history_file is None:
        return
    entry = parse_history_entry(
        {
            **clip.sidecar,
            **clip.app_properties,
            "clip_name": clip.clip_id,
            "stage": "uploaded",
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
        default_clip_name=clip.clip_id,
        default_stage="uploaded",
    )
    if entry is None:
        return
    existing = load_clip_history_file(history_file)
    for item in existing:
        if (
            item.video_id == entry.video_id
            and abs(item.start_sec - entry.start_sec) < 0.05
            and abs(item.end_sec - entry.end_sec) < 0.05
            and item.stage == "uploaded"
        ):
            return
    record_clips_in_history(history_file, [entry])


def _sync_stage3_state_down(cfg: AppConfig, source: str, drive_client: GoogleDriveClient | None) -> DriveStateStore | None:
    if source != "drive" or drive_client is None:
        return None
    assert cfg.schedule is not None and cfg.drive is not None
    state_store = DriveStateStore(drive_client, cfg.drive.state_folder_name)
    targets: dict[str, Path] = {"scheduler_state": cfg.schedule.state_file}
    if cfg.moments and cfg.moments.clip_history_file is not None:
        targets["clip_history"] = cfg.moments.clip_history_file
    if cfg.campaigns and cfg.campaigns.enabled:
        targets["campaign_submissions"] = cfg.campaigns.submissions_file
    state_store.sync_down_to_paths(targets)
    return state_store


def _sync_stage3_state_up(
    cfg: AppConfig,
    state_store: DriveStateStore | None,
    *,
    dry_run: bool,
) -> None:
    if state_store is None or dry_run:
        return
    assert cfg.schedule is not None
    if cfg.schedule.state_file.is_file():
        state_store.push_from_path("scheduler_state", cfg.schedule.state_file)
    if cfg.moments and cfg.moments.clip_history_file is not None and cfg.moments.clip_history_file.is_file():
        state_store.push_from_path("clip_history", cfg.moments.clip_history_file)
    if cfg.campaigns and cfg.campaigns.enabled and cfg.campaigns.submissions_file.is_file():
        state_store.push_from_path("campaign_submissions", cfg.campaigns.submissions_file)


def _resolve_upload_deletion_policy(
    cfg: AppConfig,
    source: str,
    drive_client: GoogleDriveClient | None,
) -> tuple[bool, bool]:
    guard = StorageQuotaGuard(cfg.storage)
    if source == "drive" and drive_client is not None:
        quota_eval = guard.inspect_drive(drive_client, include_aclips=False)
        return quota_eval.delete_after_upload, quota_eval.permanent_delete
    mode = (cfg.storage.mode if cfg.storage else "auto").strip().lower()
    delete_after = bool(cfg.storage.delete_after_upload) if cfg.storage else True
    permanent = mode == "lite_15gb" or delete_after
    return delete_after, permanent


def _mark_clip_uploaded(
    clip: QueuedClip,
    drive_client: GoogleDriveClient | None,
    local_uploaded_dir: Path | None,
    *,
    delete_after_upload: bool = False,
    permanent_delete: bool = True,
    clip_history_file: Path | None = None,
    completed_platforms: Sequence[str] = (),
) -> None:
    _record_uploaded_clip_history(clip, clip_history_file)

    if delete_after_upload:
        if drive_client is not None and clip.drive_video_file_id:
            if completed_platforms:
                drive_client.update_app_properties(
                    clip.drive_video_file_id,
                    {"uploaded_platforms": ",".join(sorted({p.strip().lower() for p in completed_platforms}))},
                )
            drive_client.delete_clip_pair(
                clip.drive_video_file_id,
                clip.drive_metadata_file_id,
                permanent=permanent_delete,
            )
        if clip.local_video_path:
            clip.local_video_path.unlink(missing_ok=True)
        if clip.local_metadata_path:
            clip.local_metadata_path.unlink(missing_ok=True)
        return

    if drive_client is not None and clip.drive_video_file_id:
        uploaded_folder_id = drive_client.ensure_folder("Uploaded")
        props: dict[str, str] = {
            "upload_status": "uploaded",
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        }
        if completed_platforms:
            props["uploaded_platforms"] = ",".join(sorted({p.strip().lower() for p in completed_platforms}))
        drive_client.update_app_properties(
            clip.drive_video_file_id,
            props,
        )
        drive_client.move_file(
            clip.drive_video_file_id,
            uploaded_folder_id,
            remove_from_folder=clip.source_folder,
        )
        if clip.drive_metadata_file_id:
            drive_client.move_file(
                clip.drive_metadata_file_id,
                uploaded_folder_id,
                remove_from_folder=clip.source_folder,
            )
    elif clip.local_video_path and local_uploaded_dir is not None:
        local_uploaded_dir.mkdir(parents=True, exist_ok=True)
        safe_mp4_name = sanitize_filename_component(clip.local_video_path.name, fallback="clip.mp4", allow_spaces=True)
        dest_mp4 = ensure_within_dir(local_uploaded_dir / safe_mp4_name, local_uploaded_dir)
        shutil.move(str(clip.local_video_path), str(dest_mp4))
        if clip.local_metadata_path and clip.local_metadata_path.is_file():
            payload = dict(clip.sidecar)
            payload["upload_status"] = "uploaded"
            payload["uploaded_at"] = datetime.now(timezone.utc).isoformat()
            if completed_platforms:
                payload["uploaded_platforms"] = sorted({p.strip().lower() for p in completed_platforms})
            safe_meta_name = sanitize_filename_component(clip.local_metadata_path.name, fallback="clip.json", allow_spaces=True)
            dest_meta = ensure_within_dir(local_uploaded_dir / safe_meta_name, local_uploaded_dir)
            dest_meta.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            clip.local_metadata_path.unlink(missing_ok=True)


def _resolve_clip_duration_seconds(clip: QueuedClip, local_video_path: Path | None) -> float | None:
    raw_dur = clip.sidecar.get("duration_seconds")
    if raw_dur not in (None, ""):
        try:
            return float(raw_dur)
        except (TypeError, ValueError):
            pass
    start_val = clip.sidecar.get("start_sec")
    if start_val in (None, ""):
        start_val = clip.sidecar.get("start_seconds")
    end_val = clip.sidecar.get("end_sec")
    if end_val in (None, ""):
        end_val = clip.sidecar.get("end_seconds")
    if start_val not in (None, "") and end_val not in (None, ""):
        try:
            diff = float(end_val) - float(start_val)
            if diff > 0:
                return diff
        except (TypeError, ValueError):
            pass
    if local_video_path is not None and local_video_path.is_file():
        try:
            _, _, dur, _ = _get_probe_video_info()(local_video_path)
            return dur if dur > 0 else None
        except Exception:
            return None
    return None


def _resolve_campaign_platforms(
    requested_platforms: Sequence[str],
    campaign: CampaignBrief | None,
    explicit_platforms: bool,
) -> tuple[str, ...]:
    base = tuple(requested_platforms)
    if campaign is None or not campaign.allowed_platforms or explicit_platforms:
        return base
    allowed_set = {p.strip().lower() for p in campaign.allowed_platforms if p.strip()}
    filtered = tuple(p for p in base if p.strip().lower() in allowed_set)
    return filtered if filtered else base


def _execute_clip_upload_with_policy_gate(
    clip: QueuedClip,
    cfg: AppConfig,
    drive_client: GoogleDriveClient | None,
    requested_platforms: Sequence[str],
    explicit_platforms: bool,
    dry_run: bool,
    youtube_service: Any | None = None,
    http_session: Any | None = None,
) -> tuple[list[PlatformUploadResult], dict[str, Any] | None, list[dict[str, Any]], bool]:
    """Run optional Campaign Policy Judge gate, upload clip, and record campaign submissions."""
    assert cfg.uploader is not None
    campaign = resolve_campaign_for_clip(cfg.campaigns, clip.sidecar)
    effective_platforms = _resolve_campaign_platforms(
        requested_platforms=requested_platforms,
        campaign=campaign,
        explicit_platforms=explicit_platforms,
    )
    already_done = _parse_uploaded_platforms(clip)
    remaining_platforms = tuple(p for p in effective_platforms if p.strip().lower() not in already_done)

    if not remaining_platforms:
        skipped_results = [
            PlatformUploadResult(
                platform=p.strip().lower(),
                clip_id=clip.clip_id,
                success=True,
                dry_run=dry_run,
                status="already_uploaded",
            )
            for p in effective_platforms
        ]
        return skipped_results, None, [], False

    def _run_for_path(local_mp4: Path) -> tuple[list[PlatformUploadResult], dict[str, Any] | None, list[dict[str, Any]], bool]:
        sub_cfg = cfg.editor.subtitles if cfg.editor is not None else None
        prof_enabled = bool(getattr(sub_cfg, "profanity_filter_enabled", True))
        prof_mode = str(getattr(sub_cfg, "profanity_filter_mode", "mask"))
        custom_words = tuple(getattr(sub_cfg, "custom_blocked_words", ()) or ())
        meta = build_upload_metadata(
            video_path=local_mp4,
            sidecar=clip.sidecar,
            brand_name=cfg.brand_name,
            campaign=campaign,
            profanity_enabled=prof_enabled,
            profanity_mode=prof_mode,
            custom_blocked_words=custom_words,
        )
        judgment: dict[str, Any] | None = None
        if campaign is not None:
            duration_s = _resolve_clip_duration_seconds(clip, local_mp4)
            judge_meta: dict[str, Any] = {
                "clip_id": clip.clip_id,
                "title": meta.title,
                "description": meta.description,
                "tags": list(meta.tags),
                "platforms": list(remaining_platforms),
            }
            if duration_s is not None:
                judge_meta["duration_seconds"] = duration_s
            transcript = str(
                clip.sidecar.get("transcript") or clip.sidecar.get("hook_title") or ""
            )
            judgment = evaluate_clip_compliance(
                clip_metadata=judge_meta,
                transcript=transcript,
                campaign=campaign,
                freellm_cfg=cfg.freellm,
                ai_cfg=cfg.ai,
                min_compliance_score=cfg.campaigns.min_compliance_score,
                target_platforms=remaining_platforms,
            )
            if not judgment["passed"]:
                logger.warning(
                    "Blocking auto-upload for campaign clip '%s' (campaign='%s', score=%s): %s",
                    clip.clip_id,
                    campaign.name,
                    judgment["score"],
                    judgment["reason"],
                )
                return [], judgment, [], True

        live_results = upload_to_platforms(
            video_path=local_mp4,
            metadata=meta,
            uploader_cfg=cfg.uploader,
            platforms=remaining_platforms,
            dry_run=dry_run,
            youtube_service=youtube_service,
            http_session=http_session,
            custom_platforms=cfg.custom_platforms,
            profanity_enabled=prof_enabled,
            profanity_mode=prof_mode,
            custom_blocked_words=custom_words,
        )
        by_plat = {r.platform.strip().lower(): r for r in live_results}
        results: list[PlatformUploadResult] = []
        for plat in effective_platforms:
            key = plat.strip().lower()
            if key in by_plat:
                results.append(by_plat[key])
            elif key in already_done:
                results.append(
                    PlatformUploadResult(
                        platform=key,
                        clip_id=clip.clip_id,
                        success=True,
                        dry_run=dry_run,
                        status="already_uploaded",
                    )
                )
        submissions: list[dict[str, Any]] = []
        if campaign is not None and not dry_run:
            for res in results:
                if res.success and res.remote_url:
                    rec = append_campaign_submission(
                        submissions_file=cfg.campaigns.submissions_file,
                        clip_id=clip.clip_id,
                        campaign=campaign,
                        platform=res.platform,
                        published_url=res.remote_url,
                        remote_id=res.remote_id,
                        compliance_score=judgment["score"] if judgment else None,
                        status="ready_to_submit",
                    )
                    submissions.append(rec)
        return results, judgment, submissions, False

    if clip.local_video_path and clip.local_video_path.is_file():
        return _run_for_path(clip.local_video_path)

    if drive_client is not None and clip.drive_video_file_id:
        with tempfile.TemporaryDirectory(prefix="clipforge_upload_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            safe_name = sanitize_filename_component(clip.filename, fallback="clip.mp4", allow_spaces=True)
            local_mp4 = ensure_within_dir(tmp_dir / safe_name, tmp_dir)
            drive_client.download_file(clip.drive_video_file_id, local_mp4)
            return _run_for_path(local_mp4)

    raise FileNotFoundError(f"Clip {clip.clip_id} has neither local_video_path nor drive_video_file_id.")


def _upload_single_queued_clip(
    clip: QueuedClip,
    cfg: AppConfig,
    drive_client: GoogleDriveClient | None,
    platforms: Sequence[str],
    dry_run: bool,
    youtube_service: Any | None = None,
    http_session: Any | None = None,
) -> list[PlatformUploadResult]:
    results, _, _, _ = _execute_clip_upload_with_policy_gate(
        clip=clip,
        cfg=cfg,
        drive_client=drive_client,
        requested_platforms=platforms,
        explicit_platforms=True,
        dry_run=dry_run,
        youtube_service=youtube_service,
        http_session=http_session,
    )
    return results


def _load_pools(
    cfg: AppConfig,
    source: str,
    drive_client: GoogleDriveClient | None,
    local_cclips_dir: Path | None,
    local_pclips_dir: Path | None,
) -> tuple[list[QueuedClip], list[QueuedClip], Path | None, Path | None, Path | None]:
    base_cclips = local_cclips_dir or (cfg.editor.output_dir if cfg.editor else Path("temp/cclips"))
    base_pclips = local_pclips_dir or (base_cclips.parent / "pclips")
    base_uploaded = base_cclips.parent / "uploaded"

    if source == "drive":
        if drive_client is None:
            assert cfg.drive is not None
            drive_client = GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False)
        cclips = list_queued_clips_from_drive(drive_client, "Cclips")
        pclips = list_queued_clips_from_drive(drive_client, "Pclips")
        return cclips, pclips, None, None, None

    cclips = list_queued_clips_from_local(base_cclips, "Cclips")
    pclips = list_queued_clips_from_local(base_pclips, "Pclips")
    return cclips, pclips, base_cclips, base_pclips, base_uploaded


def check_backlog_and_alert(
    cfg: AppConfig,
    source: str = "drive",
    drive_client: GoogleDriveClient | None = None,
    local_pclips_dir: Path | None = None,
    now: datetime | None = None,
    dry_run: bool = False,
    http_session: Any | None = None,
    smtp_factory: Callable[..., Any] | None = None,
) -> tuple[list[AgedBacklogItem], GmailAlertResult | None]:
    """Check Pclips/ for clips aged >= backlog_alert_days and send Gmail alert if needed."""
    _ = http_session
    assert cfg.schedule is not None
    _, pclips, _, _, _ = _load_pools(
        cfg=cfg,
        source=source,
        drive_client=drive_client,
        local_cclips_dir=None,
        local_pclips_dir=local_pclips_dir,
    )
    aged = find_aged_backlog_items(
        pclips,
        max_age_days=cfg.schedule.backlog_alert_days,
        now=now,
    )
    if not aged:
        return [], None

    msg = format_backlog_alert_message(
        aged,
        max_age_days=cfg.schedule.backlog_alert_days,
        brand_name=cfg.brand_name,
    )
    alert_res = send_gmail_alert(
        gmail_cfg=cfg.gmail_alert,
        message=msg,
        aged_count=len(aged),
        brand_name=cfg.brand_name,
        smtp_factory=smtp_factory,
        dry_run=dry_run,
    )
    return aged, alert_res


def run_next_upload_slot(
    cfg: AppConfig,
    source: str = "drive",
    drive_client: GoogleDriveClient | None = None,
    local_cclips_dir: Path | None = None,
    local_pclips_dir: Path | None = None,
    platforms: Sequence[str] | None = None,
    now: datetime | None = None,
    force_window: bool = False,
    dry_run: bool = True,
    youtube_service: Any | None = None,
    http_session: Any | None = None,
    smtp_factory: Callable[..., Any] | None = None,
) -> SlotExecutionReport:
    """Execute the single next 10-minute upload slot (ideal for cron / GitHub Actions)."""
    assert cfg.schedule is not None
    tz = get_timezone(cfg.schedule.timezone)
    now_local = now.astimezone(tz) if now else datetime.now(tz)
    day_str = now_local.date().isoformat()

    if not force_window and not is_after_start_time(now_local, cfg.schedule.upload_start_time):
        return SlotExecutionReport(
            executed=False,
            reason=f"Before upload window start ({cfg.schedule.upload_start_time} {cfg.schedule.timezone}).",
            plan_date=day_str,
        )

    if source == "drive" and drive_client is None:
        assert cfg.drive is not None
        drive_client = GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False)

    direct_upload_dict: dict[str, Any] | None = None
    if source == "drive" and drive_client is not None and cfg.direct_upload.enabled:
        du_report = run_direct_upload(
            cfg,
            drive_client=drive_client,
            platforms_override=platforms,
            dry_run=dry_run,
            youtube_service=youtube_service,
            http_session=http_session,
        )
        direct_upload_dict = du_report.to_dict()

    state_store = _sync_stage3_state_down(cfg, source, drive_client)

    state = SchedulerState(cfg.schedule.state_file)
    total_today, fresh_today, backlog_today = state.counts_for_date(day_str)
    if total_today >= cfg.schedule.daily_upload_cap and direct_upload_dict is None:
        return SlotExecutionReport(
            executed=False,
            reason=f"Daily upload cap reached ({total_today}/{cfg.schedule.daily_upload_cap}).",
            plan_date=day_str,
            uploads_today_after=total_today,
        )

    cclips, pclips, _, pclips_dir, uploaded_dir = _load_pools(
        cfg=cfg,
        source=source,
        drive_client=drive_client,
        local_cclips_dir=local_cclips_dir,
        local_pclips_dir=local_pclips_dir,
    )
    plan = plan_daily_uploads(
        cclips=cclips,
        pclips=pclips,
        schedule_cfg=cfg.schedule,
        fresh_uploaded_today=fresh_today,
        backlog_uploaded_today=backlog_today,
        now=now_local,
    )

    if not plan.scheduled or total_today >= cfg.schedule.daily_upload_cap:
        if direct_upload_dict is not None:
            du_items = direct_upload_dict.get("items") or []
            processed_du = [
                it for it in du_items if it.get("action") in {"uploaded", "dry_run", "partial", "failed"}
            ]
            if processed_du:
                first_du = processed_du[0]
                return SlotExecutionReport(
                    executed=True,
                    reason="dry_run" if dry_run else f"direct_upload_{first_du.get('action', 'uploaded')}",
                    plan_date=day_str,
                    clip_id=str(first_du.get("filename") or first_du.get("drive_file_id") or ""),
                    source_folder=cfg.direct_upload.drive_folder,
                    uploads_today_after=total_today,
                    direct_upload=direct_upload_dict,
                )
            return SlotExecutionReport(
                executed=False,
                reason=f"No pending clips in Cclips/, Pclips/, or {cfg.direct_upload.drive_folder}/.",
                plan_date=day_str,
                uploads_today_after=total_today,
                direct_upload=direct_upload_dict,
            )
        return SlotExecutionReport(
            executed=False,
            reason=(
                f"Daily upload cap reached ({total_today}/{cfg.schedule.daily_upload_cap})."
                if total_today >= cfg.schedule.daily_upload_cap
                else "No clips available in Cclips/ or Pclips/."
            ),
            plan_date=day_str,
            uploads_today_after=total_today,
        )

    next_item = plan.scheduled[0]
    default_platforms = tuple(cfg.schedule.platforms) + tuple(
        cp.id for cp in cfg.custom_platforms if cp.enabled and cp.upload.enabled
    )
    target_platforms = tuple(platforms) if platforms is not None else default_platforms
    platform_results, compliance, submissions, blocked = _execute_clip_upload_with_policy_gate(
        clip=next_item.clip,
        cfg=cfg,
        drive_client=drive_client,
        requested_platforms=target_platforms,
        explicit_platforms=platforms is not None,
        dry_run=dry_run,
        youtube_service=youtube_service,
        http_session=http_session,
    )
    if blocked:
        assert compliance is not None
        return SlotExecutionReport(
            executed=False,
            reason=f"Policy Judge blocked upload (score={compliance['score']}): {compliance['reason']}",
            plan_date=day_str,
            clip_id=next_item.clip.clip_id,
            source_folder=next_item.source_folder,
            uploads_today_after=total_today,
            compliance=compliance,
        )

    already_done = _parse_uploaded_platforms(next_item.clip)
    any_success, all_configured_succeeded, completed_platforms = _summarize_upload_completion(
        platform_results, already_done
    )
    delete_after_upload, permanent_delete = _resolve_upload_deletion_policy(cfg, source, drive_client)
    clip_history_file = (
        cfg.moments.clip_history_file
        if (cfg.moments and cfg.moments.clip_history_file is not None)
        else (cfg.schedule.state_file.parent / "clip_history.json")
    )

    executed_platforms = tuple(r.platform for r in platform_results) or target_platforms
    if not dry_run:
        if any_success:
            _record_partial_platforms(
                next_item.clip,
                completed_platforms=completed_platforms,
                drive_client=drive_client,
            )
        if all_configured_succeeded:
            state.record_upload(
                day_str=day_str,
                clip_id=next_item.clip.clip_id,
                source_folder=next_item.source_folder,
                platforms=executed_platforms,
                dry_run=dry_run,
            )
            _sync_stage3_state_up(cfg, state_store, dry_run=dry_run)
            _mark_clip_uploaded(
                next_item.clip,
                drive_client=drive_client,
                local_uploaded_dir=uploaded_dir,
                delete_after_upload=delete_after_upload,
                permanent_delete=permanent_delete,
                clip_history_file=clip_history_file,
                completed_platforms=completed_platforms,
            )

    uploads_after = total_today + (1 if (all_configured_succeeded and not dry_run) else 0)
    overflow_moved = 0
    if plan.overflow_to_pclips and all_configured_succeeded and uploads_after >= cfg.schedule.daily_upload_cap:
        overflow_moved = move_overflow_clips_to_pclips(
            overflow_clips=plan.overflow_to_pclips,
            drive_client=drive_client if source == "drive" else None,
            local_pclips_dir=pclips_dir,
            queued_at=now_local.astimezone(timezone.utc),
            dry_run=dry_run,
        )

    _sync_stage3_state_up(cfg, state_store, dry_run=dry_run)

    alert_res: GmailAlertResult | None = None
    if plan.aged_backlog:
        msg = format_backlog_alert_message(
            plan.aged_backlog,
            max_age_days=cfg.schedule.backlog_alert_days,
            brand_name=cfg.brand_name,
        )
        alert_res = send_gmail_alert(
            gmail_cfg=cfg.gmail_alert,
            message=msg,
            aged_count=len(plan.aged_backlog),
            brand_name=cfg.brand_name,
            smtp_factory=smtp_factory,
            dry_run=dry_run,
        )

    slot_reason = (
        "dry_run"
        if dry_run
        else (
            "uploaded"
            if all_configured_succeeded
            else ("partial_platform_failure" if any_success else "all_platforms_failed")
        )
    )
    return SlotExecutionReport(
        executed=True,
        reason=slot_reason,
        plan_date=day_str,
        clip_id=next_item.clip.clip_id,
        source_folder=next_item.source_folder,
        uploads_today_after=uploads_after,
        platform_results=platform_results,
        overflow_moved_count=overflow_moved,
        alert_result=alert_res,
        compliance=compliance,
        campaign_submissions=submissions,
        direct_upload=direct_upload_dict,
    )


def run_daily_upload_batch(
    cfg: AppConfig,
    source: str = "drive",
    drive_client: GoogleDriveClient | None = None,
    local_cclips_dir: Path | None = None,
    local_pclips_dir: Path | None = None,
    platforms: Sequence[str] | None = None,
    now: datetime | None = None,
    force_window: bool = False,
    wait_cadence: bool = False,
    sleep_fn: Callable[[float], None] = time.sleep,
    dry_run: bool = True,
    youtube_service: Any | None = None,
    http_session: Any | None = None,
    smtp_factory: Callable[..., Any] | None = None,
) -> DailyRunReport:
    """Execute today's full 6-clip upload batch (10-min cadence) + Pclips overflow + 7-day alert."""
    assert cfg.schedule is not None
    tz = get_timezone(cfg.schedule.timezone)
    now_local = now.astimezone(tz) if now else datetime.now(tz)
    day_str = now_local.date().isoformat()

    if not force_window and not is_after_start_time(now_local, cfg.schedule.upload_start_time):
        empty_plan = DailyUploadPlan(
            plan_date=day_str,
            daily_cap=cfg.schedule.daily_upload_cap,
            already_uploaded_today=0,
            remaining_cap=cfg.schedule.daily_upload_cap,
            scheduled=[],
            overflow_to_pclips=[],
            aged_backlog=[],
        )
        return DailyRunReport(
            plan=empty_plan,
            slot_reports=[],
            overflow_moved_count=0,
            alert_result=None,
        )

    if source == "drive" and drive_client is None:
        assert cfg.drive is not None
        drive_client = GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False)

    state_store = _sync_stage3_state_down(cfg, source, drive_client)
    direct_upload_dict: dict[str, Any] | None = None
    if source == "drive" and drive_client is not None and cfg.direct_upload.enabled:
        du_report = run_direct_upload(
            cfg,
            drive_client=drive_client,
            platforms_override=platforms,
            dry_run=dry_run,
            youtube_service=youtube_service,
            http_session=http_session,
        )
        direct_upload_dict = du_report.to_dict()
    delete_after_upload, permanent_delete = _resolve_upload_deletion_policy(cfg, source, drive_client)
    clip_history_file = (
        cfg.moments.clip_history_file
        if (cfg.moments and cfg.moments.clip_history_file is not None)
        else (cfg.schedule.state_file.parent / "clip_history.json")
    )

    state = SchedulerState(cfg.schedule.state_file)
    total_today, fresh_today, backlog_today = state.counts_for_date(day_str)

    cclips, pclips, _, pclips_dir, uploaded_dir = _load_pools(
        cfg=cfg,
        source=source,
        drive_client=drive_client,
        local_cclips_dir=local_cclips_dir,
        local_pclips_dir=local_pclips_dir,
    )
    plan = plan_daily_uploads(
        cclips=cclips,
        pclips=pclips,
        schedule_cfg=cfg.schedule,
        fresh_uploaded_today=fresh_today,
        backlog_uploaded_today=backlog_today,
        now=now_local,
    )

    default_platforms = tuple(cfg.schedule.platforms) + tuple(
        cp.id for cp in cfg.custom_platforms if cp.enabled and cp.upload.enabled
    )
    target_platforms = tuple(platforms) if platforms is not None else default_platforms
    slot_reports: list[SlotExecutionReport] = []
    completed_in_batch = 0

    for idx, item in enumerate(plan.scheduled):
        if idx > 0 and wait_cadence and cfg.schedule.upload_interval_minutes > 0:
            sleep_fn(cfg.schedule.upload_interval_minutes * 60.0)

        platform_results, compliance, submissions, blocked = _execute_clip_upload_with_policy_gate(
            clip=item.clip,
            cfg=cfg,
            drive_client=drive_client,
            requested_platforms=target_platforms,
            explicit_platforms=platforms is not None,
            dry_run=dry_run,
            youtube_service=youtube_service,
            http_session=http_session,
        )
        if blocked:
            assert compliance is not None
            slot_reports.append(
                SlotExecutionReport(
                    executed=False,
                    reason=f"Policy Judge blocked upload (score={compliance['score']}): {compliance['reason']}",
                    plan_date=day_str,
                    clip_id=item.clip.clip_id,
                    source_folder=item.source_folder,
                    uploads_today_after=total_today + completed_in_batch,
                    compliance=compliance,
                )
            )
            continue

        already_done = _parse_uploaded_platforms(item.clip)
        any_success, all_configured_succeeded, completed_platforms = _summarize_upload_completion(
            platform_results, already_done
        )
        executed_platforms = tuple(r.platform for r in platform_results) or target_platforms
        if not dry_run:
            if any_success:
                _record_partial_platforms(
                    item.clip,
                    completed_platforms=completed_platforms,
                    drive_client=drive_client,
                )
            if all_configured_succeeded:
                state.record_upload(
                    day_str=day_str,
                    clip_id=item.clip.clip_id,
                    source_folder=item.source_folder,
                    platforms=executed_platforms,
                    dry_run=dry_run,
                )
                _mark_clip_uploaded(
                    item.clip,
                    drive_client=drive_client,
                    local_uploaded_dir=uploaded_dir,
                    delete_after_upload=delete_after_upload,
                    permanent_delete=permanent_delete,
                    clip_history_file=clip_history_file,
                    completed_platforms=completed_platforms,
                )
            if any_success or all_configured_succeeded:
                _sync_stage3_state_up(cfg, state_store, dry_run=dry_run)
        if all_configured_succeeded or dry_run:
            completed_in_batch += 1
        total_now = total_today + completed_in_batch
        batch_reason = (
            "dry_run"
            if dry_run
            else (
                "uploaded"
                if all_configured_succeeded
                else ("partial_platform_failure" if any_success else "all_platforms_failed")
            )
        )
        slot_reports.append(
            SlotExecutionReport(
                executed=True,
                reason=batch_reason,
                plan_date=day_str,
                clip_id=item.clip.clip_id,
                source_folder=item.source_folder,
                uploads_today_after=total_now,
                platform_results=platform_results,
                compliance=compliance,
                campaign_submissions=submissions,
            )
        )

    overflow_moved = move_overflow_clips_to_pclips(
        overflow_clips=plan.overflow_to_pclips,
        drive_client=drive_client if source == "drive" else None,
        local_pclips_dir=pclips_dir,
        queued_at=now_local.astimezone(timezone.utc),
        dry_run=dry_run,
    )

    alert_res: GmailAlertResult | None = None
    if plan.aged_backlog:
        msg = format_backlog_alert_message(
            plan.aged_backlog,
            max_age_days=cfg.schedule.backlog_alert_days,
            brand_name=cfg.brand_name,
        )
        alert_res = send_gmail_alert(
            gmail_cfg=cfg.gmail_alert,
            message=msg,
            aged_count=len(plan.aged_backlog),
            brand_name=cfg.brand_name,
            smtp_factory=smtp_factory,
            dry_run=dry_run,
        )

    _sync_stage3_state_up(cfg, state_store, dry_run=dry_run)

    return DailyRunReport(
        plan=plan,
        slot_reports=slot_reports,
        overflow_moved_count=overflow_moved,
        alert_result=alert_res,
        direct_upload=direct_upload_dict,
    )


def run_edit_window(
    cfg: AppConfig,
    now: datetime | None = None,
    force_window: bool = False,
    upload_drive: bool = True,
    dry_run: bool = False,
    drive_client: GoogleDriveClient | None = None,
) -> dict[str, Any]:
    """Run the 5:00 AM daily pipeline: scan -> download/chunk -> moments -> Top-6 -> edit -> Cclips/."""
    assert cfg.schedule is not None and cfg.moments is not None and cfg.drive is not None and cfg.editor is not None
    tz = get_timezone(cfg.schedule.timezone)
    now_local = now.astimezone(tz) if now else datetime.now(tz)

    if not force_window and not is_after_start_time(now_local, cfg.schedule.edit_start_time):
        return {
            "executed": False,
            "reason": f"Before edit window start ({cfg.schedule.edit_start_time} {cfg.schedule.timezone}).",
            "date": now_local.date().isoformat(),
        }

    videos = scan_channels_sequentially(
        channels=cfg.channels,
        scanner_config=cfg.scanner,
        cookies_file=cfg.download.cookies_file,
        download_config=cfg.download,
    )
    video_campaign_map: dict[str, CampaignBrief] = {}
    if cfg.campaigns.enabled:
        known_urls = {
            (ch.source_url or "").strip().lower() for ch in cfg.channels if ch.enabled and ch.source_url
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

    if dry_run:
        return {
            "executed": True,
            "dry_run": True,
            "date": now_local.date().isoformat(),
            "videos_found": len(videos),
            "videos": [{"channel": v.channel_name, "video_id": v.video_id, "title": v.title} for v in videos],
        }

    client = drive_client or (
        GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False) if upload_drive else None
    )

    extracted_clips = []
    for video in videos:
        linked_campaign = video_campaign_map.get(video.video_id) or resolve_campaign_for_clip(
            cfg.campaigns,
            sidecar={
                "source_url": video.url,
                "channel_id": video.channel_id,
                "video_id": video.video_id,
            },
        )
        eff_campaign = linked_campaign
        if (
            linked_campaign is not None
            and cfg.editor.branding.enabled
            and cfg.editor.branding.end_card_enabled
            and cfg.editor.branding.end_card_seconds > 0
        ):
            adjusted_max = linked_campaign.max_seconds - float(cfg.editor.branding.end_card_seconds)
            if adjusted_max >= linked_campaign.min_seconds:
                eff_campaign = replace(linked_campaign, max_seconds=adjusted_max)

        local_video: Path | None = None
        chunk_res = None
        try:
            local_video = download_video(
                url=video.url,
                download_config=cfg.download,
                channel_id=video.channel_id,
                scanner_config=cfg.scanner,
            )
            chunk_res = split_into_chunks(
                video_path=local_video,
                chunks_dir=cfg.download.chunks_dir,
                chunk_duration_seconds=cfg.download.chunk_duration_seconds,
            )
            running_offset = 0.0
            for chunk in chunk_res.chunks:
                clips = extract_best_moments(
                    chunk_path=chunk,
                    moments_cfg=cfg.moments,
                    freellm_cfg=cfg.freellm,
                    ai_cfg=cfg.ai,
                    channel_name=video.channel_name,
                    channel_id=video.channel_id,
                    video_id=video.video_id,
                    video_title=video.title,
                    source_url=video.url,
                    chunk_offset_seconds=running_offset,
                    drive_client=client,
                    campaign=eff_campaign,
                )
                extracted_clips.extend(clips)
                if upload_drive and client is not None:
                    for c in clips:
                        client.upload_clip_with_metadata(c, folder="Aclips")
                try:
                    running_offset += get_video_duration(chunk)
                except Exception:
                    running_offset += float(cfg.download.chunk_duration_seconds)
        finally:
            if chunk_res is not None:
                for chunk in getattr(chunk_res, "chunks", ()):
                    chunk_p = Path(chunk)
                    if local_video is None or chunk_p != Path(local_video):
                        try:
                            chunk_p.unlink(missing_ok=True)
                        except OSError:
                            pass
            if local_video is not None:
                try:
                    Path(local_video).unlink(missing_ok=True)
                except OSError:
                    pass

    if upload_drive and client is not None:
        selection = select_top_clips_from_drive(
            drive_client=client,
            top_k=cfg.drive.top_k,
            target_clip_seconds=cfg.moments.target_clip_seconds,
            tag_selected_on_drive=True,
            deduplicate_clips=cfg.moments.deduplicate_clips,
            dedup_overlap_ratio=cfg.moments.dedup_overlap_ratio,
            clip_history_file=cfg.moments.clip_history_file,
            local_stage_dirs=[
                cfg.editor.output_dir,
                cfg.editor.output_dir.parent / "pclips",
                cfg.editor.output_dir.parent / "uploaded",
            ],
            commit_history=False,
        )
    else:
        selection = select_top_clips_from_local(
            clips_dir=cfg.moments.clips_dir,
            top_k=cfg.drive.top_k,
            target_clip_seconds=cfg.moments.target_clip_seconds,
            deduplicate_clips=cfg.moments.deduplicate_clips,
            dedup_overlap_ratio=cfg.moments.dedup_overlap_ratio,
            clip_history_file=cfg.moments.clip_history_file,
            commit_history=False,
        )

    edited_ids: list[str] = []
    for ranked in selection.selected:
        clip_rec = ranked.clip
        if upload_drive and client is not None and clip_rec.drive_file_id:
            with tempfile.TemporaryDirectory(prefix="clipforge_editwin_") as tmp_dir_str:
                tmp_dir = Path(tmp_dir_str)
                safe_name = sanitize_filename_component(clip_rec.filename, fallback="clip.mp4", allow_spaces=True)
                raw_mp4 = ensure_within_dir(tmp_dir / safe_name, tmp_dir)
                client.download_file(clip_rec.drive_file_id, raw_mp4)
                raw_meta: Path | None = None
                sidecar_data: dict[str, Any] = {}
                if clip_rec.drive_metadata_file_id:
                    raw_meta = ensure_within_dir(tmp_dir / f"{raw_mp4.stem}.json", tmp_dir)
                    client.download_file(clip_rec.drive_metadata_file_id, raw_meta)
                    try:
                        sidecar_data = json.loads(raw_meta.read_text(encoding="utf-8"))
                    except Exception:
                        sidecar_data = {}
                camp = resolve_campaign_for_clip(cfg.campaigns, sidecar_data)
                edited = _get_edit_clip()(
                    clip_path=raw_mp4,
                    editor_cfg=cfg.editor,
                    metadata_path=raw_meta,
                    drive_client=client,
                    upload_to_drive=True,
                    campaign=camp,
                    channels=cfg.channels,
                )
        else:
            local_mp4 = (
                Path(clip_rec.local_clip_path)
                if clip_rec.local_clip_path and Path(clip_rec.local_clip_path).is_file()
                else (cfg.moments.clips_dir / clip_rec.filename)
            )
            if not local_mp4.is_file():
                continue
            local_meta = (
                Path(clip_rec.local_metadata_path)
                if clip_rec.local_metadata_path and Path(clip_rec.local_metadata_path).is_file()
                else local_mp4.with_suffix(".json")
            )
            sidecar_data = {}
            if local_meta.is_file():
                try:
                    sidecar_data = json.loads(local_meta.read_text(encoding="utf-8"))
                except Exception:
                    sidecar_data = {}
            camp = resolve_campaign_for_clip(cfg.campaigns, sidecar_data)
            edited = _get_edit_clip()(
                clip_path=local_mp4,
                editor_cfg=cfg.editor,
                metadata_path=local_meta if local_meta.is_file() else None,
                drive_client=client,
                upload_to_drive=upload_drive and client is not None,
                campaign=camp,
                channels=cfg.channels,
            )
        edited_ids.append(edited.clip_id)
        if cfg.moments.deduplicate_clips and cfg.moments.clip_history_file is not None:
            c_start = clip_rec.start_sec if clip_rec.start_sec is not None else clip_rec.start_seconds
            c_end = clip_rec.end_sec if clip_rec.end_sec is not None else clip_rec.end_seconds
            if clip_rec.video_id and c_end > c_start:
                record_clips_in_history(
                    cfg.moments.clip_history_file,
                    [
                        ClipHistoryEntry(
                            video_id=clip_rec.video_id,
                            start_sec=c_start,
                            end_sec=c_end,
                            clip_name=clip_rec.clip_id,
                            created_at=datetime.now(timezone.utc).isoformat(),
                            stage="selected",
                        )
                    ],
                )

    return {
        "executed": True,
        "dry_run": False,
        "date": now_local.date().isoformat(),
        "videos_found": len(videos),
        "raw_clips_extracted": len(extracted_clips),
        "top_selected": len(selection.selected),
        "edited_clip_ids": edited_ids,
    }


from clipforge.scheduler.pipeline_stages import (  # noqa: E402
    run_stage1_ingest,
    stage2_finalize,
    stage2_plan,
    stage2_worker,
)
