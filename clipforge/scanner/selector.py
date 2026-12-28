"""Phase 2 Step 6: Cross-channel Top-6 clip selector from Aclips/."""

from __future__ import annotations

import json
import logging
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from clipforge.scanner.dedup import (
    ClipHistoryEntry,
    is_duplicate_clip,
    load_selection_dedup_history,
    record_clips_in_history,
)
from clipforge.storage.gdrive import DriveFile, GoogleDriveClient

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ClipCandidateRecord:
    """Normalized clip metadata used for cross-channel Top-K ranking."""

    clip_id: str
    filename: str
    channel_name: str
    channel_id: str
    video_id: str
    composite_score: float
    audio_score: float = 0.0
    speech_score: float = 0.0
    llm_score: float | None = None
    duration_seconds: float = 0.0
    start_seconds: float = 0.0
    end_seconds: float = 0.0
    scoring_mode: str = "unknown"
    hook_title: str = ""
    reason: str = ""
    language: str = "unknown"
    drive_file_id: str | None = None
    drive_metadata_file_id: str | None = None
    local_clip_path: str | None = None
    local_metadata_path: str | None = None
    tags: list[str] = field(default_factory=list)
    start_sec: float | None = None
    end_sec: float | None = None


@dataclass(frozen=True)
class RankedClip:
    """A clip assigned a cross-channel selection rank."""

    rank: int
    clip: ClipCandidateRecord


