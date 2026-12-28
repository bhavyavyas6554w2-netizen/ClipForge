"""Per-video timestamp deduplication across local history, stage folders, and Google Drive."""

from __future__ import annotations

import contextlib
import json
import logging
import math
import os
import re
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterator, Mapping, Sequence

from clipforge.scanner.chunker import get_video_duration

if TYPE_CHECKING:
    from clipforge.storage.gdrive import GoogleDriveClient

logger = logging.getLogger(__name__)

_CHUNK_PART_RE = re.compile(r"^(?P<prefix>.+)_part(?P<index>\d+)$", re.IGNORECASE)
_STAGE_FOLDERS_ALL = ("Aclips", "Cclips", "Pclips", "Uploaded")
_STAGE_FOLDERS_SELECTED = ("Cclips", "Pclips", "Uploaded")


@dataclass(frozen=True)
class ClipHistoryEntry:
    """Recorded clip timestamp range used for per-video deduplication."""

    video_id: str
    start_sec: float
    end_sec: float
    clip_name: str = ""
    created_at: str = ""
    stage: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "video_id": self.video_id,
            "start_sec": round(float(self.start_sec), 3),
            "end_sec": round(float(self.end_sec), 3),
            "clip_name": self.clip_name,
            "created_at": self.created_at,
        }
        if self.stage:
            payload["stage"] = self.stage
        return payload


def _to_float(value: Any) -> float | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def parse_history_entry(
    data: Mapping[str, Any],
    default_clip_name: str = "",
    default_stage: str = "",
) -> ClipHistoryEntry | None:
    """Parse a ClipHistoryEntry from clip_history.json, sidecar JSON, or Drive appProperties."""
    video_id = str(data.get("video_id") or "").strip()
    if not video_id:
        return None

    raw_start = data.get("start_sec")
    if raw_start is None or raw_start == "":
        raw_start = data.get("start_seconds")
    raw_end = data.get("end_sec")
    if raw_end is None or raw_end == "":
        raw_end = data.get("end_seconds")

    start_sec = _to_float(raw_start)
    end_sec = _to_float(raw_end)
    if start_sec is None or end_sec is None or end_sec <= start_sec:
        return None

    clip_name = str(
        data.get("clip_name") or data.get("clip_id") or default_clip_name
    ).strip()
    created_at = str(data.get("created_at") or "").strip()
    stage = str(data.get("stage") or default_stage).strip().lower()
    return ClipHistoryEntry(
        video_id=video_id,
        start_sec=round(start_sec, 3),
        end_sec=round(end_sec, 3),
        clip_name=clip_name,
        created_at=created_at,
        stage=stage,
    )


def infer_chunk_offset_seconds(
    chunk_path: Path,
    default_chunk_duration_seconds: float = 3600.0,
) -> float:
    """Infer cumulative video offset in seconds for *_partNNN.mp4 chunk files."""
    match = _CHUNK_PART_RE.match(chunk_path.stem)
    if not match:
        return 0.0
    part_idx = int(match.group("index"))
    if part_idx <= 0:
        return 0.0

    prefix = match.group("prefix")
    offset = 0.0
    for idx in range(part_idx):
        sibling = chunk_path.parent / f"{prefix}_part{idx:03d}{chunk_path.suffix}"
        if sibling.is_file():
            try:
                offset += get_video_duration(sibling)
                continue
            except Exception:
                pass
        offset += float(default_chunk_duration_seconds)
    return round(offset, 3)


def is_duplicate_clip(
    video_id: str,
    start_sec: float,
    end_sec: float,
    history: Sequence[ClipHistoryEntry | Mapping[str, Any]],
    overlap_ratio: float = 0.5,
) -> bool:
    """Return True if [start_sec, end_sec] overlaps an existing clip for video_id."""
    vid = str(video_id or "").strip()
    if not vid or not history:
        return False

    cand_start = _to_float(start_sec)
    cand_end = _to_float(end_sec)
    if cand_start is None or cand_end is None or cand_end <= cand_start:
        return False
    cand_dur = cand_end - cand_start
    threshold = max(0.0, min(1.0, float(overlap_ratio)))

    for item in history:
        if isinstance(item, ClipHistoryEntry):
            e_vid = item.video_id
            e_start = item.start_sec
            e_end = item.end_sec
        else:
            parsed = parse_history_entry(item)
            if parsed is None:
                continue
            e_vid = parsed.video_id
            e_start = parsed.start_sec
            e_end = parsed.end_sec

        if e_vid != vid:
            continue

        if abs(cand_start - e_start) < 1e-3 and abs(cand_end - e_end) < 1e-3:
            return True

        inter = min(cand_end, e_end) - max(cand_start, e_start)
        if inter > 0 and cand_dur > 0 and (inter / cand_dur) >= (threshold - 1e-9):
            return True

    return False


