"""Sequential YouTube 24h scanner using channel RSS feeds and yt-dlp metadata."""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
import yt_dlp

from clipforge.config import ChannelConfig, ScannerConfig

logger = logging.getLogger(__name__)

ATOM_NS = "{http://www.w3.org/2005/Atom}"
YT_NS = "{http://www.youtube.com/xml/schemas/2015}"
YOUTUBE_RSS_TEMPLATE = "https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


@dataclass(frozen=True)
class RssEntry:
    """Lightweight entry parsed from a YouTube channel Atom RSS feed."""

    video_id: str
    title: str
    url: str
    published_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ScannedVideo:
    """Verified eligible upload or ended livestream detected within the lookback window."""

    channel_name: str
    channel_id: str
    video_id: str
    title: str
    url: str
    live_status: str
    was_live: bool
    duration_seconds: float | None
    published_at: datetime
    effective_at: datetime
    is_short: bool = False
    has_english_audio_track: bool = False
    language: str | None = None


@dataclass(frozen=True)
class LanguageDecision:
    """Result of evaluating video and audio-track language metadata."""

    allowed: bool
    has_english_audio_track: bool
    language: str | None
    skip_reason: str | None = None


def _normalize_language_tag(raw: Any) -> str | None:
    if raw is None:
        return None
    tag = str(raw).strip()
    if not tag or tag.lower() in {"none", "null", "und", "unknown"}:
        return None
    return tag


def _is_english_language(tag: str | None) -> bool:
    return bool(tag and tag.lower().startswith("en"))


def _is_audio_format(fmt: dict[str, Any]) -> bool:
    acodec = fmt.get("acodec")
    vcodec = fmt.get("vcodec")
    if acodec is not None:
        return str(acodec).strip().lower() != "none"
    if vcodec is not None:
        return str(vcodec).strip().lower() == "none"
    if fmt.get("height") is not None or fmt.get("width") is not None:
        return fmt.get("abr") is not None or fmt.get("asr") is not None
    return True


def evaluate_video_language(
    info: dict[str, Any],
    scanner_config: ScannerConfig,
) -> LanguageDecision:
    """Evaluate whether a candidate video satisfies English-only / AI-dub language rules."""
    info_lang = _normalize_language_tag(info.get("language"))

    audio_langs: list[str] = []
    other_format_langs: list[str] = []
    for fmt in info.get("formats") or []:
        if not isinstance(fmt, dict):
            continue
        fmt_lang = _normalize_language_tag(fmt.get("language"))
        if not fmt_lang:
            continue
        if _is_audio_format(fmt):
            if fmt_lang not in audio_langs:
                audio_langs.append(fmt_lang)
        elif fmt_lang not in other_format_langs:
            other_format_langs.append(fmt_lang)

    has_english_audio = _is_english_language(info_lang) or any(
        _is_english_language(lang) for lang in audio_langs
    )

    explicit_langs: list[str] = []
    for candidate in ([info_lang] if info_lang else []) + audio_langs + other_format_langs:
        if candidate and candidate not in explicit_langs:
            explicit_langs.append(candidate)

    primary_language = info_lang or (
        audio_langs[0] if audio_langs else (other_format_langs[0] if other_format_langs else None)
    )

    if not scanner_config.english_only:
        return LanguageDecision(
            allowed=True,
            has_english_audio_track=has_english_audio,
            language=primary_language,
        )

    if has_english_audio:
        return LanguageDecision(
            allowed=True,
            has_english_audio_track=True,
            language=primary_language,
        )

    if explicit_langs:
        return LanguageDecision(
            allowed=False,
            has_english_audio_track=False,
            language=primary_language,
            skip_reason=f"lang={primary_language}, no English audio track",
        )

    if scanner_config.allow_unknown_language:
        return LanguageDecision(
            allowed=True,
            has_english_audio_track=False,
            language=None,
        )

    return LanguageDecision(
        allowed=False,
        has_english_audio_track=False,
        language=None,
        skip_reason="no language metadata and allow_unknown_language=false",
    )


