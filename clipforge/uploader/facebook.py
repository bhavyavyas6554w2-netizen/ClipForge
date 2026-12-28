"""Phase 4: Facebook Page Reels uploader using the Meta Reels 3-step Graph API."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import requests

from clipforge.config import UploaderConfig
from clipforge.security import redact_secrets, validate_http_url
from clipforge.uploader.models import PlatformUploadResult, UploadMetadata
from clipforge.utils.profanity import sanitize_text

logger = logging.getLogger(__name__)

GRAPH_BASE_URL = "https://graph.facebook.com"


def upload_to_facebook_reels(
    video_path: Path,
    metadata: UploadMetadata,
    uploader_cfg: UploaderConfig,
    session: Any | None = None,
    dry_run: bool = False,
    profanity_enabled: bool = True,
    profanity_mode: str = "mask",
    custom_blocked_words: tuple[str, ...] = (),
) -> PlatformUploadResult:
    """Upload a local 9:16 MP4 clip to Facebook Page Reels (start -> binary upload -> finish)."""
    video_path = Path(video_path)
    if not video_path.is_file():
        return PlatformUploadResult(
            platform="facebook",
            clip_id=metadata.clip_id,
            success=False,
            dry_run=dry_run,
            status="missing_file",
            error=f"Video file not found: {video_path}",
        )

    size_bytes = video_path.stat().st_size
    api_ver = uploader_cfg.facebook_graph_api_version
    page_id = uploader_cfg.facebook_page_id or "<PAGE_ID>"
    safe_description = sanitize_text(
        metadata.description,
        enabled=profanity_enabled,
        mode=profanity_mode,
        custom_blocked_words=custom_blocked_words,
        preserve_newlines=True,
    )

    if dry_run:
        logger.info("[DRY-RUN] Facebook Reels upload prepared for %s (%s)", metadata.clip_id, video_path.name)
        return PlatformUploadResult(
            platform="facebook",
            clip_id=metadata.clip_id,
            success=True,
            dry_run=True,
            remote_id=f"dryrun_fb_{metadata.clip_id}",
            status="dry_run",
            details={
                "endpoint": f"{GRAPH_BASE_URL}/{api_ver}/{page_id}/video_reels",
                "file_size": size_bytes,
                "description": safe_description,
            },
        )

    if not uploader_cfg.facebook_access_token or not uploader_cfg.facebook_page_id:
        return PlatformUploadResult(
            platform="facebook",
            clip_id=metadata.clip_id,
            success=False,
            dry_run=False,
            status="missing_credentials",
            error="FACEBOOK_ACCESS_TOKEN and FACEBOOK_PAGE_ID must be set in .env.",
        )

    http = session or requests
    timeout = uploader_cfg.request_timeout_seconds
    token = uploader_cfg.facebook_access_token
    fb_page = uploader_cfg.facebook_page_id
    reels_endpoint = f"{GRAPH_BASE_URL}/{api_ver}/{fb_page}/video_reels"
    auth_headers = {"Authorization": f"Bearer {token}"}

    try:
        start_resp = http.post(
            reels_endpoint,
            headers=auth_headers,
            data={"upload_phase": "start"},
            timeout=timeout,
        )
        start_resp.raise_for_status()
        start_data = start_resp.json() or {}
        video_id = str(start_data.get("video_id") or "")
        upload_url = str(start_data.get("upload_url") or "")
        if not video_id or not upload_url:
            return PlatformUploadResult(
                platform="facebook",
                clip_id=metadata.clip_id,
                success=False,
                dry_run=False,
                status="api_error",
                error=f"Facebook upload_phase=start returned invalid payload: {redact_secrets(str(start_data), [token])}",
            )
        upload_url = validate_http_url(upload_url, require_https=True)

        with video_path.open("rb") as fh:
            upload_resp = http.post(
                upload_url,
                headers={
                    "Authorization": f"OAuth {token}",
                    "offset": "0",
                    "file_size": str(size_bytes),
                },
                data=fh,
                timeout=timeout,
            )
        upload_resp.raise_for_status()

        finish_resp = http.post(
            reels_endpoint,
            headers=auth_headers,
            data={
                "upload_phase": "finish",
                "video_id": video_id,
                "video_state": "PUBLISHED",
                "description": safe_description,
            },
            timeout=timeout,
        )
        finish_resp.raise_for_status()
        finish_data = finish_resp.json() or {}
        ok = isinstance(finish_data, dict) and finish_data.get("success") is True
        return PlatformUploadResult(
            platform="facebook",
            clip_id=metadata.clip_id,
            success=ok,
            dry_run=False,
            remote_id=video_id,
            remote_url=f"https://www.facebook.com/reel/{video_id}",
            status="uploaded" if ok else "api_error",
            error=None if ok else f"Facebook finish failed: {redact_secrets(str(finish_data), [token])}",
            details={"finish_response": finish_data},
        )
    except Exception as exc:
        safe_err = redact_secrets(str(exc), [token])
        logger.error("Facebook Reels upload failed for %s: %s", metadata.clip_id, safe_err)
        return PlatformUploadResult(
            platform="facebook",
            clip_id=metadata.clip_id,
            success=False,
            dry_run=False,
            status="failed",
            error=safe_err,
        )
