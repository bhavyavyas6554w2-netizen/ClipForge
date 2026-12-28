"""Sequential YouTube 24h scanner using channel RSS feeds and yt-dlp metadata."""

from __future__ import annotations

import logging
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import requests

from clipforge.config import ChannelConfig, DownloadConfig, ScannerConfig
from clipforge.scanner.downloader import extract_youtube_metadata_resilient
from clipforge.security import redact_secrets, validate_http_url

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
    platform: str = "youtube"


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
    clean_id = channel_id.strip()
    if not clean_id or any(ch.isspace() for ch in clean_id):
        raise ValueError(f"Invalid YouTube channel_id: {channel_id!r}")
    return YOUTUBE_RSS_TEMPLATE.format(channel_id=quote(clean_id, safe="-_"))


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
    if re.search(r"<!(?:DOCTYPE|ENTITY)\b", xml_text, re.IGNORECASE):
        raise ValueError("Unsafe XML document declaration rejected in RSS feed.")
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
    max_attempts: int = 2,
    retry_backoff_seconds: float = 0.75,
) -> list[RssEntry]:
    """Fetch and parse the YouTube Atom RSS feed for a channel ID with transient retry."""
    feed_url = build_rss_url(channel_id)
    attempts = max(1, int(max_attempts))
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            response = requests.get(
                feed_url,
                headers={"User-Agent": USER_AGENT},
                timeout=timeout_seconds,
            )
            response.raise_for_status()
            return parse_rss_xml(response.text, max_entries=max_entries)
        except requests.HTTPError as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            last_exc = exc
            if isinstance(status, int) and 400 <= status < 500 and status not in {408, 429}:
                raise
        except requests.RequestException as exc:
            last_exc = exc
        if attempt + 1 < attempts and retry_backoff_seconds > 0:
            time.sleep(retry_backoff_seconds * (attempt + 1))

    assert last_exc is not None
    raise last_exc


def _extract_ytdlp_metadata(
    url: str,
    cookies_file: Path | None = None,
    download_config: DownloadConfig | None = None,
) -> dict[str, Any]:
    """Extract video metadata without downloading via resilient PO-token / multi-client yt-dlp."""
    return extract_youtube_metadata_resilient(
        url=url,
        download_config=download_config,
        cookies_file=cookies_file,
        extract_flat=False,
    )


def _extract_ytdlp_flat_entries(
    url: str,
    max_entries: int = 15,
    cookies_file: Path | None = None,
    download_config: DownloadConfig | None = None,
) -> list[dict[str, Any]]:
    """List recent channel/VOD entries via yt-dlp without downloading."""
    sanitized = extract_youtube_metadata_resilient(
        url=url,
        download_config=download_config,
        cookies_file=cookies_file,
        extract_flat="in_playlist",
        playlistend=max_entries,
    )
    entries = sanitized.get("entries") if isinstance(sanitized, dict) else None
    if not isinstance(entries, list):
        return [sanitized] if isinstance(sanitized, dict) and sanitized.get("id") else []
    return [e for e in entries[:max_entries] if isinstance(e, dict)]


def _resolve_kick_slug(channel: ChannelConfig) -> str:
    if channel.source_url:
        parsed = urlparse(channel.source_url.strip())
        parts = [p for p in parsed.path.split("/") if p]
        if parts:
            return parts[0]
    if channel.channel_id.strip():
        return channel.channel_id.strip().lstrip("@")
    if channel.handle and channel.handle.strip():
        return channel.handle.strip().lstrip("@")
    return channel.name.strip().lower().replace(" ", "")


def _resolve_source_url(channel: ChannelConfig) -> str:
    plat = (channel.platform or "youtube").strip().lower()
    raw_source = (channel.source_url or "").strip()
    if raw_source:
        if "://" in raw_source or raw_source.startswith("-"):
            return validate_http_url(raw_source)
        slug = raw_source.lstrip("@")
        if plat == "kick":
            return f"https://kick.com/{quote(slug, safe='-_.')}/videos"
        if plat == "twitch":
            return f"https://www.twitch.tv/{quote(slug, safe='-_.')}/videos?filter=archives&sort=time"
        return validate_http_url(raw_source)
    slug = (
        channel.channel_id.strip()
        or (channel.handle or "").strip().lstrip("@")
        or channel.name.strip()
    ).lstrip("@")
    if plat == "kick":
        return f"https://kick.com/{quote(_resolve_kick_slug(channel), safe='-_.')}/videos"
    if plat == "twitch":
        return f"https://www.twitch.tv/{quote(slug, safe='-_.')}/videos?filter=archives&sort=time"
    return validate_http_url(slug)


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


