"""Shared models and metadata helpers for multi-platform clip uploaders."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class UploadMetadata:
    """Normalized social upload metadata for Shorts / Reels."""

    clip_id: str
    title: str
    description: str
    tags: tuple[str, ...] = ("Shorts", "ClipForge")
    channel_name: str = ""
    video_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PlatformUploadResult:
    """Normalized result from uploading (or dry-running) one clip to one platform."""

    platform: str
    clip_id: str
    success: bool
    dry_run: bool
    remote_id: str | None = None
    remote_url: str | None = None
    status: str = ""
    error: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _truncate_title(title: str, max_len: int = 100) -> str:
    clean = " ".join(title.split()).strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 3].rstrip() + "..."


def build_upload_metadata(
    video_path: Path,
    sidecar: dict[str, Any] | None = None,
    metadata_path: Path | None = None,
    brand_name: str = "ClipForge",
    video_url: str | None = None,
) -> UploadMetadata:
    """Build upload title, caption/description, and tags from an edited clip sidecar."""
    loaded: dict[str, Any] = dict(sidecar or {})
    if not loaded:
        candidate = metadata_path or video_path.with_suffix(".json")
        if candidate.is_file():
            try:
                raw = json.loads(candidate.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    loaded = raw
            except Exception:
                loaded = {}

    clip_id = str(loaded.get("clip_id") or video_path.stem)
    channel_name = str(loaded.get("channel_name") or "").strip()
    hook_title = str(loaded.get("hook_title") or loaded.get("video_title") or clip_id).strip()

    if "#shorts" not in hook_title.lower():
        raw_title = f"{hook_title} #Shorts"
    else:
        raw_title = hook_title
    title = _truncate_title(raw_title, max_len=100)

    raw_tags = loaded.get("tags")
    tags_list: list[str] = []
    if isinstance(raw_tags, list):
        tags_list.extend(str(t).strip().lstrip("#") for t in raw_tags if str(t).strip())
    for base_tag in (brand_name, "Shorts", "Reels", "Gaming"):
        if base_tag not in tags_list:
            tags_list.append(base_tag)

    credit_line = f"Source: {channel_name}" if channel_name else f"Curated by {brand_name}"
    hashtags = " ".join(f"#{t.replace(' ', '')}" for t in tags_list[:8])
    description = f"{hook_title}\n\n{credit_line}\nEdited by {brand_name}\n\n{hashtags}".strip()

    return UploadMetadata(
        clip_id=clip_id,
        title=title,
        description=description,
        tags=tuple(tags_list[:15]),
        channel_name=channel_name,
        video_url=video_url or (str(loaded["video_url"]) if loaded.get("video_url") else None),
    )
