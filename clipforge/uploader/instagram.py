"""Phase 4: Instagram Reels uploader using the Meta Instagram Graph API."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Callable

import requests

from clipforge.config import UploaderConfig
from clipforge.security import redact_secrets, validate_http_url
from clipforge.uploader.models import PlatformUploadResult, UploadMetadata
from clipforge.utils.profanity import sanitize_text

logger = logging.getLogger(__name__)

GRAPH_BASE_URL = "https://graph.facebook.com"


def resolve_instagram_video_url(
    video_path: Path,
    metadata: UploadMetadata,
    uploader_cfg: UploaderConfig,
) -> str | None:
    """Resolve a public HTTPS video_url required by Instagram Graph API Reels ingestion."""
    if metadata.video_url:
        return metadata.video_url
    if uploader_cfg.public_video_base_url:
        base = uploader_cfg.public_video_base_url.rstrip("/")
        return f"{base}/{video_path.name}"
    return None


def upload_to_instagram_reels(
    video_path: Path,
    metadata: UploadMetadata,
    uploader_cfg: UploaderConfig,
    session: Any | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    poll_interval_seconds: float = 5.0,
    max_poll_attempts: int = 24,
    dry_run: bool = False,
    profanity_enabled: bool = True,
    profanity_mode: str = "mask",
    custom_blocked_words: tuple[str, ...] = (),
) -> PlatformUploadResult:
    """Publish a Reel via Instagram Graph API (/media -> status poll -> /media_publish)."""
    video_path = Path(video_path)
    if not video_path.is_file():
        return PlatformUploadResult(
            platform="instagram",
            clip_id=metadata.clip_id,
            success=False,
            dry_run=dry_run,
            status="missing_file",
            error=f"Video file not found: {video_path}",
        )

    video_url = resolve_instagram_video_url(video_path, metadata, uploader_cfg)
    api_ver = uploader_cfg.instagram_graph_api_version
    ig_user_id = uploader_cfg.instagram_ig_user_id or "<IG_USER_ID>"
    safe_caption = sanitize_text(
        metadata.description,
        enabled=profanity_enabled,
        mode=profanity_mode,
        custom_blocked_words=custom_blocked_words,
        preserve_newlines=True,
    )

    if dry_run:
        preview_url = video_url or f"https://example.invalid/clips/{video_path.name}"
        logger.info("[DRY-RUN] Instagram Reels upload prepared for %s", metadata.clip_id)
        return PlatformUploadResult(
            platform="instagram",
            clip_id=metadata.clip_id,
            success=True,
            dry_run=True,
            remote_id=f"dryrun_ig_{metadata.clip_id}",
            status="dry_run",
            details={
                "endpoint": f"{GRAPH_BASE_URL}/{api_ver}/{ig_user_id}/media",
                "media_type": "REELS",
                "video_url": preview_url,
                "caption": safe_caption,
                "public_url_configured": bool(video_url),
            },
        )

    if not uploader_cfg.instagram_access_token or not uploader_cfg.instagram_ig_user_id:
        return PlatformUploadResult(
            platform="instagram",
            clip_id=metadata.clip_id,
            success=False,
            dry_run=False,
            status="missing_credentials",
            error="INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_IG_USER_ID must be set in .env.",
        )

    if not video_url:
        return PlatformUploadResult(
            platform="instagram",
            clip_id=metadata.clip_id,
            success=False,
            dry_run=False,
            status="missing_public_url",
            error=(
                "Instagram Reels Graph API requires a public video_url. "
                "Set PUBLIC_VIDEO_BASE_URL in .env or pass video_url in UploadMetadata."
            ),
        )

    try:
        safe_video_url = validate_http_url(video_url)
    except ValueError as exc:
        return PlatformUploadResult(
            platform="instagram",
            clip_id=metadata.clip_id,
            success=False,
            dry_run=False,
            status="invalid_video_url",
            error=f"Invalid Instagram Reels video_url: {exc}",
        )

    http = session or requests
    timeout = uploader_cfg.request_timeout_seconds
    token = uploader_cfg.instagram_access_token
    ig_id = uploader_cfg.instagram_ig_user_id
    auth_headers = {"Authorization": f"Bearer {token}"}

    try:
        create_resp = http.post(
            f"{GRAPH_BASE_URL}/{api_ver}/{ig_id}/media",
            headers=auth_headers,
            data={
                "media_type": "REELS",
                "video_url": safe_video_url,
                "caption": safe_caption,
                "share_to_feed": "true",
            },
            timeout=timeout,
        )
        create_resp.raise_for_status()
        creation_id = str((create_resp.json() or {}).get("id") or "")
        if not creation_id:
            return PlatformUploadResult(
                platform="instagram",
                clip_id=metadata.clip_id,
                success=False,
                dry_run=False,
                status="api_error",
                error=f"Instagram /media returned no creation id: {redact_secrets(create_resp.text, [token])}",
            )

        status_code = "IN_PROGRESS"
        for _ in range(max_poll_attempts):
            poll_resp = http.get(
                f"{GRAPH_BASE_URL}/{api_ver}/{creation_id}",
                headers=auth_headers,
                params={"fields": "status_code,status"},
                timeout=timeout,
            )
            poll_resp.raise_for_status()
            poll_data = poll_resp.json() or {}
            status_code = str(poll_data.get("status_code") or "").upper()
            if status_code == "FINISHED":
                break
            if status_code in {"ERROR", "EXPIRED"}:
                safe_poll = redact_secrets(str(poll_data), [token])
                return PlatformUploadResult(
                    platform="instagram",
                    clip_id=metadata.clip_id,
                    success=False,
                    dry_run=False,
                    status="container_error",
                    error=f"Instagram container {creation_id} failed: {safe_poll}",
                )
            sleep_fn(poll_interval_seconds)

        if status_code != "FINISHED":
            return PlatformUploadResult(
                platform="instagram",
                clip_id=metadata.clip_id,
                success=False,
                dry_run=False,
                status="timeout",
                error=f"Instagram container {creation_id} did not finish processing (last status={status_code}).",
            )

        pub_resp = http.post(
            f"{GRAPH_BASE_URL}/{api_ver}/{ig_id}/media_publish",
            headers=auth_headers,
            data={"creation_id": creation_id},
            timeout=timeout,
        )
        pub_resp.raise_for_status()
        media_id = str((pub_resp.json() or {}).get("id") or "")
        return PlatformUploadResult(
            platform="instagram",
            clip_id=metadata.clip_id,
            success=bool(media_id),
            dry_run=False,
            remote_id=media_id or None,
            status="uploaded" if media_id else "api_error",
            error=None if media_id else f"media_publish returned no id: {redact_secrets(pub_resp.text, [token])}",
            details={"creation_id": creation_id},
        )
    except Exception as exc:
        safe_err = redact_secrets(str(exc), [token])
        logger.error("Instagram Reels upload failed for %s: %s", metadata.clip_id, safe_err)
        return PlatformUploadResult(
            platform="instagram",
            clip_id=metadata.clip_id,
            success=False,
            dry_run=False,
            status="failed",
            error=safe_err,
        )