def load_clip_history_file(history_file: Path | None) -> list[ClipHistoryEntry]:
    """Load persisted clip history entries from temp/clip_history.json (if present)."""
    if history_file is None or not Path(history_file).is_file():
        return []
    path = Path(history_file)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Could not parse clip history file %s: %s", path, exc)
        return []

    raw_items: list[Any]
    if isinstance(raw, list):
        raw_items = raw
    elif isinstance(raw, dict) and isinstance(raw.get("clips"), list):
        raw_items = raw["clips"]
    else:
        return []

    entries: list[ClipHistoryEntry] = []
    for item in raw_items:
        if isinstance(item, dict):
            parsed = parse_history_entry(item)
            if parsed is not None:
                entries.append(parsed)
    return entries


_HISTORY_LOCK_GUARD = threading.Lock()
_HISTORY_LOCKS: dict[Path, threading.RLock] = {}
_HISTORY_LOCK_DEPTH: dict[Path, int] = {}


def _get_history_lock(path: Path) -> threading.RLock:
    resolved = path.resolve()
    with _HISTORY_LOCK_GUARD:
        lock = _HISTORY_LOCKS.get(resolved)
        if lock is None:
            lock = threading.RLock()
            _HISTORY_LOCKS[resolved] = lock
        return lock


@contextlib.contextmanager
def _interprocess_history_lock(path: Path, timeout_seconds: float = 10.0) -> Iterator[None]:
    """Serialize read-modify-write across threads and local processes (re-entrant per thread)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    resolved = path.resolve()
    lock_path = path.with_name(f".{path.name}.lock")
    with _get_history_lock(path):
        depth = _HISTORY_LOCK_DEPTH.get(resolved, 0)
        if depth > 0:
            _HISTORY_LOCK_DEPTH[resolved] = depth + 1
            try:
                yield
            finally:
                _HISTORY_LOCK_DEPTH[resolved] = depth
            return

        deadline = time.monotonic() + max(0.5, float(timeout_seconds))
        acquired = False
        while True:
            try:
                fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
                acquired = True
                break
            except FileExistsError:
                try:
                    age = time.time() - lock_path.stat().st_mtime
                    if age > 60.0:
                        lock_path.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.02)
        _HISTORY_LOCK_DEPTH[resolved] = 1
        try:
            yield
        finally:
            _HISTORY_LOCK_DEPTH[resolved] = 0
            if acquired:
                try:
                    lock_path.unlink(missing_ok=True)
                except OSError:
                    pass


def save_clip_history_file(
    history_file: Path,
    entries: Sequence[ClipHistoryEntry],
) -> None:
    """Persist clip history entries atomically to history_file."""
    path = Path(history_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    deduped: dict[tuple[str, float, float, str], ClipHistoryEntry] = {}
    for entry in entries:
        key = (
            entry.video_id,
            round(entry.start_sec, 3),
            round(entry.end_sec, 3),
            entry.clip_name,
        )
        prev = deduped.get(key)
        if prev is None:
            deduped[key] = entry
        else:
            deduped[key] = ClipHistoryEntry(
                video_id=entry.video_id,
                start_sec=entry.start_sec,
                end_sec=entry.end_sec,
                clip_name=entry.clip_name or prev.clip_name,
                created_at=entry.created_at or prev.created_at,
                stage=entry.stage or prev.stage,
            )

    payload_text = json.dumps({"clips": [entry.to_dict() for entry in deduped.values()]}, indent=2, ensure_ascii=False)
    with _interprocess_history_lock(path):
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{path.stem}_",
            suffix=".tmp",
            dir=str(path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload_text)
            os.replace(tmp_name, path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise


def record_clips_in_history(
    history_file: Path | None,
    new_entries: Sequence[ClipHistoryEntry],
) -> list[ClipHistoryEntry]:
    """Append or update entries in clip_history.json and return the updated list."""
    if history_file is None:
        return []
    path = Path(history_file)
    with _interprocess_history_lock(path):
        existing = load_clip_history_file(path)
        combined = list(existing) + list(new_entries)
        save_clip_history_file(path, combined)
        return load_clip_history_file(path)
    if history_file is None:
        return list(new_entries)
    path = Path(history_file)
    with _get_history_lock(path):
        existing = load_clip_history_file(path)
        merged = list(existing) + list(new_entries)
        if new_entries:
            save_clip_history_file(path, merged)
        return merged


def _infer_stage_from_dir(stage_dir: Path) -> str:
    name = stage_dir.name.strip().lower()
    if name in {"aclips", "cclips", "pclips", "uploaded"}:
        return name
    return ""


def load_entries_from_local_stage_dirs(
    stage_dirs: Sequence[Path],
) -> list[ClipHistoryEntry]:
    """Scan local stage directories (Aclips/Cclips/Pclips/Uploaded) for clip JSON sidecars."""
    entries: list[ClipHistoryEntry] = []
    seen_dirs: set[Path] = set()
    for raw_dir in stage_dirs:
        stage_dir = Path(raw_dir).resolve()
        if stage_dir in seen_dirs or not stage_dir.is_dir():
            continue
        seen_dirs.add(stage_dir)
        stage_label = _infer_stage_from_dir(stage_dir)
        for json_path in sorted(stage_dir.rglob("*.json")):
            if json_path.name == "clip_history.json" or (
                json_path.name.startswith("top_") and json_path.name.endswith("_selection.json")
            ):
                continue
            try:
                data = json.loads(json_path.read_text(encoding="utf-8"))
            except Exception as exc:
                logger.debug("Skipping unreadable sidecar %s: %s", json_path, exc)
                continue
            if not isinstance(data, dict):
                continue
            parsed = parse_history_entry(
                data,
                default_clip_name=json_path.stem,
                default_stage=stage_label,
            )
            if parsed is not None:
                entries.append(parsed)
    return entries


def load_entries_from_drive(
    drive_client: GoogleDriveClient,
    folders: Sequence[str] = _STAGE_FOLDERS_ALL,
) -> list[ClipHistoryEntry]:
    """Load known clip ranges from Google Drive stage folders without creating missing folders."""
    entries: list[ClipHistoryEntry] = []
    for folder in folders:
        key = folder.strip().lower()
        folder_id: str | None = None
        if key in getattr(drive_client, "_folder_cache", {}):
            folder_id = drive_client._folder_cache[key]
        else:
            if key in {"aclips", "cclips", "pclips"}:
                folder_name = drive_client._stage_folder_name(key)
            else:
                folder_name = folder
            folder_id = drive_client.find_folder(folder_name)

        if not folder_id:
            continue

        try:
            files = drive_client.list_files(folder_id, order_by="createdTime asc")
        except Exception as exc:
            logger.warning("Failed listing Drive folder '%s' for deduplication: %s", folder, exc)
            continue

        json_files = [
            f
            for f in files
            if f.name.lower().endswith(".json")
            and not (f.name.startswith("top_") and f.name.endswith("_selection.json"))
        ]
        json_by_stem = {Path(jf.name).stem: jf for jf in json_files}

        # Zero-extra-HTTP-call fast path: parse MP4 appProperties returned directly in files.list()
        parsed_stems: set[str] = set()
        for vf in files:
            if not vf.name.lower().endswith(".mp4"):
                continue
            stem = Path(vf.name).stem
            if vf.app_properties:
                parsed = parse_history_entry(
                    vf.app_properties,
                    default_clip_name=stem,
                    default_stage=key,
                )
                if parsed is not None:
                    entries.append(parsed)
                    parsed_stems.add(stem)
                    continue

            jf = json_by_stem.get(stem)
            if jf is not None:
                try:
                    data = drive_client.read_json_file(jf.id)
                except Exception as exc:
                    logger.debug("Skipping unreadable Drive sidecar %s: %s", jf.name, exc)
                    continue
                if isinstance(data, dict):
                    parsed = parse_history_entry(
                        data,
                        default_clip_name=stem,
                        default_stage=key,
                    )
                    if parsed is not None:
                        entries.append(parsed)
                        parsed_stems.add(stem)

        # Fallback for any standalone JSON sidecars without a matching MP4 in the listing
        for stem, jf in json_by_stem.items():
            if stem in parsed_stems:
                continue
            try:
                data = drive_client.read_json_file(jf.id)
            except Exception as exc:
                logger.debug("Skipping unreadable Drive sidecar %s: %s", jf.name, exc)
                continue
            if not isinstance(data, dict):
                continue
            parsed = parse_history_entry(
                data,
                default_clip_name=stem,
                default_stage=key,
            )
            if parsed is not None:
                entries.append(parsed)
                parsed_stems.add(stem)

    return entries


def load_extraction_dedup_history(
    history_file: Path | None,
    local_stage_dirs: Sequence[Path] = (),
    drive_client: GoogleDriveClient | None = None,
) -> list[ClipHistoryEntry]:
    """Collect all previously clipped ranges for moment_extractor deduplication."""
    entries: list[ClipHistoryEntry] = []
    entries.extend(load_clip_history_file(history_file))
    entries.extend(load_entries_from_local_stage_dirs(local_stage_dirs))
    if drive_client is not None:
        entries.extend(load_entries_from_drive(drive_client, folders=_STAGE_FOLDERS_ALL))
    return entries


def load_selection_dedup_history(
    history_file: Path | None,
    local_stage_dirs: Sequence[Path] = (),
    drive_client: GoogleDriveClient | None = None,
    drive_folders: Sequence[str] = _STAGE_FOLDERS_SELECTED,
) -> list[ClipHistoryEntry]:
    """Collect selected/edited/uploaded/historical clip ranges for Top-K selector dedup."""
    entries: list[ClipHistoryEntry] = []
    entries.extend(load_clip_history_file(history_file))
    entries.extend(load_entries_from_local_stage_dirs(local_stage_dirs))
    if drive_client is not None:
        entries.extend(load_entries_from_drive(drive_client, folders=drive_folders))
    return entries