def build_rss_url(channel_id: str) -> str:
    """Return the official YouTube Atom RSS feed URL for a channel ID."""
    return YOUTUBE_RSS_TEMPLATE.format(channel_id=channel_id.strip())


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_rss_xml(xml_text: str, max_entries: int = 15) -> list[RssEntry]:
    """Parse YouTube Atom XML feed text into RssEntry objects."""
    root = ET.fromstring(xml_text)
    entries: list[RssEntry] = []

    for elem in root.findall(f"{ATOM_NS}entry")[:max_entries]:
        video_id_el = elem.find(f"{YT_NS}videoId")
        title_el = elem.find(f"{ATOM_NS}title")
        published_el = elem.find(f"{ATOM_NS}published")
        updated_el = elem.find(f"{ATOM_NS}updated")
        link_el = elem.find(f"{ATOM_NS}link[@rel='alternate']")
        if link_el is None:
            link_el = elem.find(f"{ATOM_NS}link")

        if video_id_el is None or not (video_id_el.text or "").strip():
            continue

        video_id = video_id_el.text.strip()
        title = (title_el.text or "").strip() if title_el is not None else video_id
        url = (
            link_el.attrib.get("href", "").strip()
            if link_el is not None
            else f"https://www.youtube.com/watch?v={video_id}"
        )
        published_at = _parse_iso_datetime(published_el.text if published_el is not None else None)
        updated_at = _parse_iso_datetime(updated_el.text if updated_el is not None else None)

        if published_at is None and updated_at is None:
            continue
        published_at = published_at or updated_at
        updated_at = updated_at or published_at

        entries.append(
            RssEntry(
                video_id=video_id,
                title=title,
                url=url,
                published_at=published_at,  # type: ignore[arg-type]
                updated_at=updated_at,  # type: ignore[arg-type]
            )
        )

    return entries


def fetch_channel_rss(
    channel_id: str,
    timeout_seconds: int = 15,
    max_entries: int = 15,
) -> list[RssEntry]:
    """Fetch and parse the YouTube Atom RSS feed for a channel ID."""
    feed_url = build_rss_url(channel_id)
    response = requests.get(
        feed_url,
        headers={"User-Agent": USER_AGENT},
        timeout=timeout_seconds,
    )
    response.raise_for_status()
    return parse_rss_xml(response.text, max_entries=max_entries)


class _YdlSilentLogger:
    """Suppress yt-dlp direct stdout/stderr noise during metadata probing."""

    def debug(self, msg: str) -> None:
        return None

    def warning(self, msg: str) -> None:
        return None

    def error(self, msg: str) -> None:
        return None


def _extract_ytdlp_metadata(
    url: str,
    cookies_file: Path | None = None,
) -> dict[str, Any]:
    """Extract video metadata without downloading via yt-dlp."""
    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": False,
        "noplaylist": True,
        "logger": _YdlSilentLogger(),
    }
    if cookies_file is not None and cookies_file.is_file():
        ydl_opts["cookiefile"] = str(cookies_file)

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        return ydl.sanitize_info(info) if info else {}


def _resolve_effective_timestamp(
    info: dict[str, Any],
    entry: RssEntry,
) -> datetime:
    """Compute the best UTC timestamp representing upload or livestream end."""
    live_status = str(info.get("live_status") or "not_live")
    ts = info.get("timestamp")
    release_ts = info.get("release_timestamp")
    duration = info.get("duration")

    if live_status == "was_live":
        # For ended livestreams, yt-dlp's `timestamp` reflects when the VOD became available;
        # `release_timestamp` reflects stream start, so add duration if only release_ts exists.
        if ts is not None:
            return datetime.fromtimestamp(float(ts), tz=timezone.utc)
        if release_ts is not None:
            start_dt = datetime.fromtimestamp(float(release_ts), tz=timezone.utc)
            return start_dt + timedelta(seconds=float(duration or 0))
        return entry.published_at

    raw_ts = ts if ts is not None else release_ts
    if raw_ts is not None:
        return datetime.fromtimestamp(float(raw_ts), tz=timezone.utc)
    return entry.published_at


