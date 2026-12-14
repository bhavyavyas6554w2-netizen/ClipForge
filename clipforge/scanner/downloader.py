"""Video downloader using yt-dlp with optional Netscape cookies.txt support."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import yt_dlp

from clipforge.config import DEFAULT_FORMAT_SPEC, DownloadConfig, ScannerConfig

logger = logging.getLogger(__name__)

_LEGACY_DEFAULT_FORMAT_SPEC = (
    "bv*[vcodec^=avc1][ext=mp4]+ba[language^=en][format_note*=original][ext=m4a]/"
    "bv*[vcodec^=avc1][ext=mp4]+ba[language^=en][ext=m4a]/"
    "bv*[vcodec^=avc1][ext=mp4]+ba[format_note*=original][ext=m4a]/"
    "bv*[vcodec^=avc1][ext=mp4]+ba[ext=m4a]/"
    "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b"
)

ENGLISH_STRICT_FORMAT_SPEC = (
    "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=en][format_note*=original][ext=m4a]/"
    "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=en][ext=m4a]/"
    "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=en]/"
    "bestvideo[ext=mp4]+bestaudio[language^=en][ext=m4a]/"
    "bestvideo[ext=mp4]+bestaudio[language^=en]/"
    "bestvideo+bestaudio[language^=en]/"
    "best[language^=en][ext=mp4]/"
    "best[language^=en]"
)

UNKNOWN_LANG_SAFE_FALLBACK_SPEC = (
    "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=?en][ext=m4a]/"
    "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=?en]/"
    "bestvideo[ext=mp4]+bestaudio[language^=?en][ext=m4a]/"
    "bestvideo[ext=mp4]+bestaudio[language^=?en]/"
    "bestvideo+bestaudio[language^=?en]/"
    "best[language^=?en][ext=mp4]/"
    "best[language^=?en]"
)

ANY_LANGUAGE_FORMAT_SPEC = (
    "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[format_note*=original][ext=m4a]/"
    "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[ext=m4a]/"
    "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio/"
    "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
    "bestvideo[ext=mp4]+bestaudio/"
    "bestvideo+bestaudio/"
    "best[ext=mp4]/"
    "best"
)


def build_format_selector(
    download_config: DownloadConfig,
    scanner_config: ScannerConfig | None = None,
) -> str:
    """Build yt-dlp format selector honoring English-only & AI-dub audio preferences."""
    eff_scanner = scanner_config or ScannerConfig()
    configured = (download_config.format_spec or "").strip()
    is_default = not configured or configured in {DEFAULT_FORMAT_SPEC, _LEGACY_DEFAULT_FORMAT_SPEC}

    if not eff_scanner.english_only:
        return ANY_LANGUAGE_FORMAT_SPEC if is_default else configured

    if is_default:
        if eff_scanner.allow_unknown_language:
            return f"{ENGLISH_STRICT_FORMAT_SPEC}/{UNKNOWN_LANG_SAFE_FALLBACK_SPEC}"
        return ENGLISH_STRICT_FORMAT_SPEC

    if "[language" in configured:
        return configured

    if eff_scanner.allow_unknown_language:
        return f"{ENGLISH_STRICT_FORMAT_SPEC}/{configured}"
    return ENGLISH_STRICT_FORMAT_SPEC


def download_video(
    url: str,
    download_config: DownloadConfig,
    channel_id: str | None = None,
    overwrite: bool = False,
    scanner_config: ScannerConfig | None = None,
) -> Path:
    """Download a video or VOD (YouTube, Kick, Twitch, custom URL) as MP4 and return the path."""
    safe_channel_id = (
        re.sub(r"[^a-zA-Z0-9._-]+", "_", channel_id.strip()).strip("_")
        if channel_id
        else ""
    )
    target_dir = (
        download_config.output_dir / safe_channel_id
        if safe_channel_id
        else download_config.output_dir
    )
    target_dir.mkdir(parents=True, exist_ok=True)

    js_runtimes = {rt: {} for rt in download_config.js_runtimes} or {"node": {}}
    format_selector = build_format_selector(download_config, scanner_config=scanner_config)

    ydl_opts: dict[str, Any] = {
        "format": format_selector,
        "format_sort": list(download_config.format_sort),
        "merge_output_format": download_config.merge_output_format,
        "js_runtimes": js_runtimes,
        "outtmpl": str(target_dir / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "retries": 3,
        "fragment_retries": 3,
        "overwrites": overwrite,
        "quiet": False,
        "no_warnings": False,
    }

    if download_config.cookies_file is not None:
        if download_config.cookies_file.is_file():
            logger.info("Using cookies file: %s", download_config.cookies_file)
            ydl_opts["cookiefile"] = str(download_config.cookies_file)
        else:
            logger.debug(
                "Configured cookies file does not exist (%s); proceeding without cookies.",
                download_config.cookies_file,
            )

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if not info:
            raise RuntimeError(f"yt-dlp returned no metadata for {url}")

        video_id = str(info.get("id") or "video")
        expected_mp4 = target_dir / f"{video_id}.{download_config.merge_output_format}"

        if expected_mp4.is_file() and expected_mp4.stat().st_size > 0 and not overwrite:
            logger.info("Using existing download: %s", expected_mp4)
            return expected_mp4

        info = ydl.extract_info(url, download=True)
        prepared = Path(ydl.prepare_filename(info))
        merged = prepared.with_suffix(f".{download_config.merge_output_format}")

        if merged.is_file() and merged.stat().st_size > 0:
            return merged
        if prepared.is_file() and prepared.stat().st_size > 0:
            return prepared
        if expected_mp4.is_file() and expected_mp4.stat().st_size > 0:
            return expected_mp4

        raise FileNotFoundError(
            f"Download completed for {url}, but output file was not found in {target_dir}"
        )