def _build_scanned_video_from_info(
    channel: ChannelConfig,
    scanner_config: ScannerConfig,
    info: dict[str, Any],
    fallback_id: str,
    fallback_title: str,
    fallback_url: str,
    fallback_published_at: datetime,
    cutoff: datetime,
    current_time: datetime,
) -> ScannedVideo | None:
    live_status = str(info.get("live_status") or "not_live")
    if live_status in {"is_live", "is_upcoming", "post_live"}:
        logger.info(
            "Skipping %s (%s) — live_status='%s' (not yet a completed VOD).",
            fallback_id,
            fallback_title,
            live_status,
        )
        return None

    from clipforge.editor.branding import clean_creator_name, resolve_creator_name

    resolved_title = str(
        info.get("title")
        or info.get("fulltitle")
        or info.get("alt_title")
        or fallback_title
    ).strip() or fallback_title
    resolved_channel = clean_creator_name(channel.name) or resolve_creator_name(info) or channel.name

    dummy_entry = RssEntry(
        video_id=str(info.get("id") or fallback_id),
        title=resolved_title,
        url=str(info.get("webpage_url") or fallback_url),
        published_at=fallback_published_at,
        updated_at=fallback_published_at,
    )
    effective_at = _resolve_effective_timestamp(info, dummy_entry)
    if effective_at < cutoff or effective_at > current_time + timedelta(minutes=5):
        return None

    is_short = "/shorts/" in dummy_entry.url.lower() or (info.get("media_type") == "short")
    if is_short and not scanner_config.include_shorts:
        logger.info("Skipping Short %s (%s) per config.", dummy_entry.video_id, dummy_entry.title)
        return None

    lang_decision = evaluate_video_language(info, scanner_config)
    if not lang_decision.allowed:
        if lang_decision.language is not None:
            logger.info(
                "Skipping non-English video %s (%s) (lang=%s, no English audio track).",
                dummy_entry.video_id,
                dummy_entry.title,
                lang_decision.language,
            )
        else:
            logger.info(
                "Skipping video %s (%s) (%s).",
                dummy_entry.video_id,
                dummy_entry.title,
                lang_decision.skip_reason,
            )
        return None

    if (
        lang_decision.has_english_audio_track
        and lang_decision.language
        and not _is_english_language(lang_decision.language)
    ):
        logger.info(
            "Keeping video %s (%s) with English AI-dubbed audio track (source lang=%s).",
            dummy_entry.video_id,
            dummy_entry.title,
            lang_decision.language,
        )

    duration = info.get("duration")
    return ScannedVideo(
        channel_name=resolved_channel,
        channel_id=channel.channel_id or _resolve_kick_slug(channel),
        video_id=dummy_entry.video_id,
        title=dummy_entry.title,
        url=dummy_entry.url,
        live_status=live_status,
        was_live=bool(info.get("was_live", live_status == "was_live")),
        duration_seconds=float(duration) if duration is not None else None,
        published_at=fallback_published_at,
        effective_at=effective_at,
        is_short=is_short,
        has_english_audio_track=lang_decision.has_english_audio_track,
        language=lang_decision.language,
        platform=(channel.platform or "youtube").lower(),
    )


