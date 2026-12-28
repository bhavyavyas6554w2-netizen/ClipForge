"""Multi-platform upload dispatcher across YouTube Shorts, Instagram Reels, and Facebook Reels."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from clipforge.config import CustomPlatformConfig, UploaderConfig
from clipforge.security import redact_secrets
from clipforge.uploader.custom_api import upload_to_custom_platform
from clipforge.uploader.facebook import upload_to_facebook_reels
from clipforge.uploader.instagram import upload_to_instagram_reels
from clipforge.uploader.models import PlatformUploadResult, UploadMetadata
from clipforge.uploader.youtube import upload_to_youtube_shorts

SUPPORTED_PLATFORMS = ("youtube", "instagram", "facebook")


def normalize_platforms(
    platforms: Sequence[str] | None,
    custom_platforms: Sequence[CustomPlatformConfig] | None = None,
) -> tuple[str, ...]:
    """Validate and deduplicate target upload platform names (built-in + enabled custom)."""
    custom_by_id = {cp.id.lower(): cp for cp in (custom_platforms or ())}
    if not platforms:
        enabled_custom = tuple(
            cp.id.lower()
            for cp in (custom_platforms or ())
            if cp.enabled and cp.upload.enabled and cp.id.lower() not in SUPPORTED_PLATFORMS
        )
        return SUPPORTED_PLATFORMS + enabled_custom

    out: list[str] = []
    for raw in platforms:
        key = str(raw).strip().lower()
        if key not in SUPPORTED_PLATFORMS and key not in custom_by_id:
            valid = ", ".join(list(SUPPORTED_PLATFORMS) + sorted(custom_by_id.keys()))
            raise ValueError(f"Unsupported upload platform '{raw}'. Expected one of: {valid}")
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
    custom_platforms: Sequence[CustomPlatformConfig] | None = None,
    profanity_enabled: bool = True,
    profanity_mode: str = "mask",
    custom_blocked_words: Sequence[str] = (),
) -> list[PlatformUploadResult]:
    """Upload one edited clip sequentially to built-in and enabled custom platforms."""
    custom_by_id = {cp.id.lower(): cp for cp in (custom_platforms or ())}
    targets = normalize_platforms(platforms, custom_platforms=custom_platforms)
    custom_tuple = tuple(str(w) for w in custom_blocked_words if str(w).strip())
    results: list[PlatformUploadResult] = []

    for platform in targets:
        if platform == "youtube":
            try:
                res = upload_to_youtube_shorts(
                    video_path=video_path,
                    metadata=metadata,
                    uploader_cfg=uploader_cfg,
                    service=youtube_service,
                    dry_run=dry_run,
                    allow_interactive_oauth=allow_interactive_oauth,
                    profanity_enabled=profanity_enabled,
                    profanity_mode=profanity_mode,
                    custom_blocked_words=custom_tuple,
                )
            except (FileNotFoundError, RuntimeError, ValueError) as exc:
                res = PlatformUploadResult(
                    platform="youtube",
                    clip_id=metadata.clip_id,
                    success=False,
                    dry_run=dry_run,
                    status="missing_credentials",
                    error=redact_secrets(str(exc)),
                )
        elif platform == "instagram":
            res = upload_to_instagram_reels(
                video_path=video_path,
                metadata=metadata,
                uploader_cfg=uploader_cfg,
                session=http_session,
                dry_run=dry_run,
                profanity_enabled=profanity_enabled,
                profanity_mode=profanity_mode,
                custom_blocked_words=custom_tuple,
            )
        elif platform == "facebook":
            res = upload_to_facebook_reels(
                video_path=video_path,
                metadata=metadata,
                uploader_cfg=uploader_cfg,
                session=http_session,
                dry_run=dry_run,
                profanity_enabled=profanity_enabled,
                profanity_mode=profanity_mode,
                custom_blocked_words=custom_tuple,
            )
        else:
            res = upload_to_custom_platform(
                video_path=video_path,
                metadata=metadata,
                platform_cfg=custom_by_id[platform],
                request_timeout_seconds=uploader_cfg.request_timeout_seconds,
                session=http_session,
                dry_run=dry_run,
            )
        results.append(res)

    return results
