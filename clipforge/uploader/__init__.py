"""ClipForge uploader module (Phase 4: YouTube Shorts, Instagram Reels, Facebook Reels)."""

from clipforge.uploader.custom_api import upload_to_custom_platform
from clipforge.uploader.direct_upload import (
    DirectUploadItemResult,
    DirectUploadReport,
    compute_drive_file_fingerprint,
    humanize_video_filename,
    resolve_direct_upload_metadata,
    run_direct_upload,
)
from clipforge.uploader.dispatcher import SUPPORTED_PLATFORMS, normalize_platforms, upload_to_platforms
from clipforge.uploader.facebook import upload_to_facebook_reels
from clipforge.uploader.instagram import resolve_instagram_video_url, upload_to_instagram_reels
from clipforge.uploader.models import PlatformUploadResult, UploadMetadata, build_upload_metadata
from clipforge.uploader.youtube import (
    YOUTUBE_UPLOAD_SCOPES,
    build_youtube_service,
    load_youtube_credentials,
    upload_to_youtube_shorts,
)

__all__ = [
    "DirectUploadItemResult",
    "DirectUploadReport",
    "PlatformUploadResult",
    "SUPPORTED_PLATFORMS",
    "UploadMetadata",
    "YOUTUBE_UPLOAD_SCOPES",
    "build_upload_metadata",
    "build_youtube_service",
    "compute_drive_file_fingerprint",
    "humanize_video_filename",
    "load_youtube_credentials",
    "normalize_platforms",
    "resolve_direct_upload_metadata",
    "resolve_instagram_video_url",
    "run_direct_upload",
    "upload_to_custom_platform",
    "upload_to_facebook_reels",
    "upload_to_instagram_reels",
    "upload_to_platforms",
    "upload_to_youtube_shorts",
]