def scan_channel(
    channel: ChannelConfig,
    scanner_config: ScannerConfig,
    cookies_file: Path | None = None,
    now: datetime | None = None,
) -> list[ScannedVideo]:
    """Scan a single channel for new uploads or ended livestreams in the lookback window."""
    current_time = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cutoff = current_time - timedelta(hours=scanner_config.lookback_hours)
    # Allow up to 48h earlier for RSS published_at so long streams starting before cutoff are checked,
    # without wasting yt-dlp calls on weeks-old videos whose RSS <updated> bumped on metadata edits.
    rss_prefilter_cutoff = cutoff - timedelta(hours=48)

    logger.info("Scanning channel '%s' (%s)...", channel.name, channel.channel_id)
    entries = fetch_channel_rss(
        channel_id=channel.channel_id,
        timeout_seconds=scanner_config.request_timeout_seconds,
        max_entries=scanner_config.max_rss_entries,
    )

    candidates = [
        entry
        for entry in entries
        if entry.published_at >= rss_prefilter_cutoff
    ]

    results: list[ScannedVideo] = []
    for entry in candidates:
        try:
            info = _extract_ytdlp_metadata(entry.url, cookies_file=cookies_file)
        except Exception as exc:
            logger.warning(
                "Skipping video %s (%s) on '%s' due to metadata error: %s",
                entry.video_id,
                entry.title,
                channel.name,
                exc,
            )
            continue

        if not info:
            continue

        live_status = str(info.get("live_status") or "not_live")
        if live_status in {"is_live", "is_upcoming", "post_live"}:
            logger.info(
                "Skipping %s (%s) — live_status='%s' (not yet a completed VOD).",
                entry.video_id,
                entry.title,
                live_status,
            )
            continue

        effective_at = _resolve_effective_timestamp(info, entry)
        if effective_at < cutoff or effective_at > current_time + timedelta(minutes=5):
            continue

        is_short = "/shorts/" in entry.url.lower() or (
            info.get("media_type") == "short"
        )
        if is_short and not scanner_config.include_shorts:
            logger.info("Skipping Short %s (%s) per config.", entry.video_id, entry.title)
            continue

        lang_decision = evaluate_video_language(info, scanner_config)
        if not lang_decision.allowed:
            if lang_decision.language is not None:
                logger.info(
                    "Skipping non-English video %s (%s) (lang=%s, no English audio track).",
                    entry.video_id,
                    entry.title,
                    lang_decision.language,
                )
            else:
                logger.info(
                    "Skipping video %s (%s) (%s).",
                    entry.video_id,
                    entry.title,
                    lang_decision.skip_reason,
                )
            continue

        if (
            lang_decision.has_english_audio_track
            and lang_decision.language
            and not _is_english_language(lang_decision.language)
        ):
            logger.info(
                "Keeping video %s (%s) with English AI-dubbed audio track (source lang=%s).",
                entry.video_id,
                entry.title,
                lang_decision.language,
            )

        duration = info.get("duration")
        results.append(
            ScannedVideo(
                channel_name=channel.name,
                channel_id=channel.channel_id,
                video_id=entry.video_id,
                title=str(info.get("title") or entry.title),
                url=str(info.get("webpage_url") or entry.url),
                live_status=live_status,
                was_live=bool(info.get("was_live", live_status == "was_live")),
                duration_seconds=float(duration) if duration is not None else None,
                published_at=entry.published_at,
                effective_at=effective_at,
                is_short=is_short,
                has_english_audio_track=lang_decision.has_english_audio_track,
                language=lang_decision.language,
            )
        )

    logger.info(
        "Channel '%s': found %d eligible video(s) in last %dh.",
        channel.name,
        len(results),
        scanner_config.lookback_hours,
    )
    return results


def scan_channels_sequentially(
    channels: list[ChannelConfig],
    scanner_config: ScannerConfig,
    cookies_file: Path | None = None,
    now: datetime | None = None,
) -> list[ScannedVideo]:
    """Scan enabled channels one at a time in sequence."""
    all_videos: list[ScannedVideo] = []
    for channel in channels:
        if not channel.enabled:
            logger.info("Skipping disabled channel '%s'.", channel.name)
            continue
        try:
            channel_videos = scan_channel(
                channel=channel,
                scanner_config=scanner_config,
                cookies_file=cookies_file,
                now=now,
            )
            all_videos.extend(channel_videos)
        except Exception as exc:
            logger.error("Failed scanning channel '%s' (%s): %s", channel.name, channel.channel_id, exc)
    return all_videos
