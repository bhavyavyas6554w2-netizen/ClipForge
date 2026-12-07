"""Video downloader using yt-dlp with optional Netscape cookies.txt support."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yt_dlp

from clipforge.config import DownloadConfig

logger = logging.getLogger(__name__)


def download_video(
    url: str,
    download_config: DownloadConfig,
    channel_id: str | None = None,
    overwrite: bool = False,
) -> Path:
    """Download a YouTube video or VOD as MP4 and return the local file path."""
    target_dir = (
        download_config.output_dir / channel_id
        if channel_id
        else download_config.output_dir
    )
    target_dir.mkdir(parents=True, exist_ok=True)

    js_runtimes = {rt: {} for rt in download_config.js_runtimes} or {"node": {}}

    ydl_opts: dict[str, Any] = {
        "format": download_config.format_spec,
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
