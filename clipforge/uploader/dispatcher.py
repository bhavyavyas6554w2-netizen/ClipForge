"""Multi-platform upload dispatcher across YouTube Shorts, Instagram Reels, and Facebook Reels."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from clipforge.config import UploaderConfig
from clipforge.uploader.facebook import upload_to_facebook_reels
from clipforge.uploader.instagram import upload_to_instagram_reels
from clipforge.uploader.models import PlatformUploadResult, UploadMetadata
from clipforge.uploader.youtube import upload_to_youtube_shorts

SUPPORTED_PLATFORMS = ("youtube", "instagram", "facebook")


def normalize_platforms(platforms: Sequence[str] | None) -> tuple[str, ...]:
    """Validate and deduplicate target upload platform names."""
    if not platforms:
        return SUPPORTED_PLATFORMS
    out: list[str] = []
    for raw in platforms:
        key = str(raw).strip().lower()
        if key not in SUPPORTED_PLATFORMS:
            raise ValueError(
                f"Unsupported upload platform '{raw}'. Expected one of: {', '.join(SUPPORTED_PLATFORMS)}"
            )
        if key not in out:
            out.append(key)
    return tuple(out)


def upload_to_platforms(
    video_path: Path,
    metadata: UploadMetadata,
    uploader_cfg: UploaderConfig,
    platforms: Sequence[str] | None = None,
    dry_run: bool = False,
    youtube_service: Any | None = None,
    http_session: Any | None = None,
    allow_interactive_oauth: bool = False,
) -> list[PlatformUploadResult]:
    """Upload one edited clip sequentially to all requested social platforms."""
    targets = normalize_platforms(platforms)
    results: list[PlatformUploadResult] = []

    for platform in targets:
        if platform == "youtube":
            res = upload_to_youtube_shorts(
                video_path=video_path,
                metadata=metadata,
                uploader_cfg=uploader_cfg,
                service=youtube_service,
                dry_run=dry_run,
                allow_interactive_oauth=allow_interactive_oauth,
            )
        elif platform == "instagram":
            res = upload_to_instagram_reels(
                video_path=video_path,
                metadata=metadata,
                uploader_cfg=uploader_cfg,
                session=http_session,
                dry_run=dry_run,
            )
        else:
            res = upload_to_facebook_reels(
                video_path=video_path,
                metadata=metadata,
                uploader_cfg=uploader_cfg,
                session=http_session,
                dry_run=dry_run,
            )
        results.append(res)

    return results
