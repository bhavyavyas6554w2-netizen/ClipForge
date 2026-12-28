"""Phase 4: YouTube Shorts uploader using YouTube Data API v3 resumable MediaFileUpload."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from clipforge.config import UploaderConfig
from clipforge.security import redact_secrets, write_private_text
from clipforge.uploader.models import PlatformUploadResult, UploadMetadata
from clipforge.utils.profanity import sanitize_hashtags, sanitize_text

logger = logging.getLogger(__name__)

YOUTUBE_UPLOAD_SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
DEFAULT_UPLOAD_CHUNK_SIZE = 5 * 1024 * 1024


def load_youtube_credentials(
    uploader_cfg: UploaderConfig,
    scopes: list[str] | None = None,
    allow_interactive_oauth: bool = True,
) -> Credentials:
    """Load or refresh OAuth2 user credentials for YouTube Data API v3 uploads."""
    effective_scopes = scopes or YOUTUBE_UPLOAD_SCOPES
    token_path = uploader_cfg.youtube_token_file
    secrets_path = uploader_cfg.youtube_client_secrets_file

    creds: Credentials | None = None
    if token_path.is_file():
        creds = Credentials.from_authorized_user_file(str(token_path), effective_scopes)

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        logger.info("Refreshing expired YouTube OAuth token: %s", token_path)
        creds.refresh(Request())
        write_private_text(token_path, creds.to_json())
        return creds

    if not secrets_path.is_file():
        raise FileNotFoundError(
            f"YouTube OAuth client secrets file not found: {secrets_path}. "
            "Set YOUTUBE_CLIENT_SECRETS_FILE in .env."
        )

    secrets_info = json.loads(secrets_path.read_text(encoding="utf-8"))
    if secrets_info.get("type") == "service_account":
        raise ValueError(
            "YouTube Data API v3 uploads require OAuth2 user credentials, not a Google service account JSON."
        )

    if not allow_interactive_oauth:
        raise RuntimeError(
            f"No valid YouTube OAuth token at {token_path} and interactive OAuth is disabled."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(secrets_path), effective_scopes)
    creds = flow.run_local_server(port=0)
    write_private_text(token_path, creds.to_json())
    return creds


def build_youtube_service(
    uploader_cfg: UploaderConfig,
    allow_interactive_oauth: bool = True,
) -> Any:
    """Build and return a YouTube Data API v3 service client."""
    creds = load_youtube_credentials(
        uploader_cfg=uploader_cfg,
        allow_interactive_oauth=allow_interactive_oauth,
    )
    return build("youtube", "v3", credentials=creds)


def upload_to_youtube_shorts(
    video_path: Path,
    metadata: UploadMetadata,
    uploader_cfg: UploaderConfig,
    service: Any | None = None,
    dry_run: bool = False,
    allow_interactive_oauth: bool = False,
    profanity_enabled: bool = True,
    profanity_mode: str = "mask",
    custom_blocked_words: tuple[str, ...] = (),
) -> PlatformUploadResult:
    """Upload an edited 9:16 MP4 clip as a YouTube Short (or simulate in dry-run mode)."""
    video_path = Path(video_path)
    if not video_path.is_file():
        return PlatformUploadResult(
            platform="youtube",
            clip_id=metadata.clip_id,
            success=False,
            dry_run=dry_run,
            status="missing_file",
            error=f"Video file not found: {video_path}",
        )

    clean_title = (
        sanitize_text(
            metadata.title,
            enabled=profanity_enabled,
            mode=profanity_mode,
            custom_blocked_words=custom_blocked_words,
        )
        or metadata.clip_id
    )
    if len(clean_title) > 100:
        clean_title = clean_title[:97].rstrip() + "..."
    clean_description = sanitize_text(
        metadata.description,
        enabled=profanity_enabled,
        mode=profanity_mode,
        custom_blocked_words=custom_blocked_words,
        preserve_newlines=True,
    )
    clean_tags = [
        h.lstrip("#")
        for h in sanitize_hashtags(
            metadata.tags,
            enabled=profanity_enabled,
            mode=profanity_mode,
            custom_blocked_words=custom_blocked_words,
        )
    ]

    body = {
        "snippet": {
            "title": clean_title,
            "description": clean_description,
            "tags": clean_tags,
            "categoryId": uploader_cfg.youtube_category_id,
        },
        "status": {
            "privacyStatus": uploader_cfg.youtube_privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }

    if dry_run:
        logger.info("[DRY-RUN] YouTube Shorts upload prepared for %s (%s)", metadata.clip_id, video_path.name)
        return PlatformUploadResult(
            platform="youtube",
            clip_id=metadata.clip_id,
            success=True,
            dry_run=True,
            remote_id=f"dryrun_yt_{metadata.clip_id}",
            remote_url=f"https://youtube.com/shorts/dryrun_yt_{metadata.clip_id}",
            status="dry_run",
            details={
                "video_path": str(video_path),
                "size_bytes": video_path.stat().st_size,
                "body": body,
            },
        )

    media: MediaFileUpload | None = None
    try:
        try:
            yt_service = service or build_youtube_service(
                uploader_cfg=uploader_cfg,
                allow_interactive_oauth=allow_interactive_oauth,
            )
        except (FileNotFoundError, RuntimeError, ValueError) as exc:
            safe_err = redact_secrets(str(exc))
            logger.error("YouTube credentials/setup failed for %s: %s", metadata.clip_id, safe_err)
            return PlatformUploadResult(
                platform="youtube",
                clip_id=metadata.clip_id,
                success=False,
                dry_run=False,
                status="missing_credentials",
                error=safe_err,
            )
        media = MediaFileUpload(
            str(video_path),
            mimetype="video/mp4",
            chunksize=DEFAULT_UPLOAD_CHUNK_SIZE,
            resumable=True,
        )
        request = yt_service.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
        )
        response: dict[str, Any] | None = None
        while response is None:
            status, response = request.next_chunk()
            if status:
                logger.info("YouTube upload %s: %d%%", metadata.clip_id, int(status.progress() * 100))

        video_id = str((response or {}).get("id") or "")
        if not video_id:
            return PlatformUploadResult(
                platform="youtube",
                clip_id=metadata.clip_id,
                success=False,
                dry_run=False,
                status="api_error",
                error=f"YouTube videos.insert returned no video ID: {response}",
            )

        return PlatformUploadResult(
            platform="youtube",
            clip_id=metadata.clip_id,
            success=True,
            dry_run=False,
            remote_id=video_id,
            remote_url=f"https://youtube.com/shorts/{video_id}",
            status="uploaded",
            details={"privacy_status": uploader_cfg.youtube_privacy_status},
        )
    except Exception as exc:
        safe_err = redact_secrets(str(exc))
        logger.error("YouTube upload failed for %s: %s", metadata.clip_id, safe_err)
        return PlatformUploadResult(
            platform="youtube",
            clip_id=metadata.clip_id,
            success=False,
            dry_run=False,
            status="failed",
            error=safe_err,
        )
    finally:
        fd = getattr(media, "_fd", None)
        if fd is not None and not fd.closed:
            fd.close()