@dataclass(frozen=True)
class SelectionResult:
    """Outcome of cross-channel Top-K selection."""

    selected: list[RankedClip]
    remaining: list[ClipCandidateRecord]
    total_candidates: int
    channels_in_pool: list[str]
    channels_selected: list[str]
    generated_at: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize SelectionResult into a JSON-friendly dictionary."""
        return {
            "generated_at": self.generated_at,
            "total_candidates": self.total_candidates,
            "channels_in_pool": self.channels_in_pool,
            "channels_selected": self.channels_selected,
            "selected": [
                {"rank": item.rank, **asdict(item.clip)} for item in self.selected
            ],
            "remaining": [asdict(item) for item in self.remaining],
        }


def _safe_float(value: Any, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return num if math.isfinite(num) else default


def _safe_optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def rank_clips(
    candidates: list[ClipCandidateRecord],
    top_k: int = 6,
    target_clip_seconds: float = 45.0,
    max_per_channel: int | None = None,
) -> SelectionResult:
    """Rank clips across all channels and return Top-K overall."""
    if top_k < 0:
        raise ValueError("top_k must be non-negative")

    ordered = sorted(
        candidates,
        key=lambda c: (
            -(c.composite_score if math.isfinite(c.composite_score) else -1.0),
            -(c.llm_score if c.llm_score is not None and math.isfinite(c.llm_score) else -1.0),
            -(c.audio_score if math.isfinite(c.audio_score) else -1.0),
            -(c.speech_score if math.isfinite(c.speech_score) else -1.0),
            abs((c.duration_seconds if math.isfinite(c.duration_seconds) else 0.0) - target_clip_seconds),
            c.clip_id,
        ),
    )

    selected_records: list[ClipCandidateRecord] = []
    remaining_records: list[ClipCandidateRecord] = []
    per_channel_counts: dict[str, int] = {}

    for cand in ordered:
        ch_key = cand.channel_id or cand.channel_name
        if len(selected_records) < top_k:
            if max_per_channel is not None and per_channel_counts.get(ch_key, 0) >= max_per_channel:
                remaining_records.append(cand)
                continue
            selected_records.append(cand)
            per_channel_counts[ch_key] = per_channel_counts.get(ch_key, 0) + 1
        else:
            remaining_records.append(cand)

    ranked = [
        RankedClip(rank=idx, clip=clip)
        for idx, clip in enumerate(selected_records, start=1)
    ]

    channels_in_pool = sorted({c.channel_name for c in candidates if c.channel_name})
    channels_selected = sorted({r.clip.channel_name for r in ranked if r.clip.channel_name})

    return SelectionResult(
        selected=ranked,
        remaining=remaining_records,
        total_candidates=len(candidates),
        channels_in_pool=channels_in_pool,
        channels_selected=channels_selected,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


def _record_from_metadata_dict(
    data: dict[str, Any],
    meta_path: Path | None = None,
    drive_video: DriveFile | None = None,
    drive_meta: DriveFile | None = None,
) -> ClipCandidateRecord | None:
    clip_id = str(data.get("clip_id") or "").strip()
    if not clip_id:
        return None
    local_clip = data.get("clip_path")
    filename = (
        drive_video.name
        if drive_video is not None
        else (Path(local_clip).name if local_clip else f"{clip_id}.mp4")
    )
    start_seconds = _safe_float(data.get("start_seconds"), _safe_float(data.get("start_sec"), 0.0))
    end_seconds = _safe_float(data.get("end_seconds"), _safe_float(data.get("end_sec"), 0.0))
    start_sec = _safe_optional_float(data.get("start_sec"))
    if start_sec is None:
        start_sec = start_seconds
    end_sec = _safe_optional_float(data.get("end_sec"))
    if end_sec is None:
        end_sec = end_seconds
    return ClipCandidateRecord(
        clip_id=clip_id,
        filename=filename,
        channel_name=str(data.get("channel_name") or "Unknown"),
        channel_id=str(data.get("channel_id") or "unknown"),
        video_id=str(data.get("video_id") or ""),
        composite_score=_safe_float(data.get("composite_score"), 0.0),
        audio_score=_safe_float(data.get("audio_score"), 0.0),
        speech_score=_safe_float(data.get("speech_score"), 0.0),
        llm_score=_safe_optional_float(data.get("llm_score")),
        duration_seconds=_safe_float(data.get("duration_seconds"), 0.0),
        start_seconds=start_seconds,
        end_seconds=end_seconds,
        scoring_mode=str(data.get("scoring_mode") or "unknown"),
        hook_title=str(data.get("hook_title") or ""),
        reason=str(data.get("reason") or ""),
        language=str(data.get("language") or "unknown"),
        drive_file_id=drive_video.id if drive_video is not None else None,
        drive_metadata_file_id=drive_meta.id if drive_meta is not None else None,
        local_clip_path=str(local_clip) if local_clip else None,
        local_metadata_path=str(meta_path) if meta_path else None,
        tags=[str(t) for t in (data.get("tags") or [])],
        start_sec=start_sec,
        end_sec=end_sec,
    )


def _filter_duplicate_candidates(
    candidates: list[ClipCandidateRecord],
    known_history: Sequence[ClipHistoryEntry],
    overlap_ratio: float,
) -> list[ClipCandidateRecord]:
    """Skip candidates whose (video_id, start_sec, end_sec) overlaps history or earlier picks."""
    ordered = sorted(
        candidates,
        key=lambda c: (
            -c.composite_score,
            -(c.llm_score if c.llm_score is not None else -1.0),
            c.clip_id,
        ),
    )
    kept: list[ClipCandidateRecord] = []
    batch_accepted: list[ClipHistoryEntry] = []

    for cand in ordered:
        vid = (cand.video_id or "").strip()
        c_start = cand.start_sec if cand.start_sec is not None else cand.start_seconds
        c_end = cand.end_sec if cand.end_sec is not None else cand.end_seconds
        if vid and c_end > c_start:
            applicable = [
                entry
                for entry in known_history
                if not (entry.stage == "aclips" and entry.clip_name == cand.clip_id)
            ]
            if is_duplicate_clip(vid, c_start, c_end, applicable, overlap_ratio=overlap_ratio) or is_duplicate_clip(
                vid, c_start, c_end, batch_accepted, overlap_ratio=overlap_ratio
            ):
                logger.info(
                    "Selector skipping duplicate clip '%s' (video_id=%s, [%.2fs-%.2fs]).",
                    cand.clip_id,
                    vid,
                    c_start,
                    c_end,
                )
                continue
            batch_accepted.append(
                ClipHistoryEntry(
                    video_id=vid,
                    start_sec=c_start,
                    end_sec=c_end,
                    clip_name=cand.clip_id,
                    stage="selected",
                )
            )
        kept.append(cand)
    return kept


def _record_selected_in_history(
    history_file: Path | None,
    selected: Sequence[RankedClip],
) -> None:
    if history_file is None or not selected:
        return
    now_iso = datetime.now(timezone.utc).isoformat()
    entries: list[ClipHistoryEntry] = []
    for item in selected:
        c = item.clip
        c_start = c.start_sec if c.start_sec is not None else c.start_seconds
        c_end = c.end_sec if c.end_sec is not None else c.end_seconds
        if c.video_id and c_end > c_start:
            entries.append(
                ClipHistoryEntry(
                    video_id=c.video_id,
                    start_sec=c_start,
                    end_sec=c_end,
                    clip_name=c.clip_id,
                    created_at=now_iso,
                    stage="selected",
                )
            )
    if entries:
        record_clips_in_history(history_file, entries)


def select_top_clips_from_local(
    clips_dir: Path,
    top_k: int = 6,
    target_clip_seconds: float = 45.0,
    max_per_channel: int | None = None,
    manifest_output: Path | None = None,
    deduplicate_clips: bool = True,
    dedup_overlap_ratio: float = 0.5,
    clip_history_file: Path | None = None,
    stage_dirs: Sequence[Path] | None = None,
    commit_history: bool = True,
) -> SelectionResult:
    """Scan local Aclips directory metadata sidecars and select Top-K cross-channel clips."""
    clips_dir = Path(clips_dir)
    candidates: list[ClipCandidateRecord] = []

    if clips_dir.is_dir():
        for meta_path in sorted(clips_dir.rglob("*.json")):
            if meta_path.name.startswith("top_") and meta_path.name.endswith("_selection.json"):
                continue
            try:
                data = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception as exc:
                logger.warning("Skipping unreadable metadata file %s: %s", meta_path, exc)
                continue

            if not isinstance(data, dict) or "clip_id" not in data:
                continue

            expected_mp4 = meta_path.with_suffix(".mp4")
            clip_path_str = data.get("clip_path")
            if not expected_mp4.is_file() and (not clip_path_str or not Path(clip_path_str).is_file()):
                logger.debug("Skipping metadata without MP4: %s", meta_path)
                continue

            if expected_mp4.is_file():
                data["clip_path"] = str(expected_mp4)
            record = _record_from_metadata_dict(data, meta_path=meta_path)
            if record is not None:
                candidates.append(record)

    resolved_history = (
        clip_history_file
        if clip_history_file is not None
        else (clips_dir.parent / "clip_history.json")
    )
    if deduplicate_clips:
        check_dirs = (
            list(stage_dirs)
            if stage_dirs is not None
            else [
                clips_dir.parent / "cclips",
                clips_dir.parent / "pclips",
                clips_dir.parent / "uploaded",
            ]
        )
        known_history = load_selection_dedup_history(
            history_file=resolved_history,
            local_stage_dirs=check_dirs,
        )
        candidates = _filter_duplicate_candidates(
            candidates=candidates,
            known_history=known_history,
            overlap_ratio=dedup_overlap_ratio,
        )

    result = rank_clips(
        candidates=candidates,
        top_k=top_k,
        target_clip_seconds=target_clip_seconds,
        max_per_channel=max_per_channel,
    )
    if deduplicate_clips and commit_history:
        _record_selected_in_history(resolved_history, result.selected)

    if manifest_output is not None:
        manifest_output = Path(manifest_output)
        manifest_output.parent.mkdir(parents=True, exist_ok=True)
        manifest_output.write_text(
            json.dumps(result.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    return result


def select_top_clips_from_drive(
    drive_client: GoogleDriveClient,
    folder: str = "Aclips",
    top_k: int = 6,
    target_clip_seconds: float = 45.0,
    max_per_channel: int | None = None,
    fetch_sidecar_json: bool = True,
    tag_selected_on_drive: bool = False,
    manifest_output: Path | None = None,
    deduplicate_clips: bool = True,
    dedup_overlap_ratio: float = 0.5,
    clip_history_file: Path | None = None,
    local_stage_dirs: Sequence[Path] | None = None,
    commit_history: bool = True,
) -> SelectionResult:
    """List clips in Google Drive Aclips/, rank cross-channel, and return Top-K."""
    files = drive_client.list_files(folder=folder, order_by="createdTime asc")
    mp4_files: list[DriveFile] = []
    json_by_stem: dict[str, DriveFile] = {}

    for f in files:
        lower = f.name.lower()
        if lower.endswith(".mp4"):
            mp4_files.append(f)
        elif lower.endswith(".json"):
            json_by_stem[Path(f.name).stem] = f

    candidates: list[ClipCandidateRecord] = []
    for vf in mp4_files:
        stem = Path(vf.name).stem
        sidecar_file = json_by_stem.get(stem)
        merged_data: dict[str, Any] = dict(vf.app_properties)

        if sidecar_file is not None and (fetch_sidecar_json or "composite_score" not in merged_data):
            try:
                sidecar_json = drive_client.read_json_file(sidecar_file.id)
                if isinstance(sidecar_json, dict):
                    merged_data = {**merged_data, **sidecar_json}
            except Exception as exc:
                logger.warning("Failed reading Drive sidecar %s (%s): %s", sidecar_file.name, sidecar_file.id, exc)

        if "clip_id" not in merged_data:
            merged_data["clip_id"] = stem

        record = _record_from_metadata_dict(
            merged_data,
            drive_video=vf,
            drive_meta=sidecar_file,
        )
        if record is not None:
            candidates.append(record)

    if deduplicate_clips:
        known_history = load_selection_dedup_history(
            history_file=clip_history_file,
            local_stage_dirs=local_stage_dirs or (),
            drive_client=drive_client,
            drive_folders=("Cclips", "Pclips", "Uploaded"),
        )
        candidates = _filter_duplicate_candidates(
            candidates=candidates,
            known_history=known_history,
            overlap_ratio=dedup_overlap_ratio,
        )

    result = rank_clips(
        candidates=candidates,
        top_k=top_k,
        target_clip_seconds=target_clip_seconds,
        max_per_channel=max_per_channel,
    )
    if deduplicate_clips and commit_history and clip_history_file is not None:
        _record_selected_in_history(clip_history_file, result.selected)

    if tag_selected_on_drive:
        for ranked in result.selected:
            if not ranked.clip.drive_file_id:
                continue
            drive_client.update_app_properties(
                ranked.clip.drive_file_id,
                {
                    "selection_status": "selected",
                    "selection_rank": str(ranked.rank),
                },
            )

    if manifest_output is not None:
        manifest_output = Path(manifest_output)
        manifest_output.parent.mkdir(parents=True, exist_ok=True)
        manifest_output.write_text(
            json.dumps(result.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    return result
