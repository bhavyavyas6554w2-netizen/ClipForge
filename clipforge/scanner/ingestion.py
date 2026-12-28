"""Resumable per-video ingestion state machine persisted in _clipforge_state/ingestion_state.json."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

RESUMABLE_STATUSES = frozenset({"pending", "in_progress", "paused_quota_cap", "paused_timeout"})


@dataclass
class IngestionVideoState:
    """Tracks multi-run progress across 1.5h parts of a single long video."""

    video_id: str
    url: str
    channel_id: str
    channel_name: str
    platform: str = "youtube"
    title: str = ""
    total_duration_sec: float | None = None
    part_duration_sec: int = 5400
    next_start_sec: float = 0.0
    next_part_index: int = 0
    completed_parts: list[int] = field(default_factory=list)
    status: str = "pending"
    pause_reason: str = ""
    discovered_at: str = ""
    updated_at: str = ""
    campaign_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IngestionVideoState:
        return cls(
            video_id=str(data.get("video_id") or "").strip(),
            url=str(data.get("url") or "").strip(),
            channel_id=str(data.get("channel_id") or "").strip(),
            channel_name=str(data.get("channel_name") or "").strip(),
            platform=str(data.get("platform") or "youtube").strip().lower(),
            title=str(data.get("title") or "").strip(),
            total_duration_sec=(
                float(data["total_duration_sec"])
                if data.get("total_duration_sec") not in (None, "")
                else None
            ),
            part_duration_sec=max(300, int(data.get("part_duration_sec") or 5400)),
            next_start_sec=max(0.0, float(data.get("next_start_sec") or 0.0)),
            next_part_index=max(0, int(data.get("next_part_index") or 0)),
            completed_parts=[int(x) for x in (data.get("completed_parts") or [])],
            status=str(data.get("status") or "pending").strip(),
            pause_reason=str(data.get("pause_reason") or "").strip(),
            discovered_at=str(data.get("discovered_at") or "").strip(),
            updated_at=str(data.get("updated_at") or "").strip(),
            campaign_id=str(data.get("campaign_id") or "").strip(),
        )


class IngestionStateStore:
    """Loads, updates, and persists ingestion_state.json for resumable 24h video processing."""

    def __init__(self, state_file: Path) -> None:
        self.state_file = Path(state_file)
        self.videos: dict[str, IngestionVideoState] = {}
        self.load()

    def load(self) -> None:
        self.videos = {}
        if not self.state_file.is_file():
            return
        try:
            raw = json.loads(self.state_file.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Failed parsing ingestion state %s: %s", self.state_file, exc)
            return
        raw_videos = raw.get("videos") if isinstance(raw, dict) else None
        if not isinstance(raw_videos, dict):
            return
        for vid, item in raw_videos.items():
            if not isinstance(item, dict):
                continue
            item_copy = dict(item)
            item_copy.setdefault("video_id", vid)
            try:
                parsed = IngestionVideoState.from_dict(item_copy)
            except Exception as exc:
                logger.warning("Skipping malformed ingestion state entry '%s': %s", vid, exc)
                continue
            if parsed.video_id:
                self.videos[parsed.video_id] = parsed

    def to_payload(self) -> dict[str, Any]:
        return {
            "version": 1,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "videos": {vid: st.to_dict() for vid, st in self.videos.items()},
        }

    def save(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.to_payload(), indent=2, ensure_ascii=False)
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

    def get(self, video_id: str) -> IngestionVideoState | None:
        return self.videos.get(video_id)

    def is_completed(self, video_id: str) -> bool:
        entry = self.videos.get(video_id)
        return entry is not None and entry.status == "completed"

    def resumable_videos(self) -> list[IngestionVideoState]:
        items = [st for st in self.videos.values() if st.status in RESUMABLE_STATUSES]
        items.sort(key=lambda st: (st.discovered_at or "", st.video_id))
        return items

    def upsert_discovered(
        self,
        *,
        video_id: str,
        url: str,
        channel_id: str,
        channel_name: str,
        platform: str = "youtube",
        title: str = "",
        total_duration_sec: float | None = None,
        part_duration_sec: int = 5400,
        campaign_id: str = "",
        now: datetime | None = None,
    ) -> IngestionVideoState:
        now_iso = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        existing = self.videos.get(video_id)
        if existing is not None:
            if title and not existing.title:
                existing.title = title
            if total_duration_sec is not None and existing.total_duration_sec is None:
                existing.total_duration_sec = total_duration_sec
            if campaign_id and not existing.campaign_id:
                existing.campaign_id = campaign_id
            return existing

        entry = IngestionVideoState(
            video_id=video_id,
            url=url,
            channel_id=channel_id,
            channel_name=channel_name,
            platform=platform,
            title=title,
            total_duration_sec=total_duration_sec,
            part_duration_sec=max(300, int(part_duration_sec)),
            next_start_sec=0.0,
            next_part_index=0,
            status="pending",
            discovered_at=now_iso,
            updated_at=now_iso,
            campaign_id=campaign_id,
        )
        self.videos[video_id] = entry
        return entry

    def mark_part_completed(
        self,
        video_id: str,
        *,
        part_index: int,
        next_start_sec: float,
        total_duration_sec: float | None = None,
        now: datetime | None = None,
    ) -> IngestionVideoState:
        entry = self.videos[video_id]
        if part_index not in entry.completed_parts:
            entry.completed_parts.append(part_index)
        entry.next_part_index = max(entry.next_part_index, part_index + 1)
        entry.next_start_sec = round(max(0.0, float(next_start_sec)), 3)
        if total_duration_sec is not None:
            entry.total_duration_sec = float(total_duration_sec)
        entry.status = "in_progress"
        entry.pause_reason = ""
        entry.updated_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        self.save()
        return entry

    def mark_paused(
        self,
        video_id: str,
        *,
        status: str,
        reason: str = "",
        now: datetime | None = None,
    ) -> IngestionVideoState:
        entry = self.videos[video_id]
        entry.status = status
        entry.pause_reason = reason
        entry.updated_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        self.save()
        return entry

    def mark_completed(
        self,
        video_id: str,
        *,
        total_duration_sec: float | None = None,
        now: datetime | None = None,
    ) -> IngestionVideoState:
        entry = self.videos[video_id]
        if total_duration_sec is not None:
            entry.total_duration_sec = float(total_duration_sec)
        if entry.total_duration_sec is not None:
            entry.next_start_sec = round(entry.total_duration_sec, 3)
        entry.status = "completed"
        entry.pause_reason = ""
        entry.updated_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        self.save()
        return entry

    def prune_old_completed(self, max_age_days: int = 14, now: datetime | None = None) -> int:
        ref = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        cutoff = ref - timedelta(days=max(1, int(max_age_days)))
        to_remove: list[str] = []
        for vid, st in self.videos.items():
            if st.status != "completed" or not st.updated_at:
                continue
            try:
                raw_ts = st.updated_at[:-1] + "+00:00" if st.updated_at.endswith("Z") else st.updated_at
                dt = datetime.fromisoformat(raw_ts)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if dt < cutoff:
                    to_remove.append(vid)
            except Exception:
                continue
        for vid in to_remove:
            self.videos.pop(vid, None)
        if to_remove:
            self.save()
        return len(to_remove)
