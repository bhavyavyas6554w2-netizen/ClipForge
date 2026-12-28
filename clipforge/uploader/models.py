"""Shared models and metadata helpers for multi-platform clip uploaders."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Sequence

from clipforge.utils.profanity import sanitize_hashtags, sanitize_text

if TYPE_CHECKING:
    from clipforge.campaigns.models import CampaignBrief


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
    campaign: CampaignBrief | None = None,
    *,
    profanity_enabled: bool = True,
    profanity_mode: str = "mask",
    custom_blocked_words: Sequence[str] = (),
) -> UploadMetadata:
    """Build brand-safe upload title, caption/description, and tags from an edited clip sidecar."""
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

    from clipforge.editor.branding import clean_creator_name, resolve_creator_name

    clip_id = str(loaded.get("clip_id") or video_path.stem)
    channel_name = clean_creator_name(loaded.get("channel_name")) or resolve_creator_name(loaded)
    raw_hook = str(loaded.get("hook_title") or loaded.get("video_title") or clip_id).strip()
    hook_title = (
        sanitize_text(
            raw_hook,
            enabled=profanity_enabled,
            mode=profanity_mode,
            custom_blocked_words=custom_blocked_words,
        )
        or clip_id
    )

    if "#shorts" not in hook_title.lower():
        raw_title = f"{hook_title} #Shorts"
    else:
        raw_title = hook_title
    title = _truncate_title(
        sanitize_text(
            raw_title,
            enabled=profanity_enabled,
            mode=profanity_mode,
            custom_blocked_words=custom_blocked_words,
        ),
        max_len=100,
    )

    raw_tags = loaded.get("tags")
    candidate_tags: list[str] = []
    if campaign is not None:
        candidate_tags.extend(str(t) for t in campaign.required_hashtags)
    if isinstance(raw_tags, list):
        candidate_tags.extend(str(t) for t in raw_tags)
    candidate_tags.extend((brand_name, "Shorts", "Reels", "Gaming"))

    safe_hashtags = sanitize_hashtags(
        candidate_tags,
        enabled=profanity_enabled,
        mode=profanity_mode,
        custom_blocked_words=custom_blocked_words,
    )
    tags_list = [h.lstrip("#").replace(" ", "") for h in safe_hashtags]

    credit_line = f"Source: {channel_name}" if channel_name else f"Curated by {brand_name}"
    hashtags = " ".join(f"#{t}" for t in tags_list[:10])
    raw_body = f"{hook_title}\n\n{credit_line}\nEdited by {brand_name}\n\n{hashtags}".strip()

    if campaign is not None and campaign.required_caption_prefix.strip():
        prefix = campaign.required_caption_prefix.strip()
        if not raw_body.lower().startswith(prefix.lower()):
            raw_body = f"{prefix} {raw_body}".strip()

    body_text = sanitize_text(
        raw_body,
        enabled=profanity_enabled,
        mode=profanity_mode,
        custom_blocked_words=custom_blocked_words,
        preserve_newlines=True,
    )

    return UploadMetadata(
        clip_id=clip_id,
        title=title,
        description=body_text,
        tags=tuple(tags_list[:15]),
        channel_name=channel_name,
        video_url=video_url or (str(loaded["video_url"]) if loaded.get("video_url") else None),
    )