def _scan_ytdlp_channel_source(
    channel: ChannelConfig,
    source_url: str,
    scanner_config: ScannerConfig,
    cookies_file: Path | None,
    current_time: datetime,
    cutoff: datetime,
    download_config: DownloadConfig | None = None,
) -> list[ScannedVideo]:
    safe_source_url = validate_http_url(source_url)
    flat_entries = (
        _extract_ytdlp_flat_entries(
            safe_source_url,
            max_entries=scanner_config.max_rss_entries,
            cookies_file=cookies_file,
            download_config=download_config,
        )
        if download_config is not None
        else _extract_ytdlp_flat_entries(
            safe_source_url,
            max_entries=scanner_config.max_rss_entries,
            cookies_file=cookies_file,
        )
    )
    prefilter_cutoff = cutoff - timedelta(hours=48)
    results: list[ScannedVideo] = []

    for idx, entry in enumerate(flat_entries):
        entry_url = str(entry.get("webpage_url") or entry.get("url") or "").strip()
        if not entry_url:
            continue
        vid_id = str(entry.get("id") or f"{channel.name}_{idx}")
        vid_title = str(entry.get("title") or vid_id)
        flat_ts = entry.get("timestamp") or entry.get("release_timestamp")
        if flat_ts is not None:
            flat_dt = datetime.fromtimestamp(float(flat_ts), tz=timezone.utc)
            if flat_dt < prefilter_cutoff:
                continue
            fallback_pub = flat_dt
        else:
            fallback_pub = current_time

        try:
            info = (
                _extract_ytdlp_metadata(
                    entry_url,
                    cookies_file=cookies_file,
                    download_config=download_config,
                )
                if download_config is not None
                else _extract_ytdlp_metadata(entry_url, cookies_file=cookies_file)
            )
        except Exception as exc:
            logger.warning(
                "Skipping video %s (%s) on '%s' due to metadata error: %s",
                vid_id,
                vid_title,
                channel.name,
                redact_secrets(str(exc)),
            )
            continue

        if not info:
            continue

        scanned = _build_scanned_video_from_info(
            channel=channel,
            scanner_config=scanner_config,
            info=info,
            fallback_id=vid_id,
            fallback_title=vid_title,
            fallback_url=entry_url,
            fallback_published_at=fallback_pub,
            cutoff=cutoff,
            current_time=current_time,
        )
        if scanned is not None:
            results.append(scanned)

    return results


def _scan_kick_channel(
    channel: ChannelConfig,
    scanner_config: ScannerConfig,
    cookies_file: Path | None,
    current_time: datetime,
    cutoff: datetime,
    download_config: DownloadConfig | None = None,
) -> list[ScannedVideo]:
    slug = _resolve_kick_slug(channel)
    api_url = f"https://kick.com/api/v2/channels/{slug}/videos"
    try:
        resp = requests.get(
            api_url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=scanner_config.request_timeout_seconds,
        )
        if resp.status_code == 200:
            payload = resp.json()
            items = payload if isinstance(payload, list) else (payload.get("data") or [])
            if isinstance(items, list):
                results: list[ScannedVideo] = []
                for item in items[: scanner_config.max_rss_entries]:
                    if not isinstance(item, dict):
                        continue
                    if item.get("is_live") is True:
                        continue
                    raw_uuid = str(
                        (item.get("video") or {}).get("uuid")
                        if isinstance(item.get("video"), dict)
                        else ""
                    ).strip()
                    vid_id = str(item.get("id") or raw_uuid or item.get("slug") or "").strip()
                    if not vid_id:
                        continue
                    title = str(item.get("session_title") or item.get("title") or vid_id).strip()
                    raw_dt = (
                        _parse_iso_datetime(item.get("created_at"))
                        or _parse_iso_datetime(item.get("updated_at"))
                        or _parse_iso_datetime(item.get("start_time"))
                    )
                    if raw_dt is None:
                        continue
                    if raw_dt < cutoff or raw_dt > current_time + timedelta(minutes=5):
                        continue

                    raw_dur = item.get("duration")
                    dur_secs: float | None = None
                    if raw_dur is not None:
                        dur_val = float(raw_dur)
                        dur_secs = dur_val / 1000.0 if dur_val > 86400 else dur_val

                    vod_url = str(
                        item.get("url")
                        or (f"https://kick.com/{slug}/videos/{raw_uuid or vid_id}")
                    ).strip()

                    lang_info = {
                        "language": item.get("language"),
                        "formats": item.get("formats") or [],
                    }
                    lang_decision = evaluate_video_language(lang_info, scanner_config)
                    if not lang_decision.allowed:
                        logger.info(
                            "Skipping Kick video %s (%s) (%s).",
                            vid_id,
                            title,
                            lang_decision.skip_reason or f"lang={lang_decision.language}",
                        )
                        continue

                    results.append(
                        ScannedVideo(
                            channel_name=channel.name,
                            channel_id=channel.channel_id or slug,
                            video_id=vid_id,
                            title=title,
                            url=vod_url,
                            live_status="was_live",
                            was_live=True,
                            duration_seconds=dur_secs,
                            published_at=raw_dt,
                            effective_at=raw_dt,
                            is_short=False,
                            has_english_audio_track=lang_decision.has_english_audio_track,
                            language=lang_decision.language,
                            platform="kick",
                        )
                    )
                return results
    except Exception as exc:
        logger.info(
            "Kick v2 API unavailable for '%s' (%s); falling back to yt-dlp extractor.",
            slug,
            exc,
        )

    return _scan_ytdlp_channel_source(
        channel=channel,
        source_url=_resolve_source_url(channel),
        scanner_config=scanner_config,
        cookies_file=cookies_file,
        current_time=current_time,
        cutoff=cutoff,
        download_config=download_config,
    )


def scan_channel(
    channel: ChannelConfig,
    scanner_config: ScannerConfig,
    cookies_file: Path | None = None,
    now: datetime | None = None,
    download_config: DownloadConfig | None = None,
) -> list[ScannedVideo]:
    """Scan a single channel (YouTube RSS, Kick, Twitch, or custom yt-dlp URL) within lookback."""
    current_time = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cutoff = current_time - timedelta(hours=scanner_config.lookback_hours)
    platform = (channel.platform or "youtube").strip().lower()

    logger.info("Scanning %s channel '%s' (%s)...", platform, channel.name, channel.channel_id or channel.source_url or "")

    if platform == "kick":
        results = _scan_kick_channel(
            channel=channel,
            scanner_config=scanner_config,
            cookies_file=cookies_file,
            current_time=current_time,
            cutoff=cutoff,
            download_config=download_config,
        )
        logger.info(
            "Channel '%s' (kick): found %d eligible video(s) in last %dh.",
            channel.name,
            len(results),
            scanner_config.lookback_hours,
        )
        return results

    if platform in {"twitch", "custom"}:
        results = _scan_ytdlp_channel_source(
            channel=channel,
            source_url=_resolve_source_url(channel),
            scanner_config=scanner_config,
            cookies_file=cookies_file,
            current_time=current_time,
            cutoff=cutoff,
            download_config=download_config,
        )
        logger.info(
            "Channel '%s' (%s): found %d eligible video(s) in last %dh.",
            channel.name,
            platform,
            len(results),
            scanner_config.lookback_hours,
        )
        return results

    # Default YouTube path: zero-quota Atom RSS + yt-dlp metadata checks
    # Allow up to 48h earlier for RSS published_at so long streams starting before cutoff are checked,
    # without wasting yt-dlp calls on weeks-old videos whose RSS <updated> bumped on metadata edits.
    rss_prefilter_cutoff = cutoff - timedelta(hours=48)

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
            info = (
                _extract_ytdlp_metadata(
                    entry.url,
                    cookies_file=cookies_file,
                    download_config=download_config,
                )
                if download_config is not None
                else _extract_ytdlp_metadata(entry.url, cookies_file=cookies_file)
            )
        except Exception as exc:
            logger.warning(
                "Skipping video %s (%s) on '%s' due to metadata error: %s",
                entry.video_id,
                entry.title,
                channel.name,
                redact_secrets(str(exc)),
            )
            continue

        if not info:
            continue

        scanned = _build_scanned_video_from_info(
            channel=channel,
            scanner_config=scanner_config,
            info=info,
            fallback_id=entry.video_id,
            fallback_title=entry.title,
            fallback_url=entry.url,
            fallback_published_at=entry.published_at,
            cutoff=cutoff,
            current_time=current_time,
        )
        if scanned is not None:
            results.append(scanned)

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
    download_config: DownloadConfig | None = None,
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
                download_config=download_config,
            )
            all_videos.extend(channel_videos)
        except Exception as exc:
            logger.error("Failed scanning channel '%s' (%s): %s", channel.name, channel.channel_id, exc)
    return all_videos
