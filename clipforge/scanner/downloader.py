"""Video downloader using yt-dlp with PO Token first strategy, multi-client fallback, and safe cookie handling."""

from __future__ import annotations

import contextlib
import logging
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Sequence
from urllib.parse import urlparse

import yt_dlp

from clipforge.config import (
    DEFAULT_FORMAT_SPEC,
    DEFAULT_PLAYER_CLIENTS,
    DownloadConfig,
    ScannerConfig,
)
from clipforge.scanner.pot_provider import prepare_pot_extractor_args, resolve_js_runtimes
from clipforge.security import (
    chmod_owner_only,
    ensure_within_dir,
    redact_secrets,
    sanitize_filename_component,
    validate_http_url,
)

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

COOKIE_COMPATIBLE_CLIENTS: frozenset[str] = frozenset(
    {
        "tv",
        "tv_downgraded",
        "tv_samsung",
        "web",
        "web_safari",
        "web_embedded",
        "web_music",
        "web_creator",
        "mweb",
    }
)
COOKIE_INCOMPATIBLE_CLIENTS: frozenset[str] = frozenset(
    {
        "android",
        "android_vr",
        "ios",
        "ios_producer",
        "visionos",
        "tv_simply",
    }
)
_LEGACY_CLIENT_ALIASES: dict[str, tuple[str, ...]] = {
    "tv_embedded": ("tv_downgraded", "web_embedded"),
}


class YouTubeDownloadError(RuntimeError):
    """Raised when all download clients and optional fallbacks fail with a diagnostic summary."""


@dataclass(frozen=True)
class DownloadAttemptRecord:
    """Captured outcome for a single yt-dlp client/auth attempt."""

    client: str | None
    used_cookies: bool
    category: str
    message: str
    warnings: tuple[str, ...] = ()


class _CaptureYdlLogger:
    """Captures yt-dlp warning/error lines for diagnostics while forwarding to module logger."""

    def __init__(self, suppress_output: bool = False) -> None:
        self.suppress_output = suppress_output
        self.warnings: list[str] = []
        self.errors: list[str] = []

    def debug(self, msg: str) -> None:
        if not self.suppress_output and msg.startswith("[debug]"):
            logger.debug("%s", msg)

    def info(self, msg: str) -> None:
        if not self.suppress_output:
            logger.info("%s", msg)

    def warning(self, msg: str) -> None:
        self.warnings.append(msg)
        if not self.suppress_output:
            logger.warning("%s", msg)

    def error(self, msg: str) -> None:
        self.errors.append(msg)
        if not self.suppress_output:
            logger.error("%s", msg)


def is_youtube_url(url: str) -> bool:
    """Return True if ``url`` targets YouTube or a bare 11-char YouTube video ID."""
    cleaned = (url or "").strip()
    if re.fullmatch(r"[0-9A-Za-z_-]{11}", cleaned):
        return True
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    return host in {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtube-nocookie.com",
        "www.youtube-nocookie.com",
        "youtu.be",
        "www.youtu.be",
        "youtube.googleapis.com",
    } or host.endswith(".youtube.com")


def _get_supported_yt_clients() -> dict[str, dict[str, Any]]:
    """Inspect installed yt-dlp INNERTUBE_CLIENTS dynamically with a safe fallback."""
    try:
        from yt_dlp.extractor.youtube._base import INNERTUBE_CLIENTS

        return {
            k: v
            for k, v in INNERTUBE_CLIENTS.items()
            if isinstance(k, str) and not k.startswith("_") and isinstance(v, dict)
        }
    except Exception:
        return {}


def normalize_player_clients(clients: Sequence[str] | None) -> list[str]:
    """Normalize configured YouTube player_client list against installed yt-dlp support."""
    raw = [str(c).strip() for c in (clients or DEFAULT_PLAYER_CLIENTS) if str(c).strip()]
    if not raw:
        raw = list(DEFAULT_PLAYER_CLIENTS)

    supported = _get_supported_yt_clients()
    out: list[str] = []
    seen: set[str] = set()

    def _add(name: str) -> None:
        if name not in seen:
            seen.add(name)
            out.append(name)

    for client in raw:
        if client in {"default", "all"}:
            _add(client)
            continue
        if not supported or client in supported:
            _add(client)
            continue
        if client in _LEGACY_CLIENT_ALIASES:
            for mapped in _LEGACY_CLIENT_ALIASES[client]:
                if mapped in supported:
                    _add(mapped)
            continue
        logger.debug("Skipping unsupported yt-dlp YouTube client '%s'.", client)

    if not out:
        for fallback in DEFAULT_PLAYER_CLIENTS:
            if not supported or fallback in supported:
                _add(fallback)
    return out


def filter_cookie_compatible_clients(clients: Sequence[str]) -> list[str]:
    """Return only YouTube player clients that work when cookies are passed."""
    supported = _get_supported_yt_clients()
    compatible: list[str] = []
    for client in clients:
        if client in COOKIE_INCOMPATIBLE_CLIENTS:
            continue
        if client in supported:
            if supported[client].get("SUPPORTS_COOKIES", False):
                compatible.append(client)
            continue
        if client in COOKIE_COMPATIBLE_CLIENTS or client in {"default"}:
            compatible.append(client)

    if not compatible:
        for fallback in ("tv_downgraded", "web_safari", "web", "mweb"):
            if not supported or (fallback in supported and supported[fallback].get("SUPPORTS_COOKIES", False)):
                compatible.append(fallback)
    return compatible


@contextlib.contextmanager
def temporary_cookiefile_copy(cookies_file: Path | None) -> Iterator[Path | None]:
    """Yield a temporary read-write copy of ``cookies_file`` so yt-dlp never mutates the source."""
    if cookies_file is None:
        yield None
        return
    if not cookies_file.is_file():
        logger.debug(
            "Configured cookies file does not exist (%s); skipping cookie fallback.",
            cookies_file,
        )
        yield None
        return
    try:
        size = cookies_file.stat().st_size
    except OSError as exc:
        logger.warning("Could not stat cookies file %s: %s", cookies_file, exc)
        yield None
        return
    if size <= 0:
        logger.info("Configured cookies file (%s) is empty; skipping cookie fallback.", cookies_file)
        yield None
        return

    with tempfile.TemporaryDirectory(prefix="clipforge_cookies_") as tmp_dir:
        if os.name != "nt":
            try:
                os.chmod(tmp_dir, 0o700)
            except OSError:
                pass
        tmp_cookie = Path(tmp_dir) / "cookies.txt"
        shutil.copyfile(cookies_file, tmp_cookie)
        chmod_owner_only(tmp_cookie)
        yield tmp_cookie


def classify_ytdlp_error(
    error_text: str,
    warnings: Sequence[str] = (),
    used_cookies: bool = False,
) -> str:
    """Classify a yt-dlp failure into bot-check, expired-cookies, po-token, etc."""
    combined = "\n".join([error_text, *warnings]).lower()

    if any(
        tok in combined
        for tok in (
            "cookies are no longer valid",
            "rotated in the browser",
            "failed to load cookies",
            "cookieloaderror",
        )
    ):
        return "expired_cookies"

    if any(
        tok in combined
        for tok in (
            "confirm you're not a bot",
            "confirm you’re not a bot",
            "sign in to confirm you're not a bot",
            "sign in to confirm you’re not a bot",
            "not a bot",
            "captcha challenge",
            "your ip is likely being blocked",
            "http error 429",
            "too many requests",
            "rate-limited by youtube",
        )
    ):
        return "expired_cookies" if used_cookies else "bot_check"

    if any(
        tok in combined
        for tok in (
            "login details are needed",
            "sign in to confirm your age",
            "members-only",
            "join this channel",
        )
    ):
        return "expired_cookies" if used_cookies else "age_restricted"

    if any(
        tok in combined
        for tok in (
            "po token",
            "gvs po token",
            "http error 403",
            "403: forbidden",
        )
    ):
        return "po_token_required"

    if "drm protected" in combined:
        return "drm"

    if any(
        tok in combined
        for tok in (
            "requested format is not available",
            "no video formats found",
            "only images are available",
        )
    ):
        return "format_unavailable"

    if any(
        tok in combined
        for tok in (
            "video unavailable",
            "private video",
            "this video has been removed",
            "account associated with this video has been terminated",
        )
    ):
        return "unavailable"

    return "other"


def format_failure_diagnostic(
    url: str,
    attempts: Sequence[DownloadAttemptRecord],
    cookies_file: Path | None,
    cookies_fallback_enabled: bool,
    use_po_token: bool,
) -> str:
    """Build an actionable diagnostic message explaining why all download attempts failed."""
    categories = [a.category for a in attempts]
    cookie_attempts = [a for a in attempts if a.used_cookies]
    cookieless_attempts = [a for a in attempts if not a.used_cookies]

    cookie_status = "disabled via config (cookies_fallback=false)"
    if cookies_fallback_enabled:
        if cookies_file is None:
            cookie_status = "no cookies file configured"
        elif not cookies_file.is_file():
            cookie_status = f"cookies file missing ({cookies_file})"
        elif cookie_attempts:
            cookie_status = f"attempted ({len(cookie_attempts)} client(s)) and failed"
        else:
            cookie_status = f"not usable ({cookies_file} empty or unreadable)"

    if any(a.category == "expired_cookies" for a in cookie_attempts):
        root_cause = (
            "EXPIRED OR INVALID COOKIES (YouTube rotated/rejected the fallback cookies.txt; "
            "cookie-less PO-token clients also did not succeed)"
        )
        hint = (
            "Refresh YT_COOKIES_TXT using an Incognito/private window on youtube.com/robots.txt "
            "and close the window immediately after export, or check network/PO-token server access."
        )
    elif "bot_check" in categories:
        root_cause = (
            "YOUTUBE BOT CHECK / DATACENTER IP BLOCK "
            "('Sign in to confirm you're not a bot' or rate-limit)"
        )
        hint = (
            "Ensure Deno + bgutil-ytdlp-pot-provider can run (check logs for PO token generation) "
            "or supply optional non-rotating Incognito cookies.txt as fallback."
        )
    elif "po_token_required" in categories:
        root_cause = "PO TOKEN / HTTP 403 REJECTION (GVS stream requested a valid PO Token)"
        hint = (
            "Verify bgutil-ytdlp-pot-provider and Deno runtime are installed and able to mint PO tokens."
        )
    elif "age_restricted" in categories:
        root_cause = "AGE-RESTRICTED / LOGIN-REQUIRED VIDEO"
        hint = "Provide valid age-verified Incognito cookies.txt via YT_COOKIES_FILE / YT_COOKIES_TXT."
    elif "drm" in categories:
        root_cause = "DRM-PROTECTED STREAM"
        hint = "YouTube served DRM-only formats for the active clients on this IP/session."
    elif "format_unavailable" in categories:
        root_cause = "NO MATCHING VIDEO/AUDIO FORMATS"
        hint = "Check format_spec / English-only filter or inspect available formats with yt-dlp -F."
    elif "unavailable" in categories:
        root_cause = "VIDEO UNAVAILABLE OR PRIVATE"
        hint = "Verify the video is public and not deleted."
    else:
        root_cause = "DOWNLOAD FAILED ACROSS ALL CLIENTS"
        hint = "Inspect attempt details below for the underlying yt-dlp error."

    attempt_lines = [
        f"  - client={a.client or 'default'}, cookies={'yes' if a.used_cookies else 'no'}, "
        f"cause={a.category}: {a.message}"
        for a in attempts
    ]
    return (
        f"YouTube download/extraction failed for {url}.\n"
        f"Diagnosis: {root_cause}\n"
        f"PO Token mode: {'enabled' if use_po_token else 'disabled'} | "
        f"Cookie-less attempts: {len(cookieless_attempts)} | "
        f"Cookies fallback: {cookie_status}\n"
        f"Action: {hint}\n"
        "Attempts:\n" + "\n".join(attempt_lines)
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


def _merge_extractor_args(
    pot_args: dict[str, dict[str, list[str]]],
    client: str | None,
) -> dict[str, dict[str, list[str]]]:
    merged: dict[str, dict[str, list[str]]] = {
        k: {ak: list(av) for ak, av in v.items()} for k, v in pot_args.items()
    }
    if client:
        yt_args = dict(merged.get("youtube", {}))
        yt_args["player_client"] = [client]
        merged["youtube"] = yt_args
    return merged


def _build_attempt_plan(
    url: str,
    download_config: DownloadConfig,
    cookies_file: Path | None,
) -> list[tuple[str | None, bool]]:
    """Build ordered (player_client, use_cookies) attempts: cookie-less first, then cookies."""
    has_cookies = (
        download_config.cookies_fallback
        and cookies_file is not None
        and cookies_file.is_file()
        and cookies_file.stat().st_size > 0
    )
    if not is_youtube_url(url):
        plan: list[tuple[str | None, bool]] = [(None, False)]
        if has_cookies:
            plan.append((None, True))
        return plan

    cookieless_clients = normalize_player_clients(download_config.player_clients)
    plan = [(client, False) for client in cookieless_clients]
    if has_cookies:
        for client in filter_cookie_compatible_clients(cookieless_clients):
            plan.append((client, True))
    return plan


def extract_youtube_metadata_resilient(
    url: str,
    download_config: DownloadConfig | None = None,
    cookies_file: Path | None = None,
    extract_flat: str | bool = False,
    playlistend: int | None = None,
) -> dict[str, Any]:
    """Extract yt-dlp metadata using cookie-less + PO token clients before optional cookie fallback."""
    url = validate_http_url(url)
    cfg = download_config or DownloadConfig(
        output_dir=Path("temp/downloads"),
        chunks_dir=Path("temp/chunks"),
        cookies_file=cookies_file,
    )
    eff_cookies = cookies_file if cookies_file is not None else cfg.cookies_file
    js_runtimes = resolve_js_runtimes(cfg.js_runtimes)
    pot_args = (
        prepare_pot_extractor_args(
            use_po_token=cfg.use_po_token,
            mode=cfg.po_token_mode,
            server_url=cfg.po_token_server_url,
        )
        if is_youtube_url(url)
        else {}
    )
    plan = _build_attempt_plan(url, cfg, eff_cookies)
    attempts: list[DownloadAttemptRecord] = []

    for client, use_cookies in plan:
        capture_logger = _CaptureYdlLogger(suppress_output=True)
        ydl_opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "extract_flat": extract_flat,
            "noplaylist": not bool(extract_flat),
            "restrictfilenames": True,
            "js_runtimes": js_runtimes,
            "logger": capture_logger,
        }
        if playlistend is not None:
            ydl_opts["playlistend"] = max(1, int(playlistend))
        ext_args = _merge_extractor_args(pot_args, client)
        if ext_args:
            ydl_opts["extractor_args"] = ext_args

        try:
            with temporary_cookiefile_copy(eff_cookies if use_cookies else None) as tmp_cookie:
                if tmp_cookie is not None:
                    ydl_opts["cookiefile"] = str(tmp_cookie)
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(url, download=False)
                    sanitized = ydl.sanitize_info(info) if info else {}
            if sanitized:
                return sanitized
            attempts.append(
                DownloadAttemptRecord(
                    client=client,
                    used_cookies=use_cookies,
                    category="other",
                    message="yt-dlp returned empty metadata",
                    warnings=tuple(capture_logger.warnings),
                )
            )
        except Exception as exc:
            safe_exc = redact_secrets(str(exc))
            category = classify_ytdlp_error(
                safe_exc,
                warnings=capture_logger.warnings + capture_logger.errors,
                used_cookies=use_cookies,
            )
            logger.debug(
                "Metadata extraction attempt failed for %s (client=%s, cookies=%s, cause=%s): %s",
                url,
                client,
                use_cookies,
                category,
                safe_exc,
            )
            attempts.append(
                DownloadAttemptRecord(
                    client=client,
                    used_cookies=use_cookies,
                    category=category,
                    message=safe_exc,
                    warnings=tuple(capture_logger.warnings),
                )
            )

    diagnostic = format_failure_diagnostic(
        url=url,
        attempts=attempts,
        cookies_file=eff_cookies,
        cookies_fallback_enabled=cfg.cookies_fallback,
        use_po_token=cfg.use_po_token,
    )
    logger.warning("%s", diagnostic)
    raise YouTubeDownloadError(diagnostic)


def download_video(
    url: str,
    download_config: DownloadConfig,
    channel_id: str | None = None,
    overwrite: bool = False,
    scanner_config: ScannerConfig | None = None,
) -> Path:
    """Download a video or VOD (YouTube, Kick, Twitch, custom URL) as MP4 and return the path."""
    url = validate_http_url(url)
    safe_channel_id = sanitize_filename_component(channel_id, fallback="") if channel_id else ""
    target_dir = (
        ensure_within_dir(download_config.output_dir / safe_channel_id, download_config.output_dir)
        if safe_channel_id
        else download_config.output_dir
    )
    target_dir.mkdir(parents=True, exist_ok=True)

    js_runtimes = resolve_js_runtimes(download_config.js_runtimes)
    format_selector = build_format_selector(download_config, scanner_config=scanner_config)
    pot_args = (
        prepare_pot_extractor_args(
            use_po_token=download_config.use_po_token,
            mode=download_config.po_token_mode,
            server_url=download_config.po_token_server_url,
        )
        if is_youtube_url(url)
        else {}
    )

    if download_config.cookies_file is not None and not download_config.cookies_file.is_file():
        logger.debug(
            "Configured cookies file does not exist (%s); proceeding cookie-less.",
            download_config.cookies_file,
        )

    plan = _build_attempt_plan(url, download_config, download_config.cookies_file)
    attempts: list[DownloadAttemptRecord] = []

    for idx, (client, use_cookies) in enumerate(plan):
        if use_cookies and not any(a.used_cookies for a in attempts):
            logger.info(
                "Cookie-less clients failed for %s; falling back to non-mutating copy of cookies file: %s",
                url,
                download_config.cookies_file,
            )

        capture_logger = _CaptureYdlLogger(suppress_output=False)
        ydl_opts: dict[str, Any] = {
            "format": format_selector,
            "format_sort": list(download_config.format_sort),
            "merge_output_format": download_config.merge_output_format,
            "js_runtimes": js_runtimes,
            "outtmpl": str(target_dir / "%(id)s.%(ext)s"),
            "noplaylist": True,
            "restrictfilenames": True,
            "retries": 3,
            "fragment_retries": 3,
            "overwrites": overwrite,
            "quiet": False,
            "no_warnings": False,
            "logger": capture_logger,
        }
        ext_args = _merge_extractor_args(pot_args, client)
        if ext_args:
            ydl_opts["extractor_args"] = ext_args

        try:
            with temporary_cookiefile_copy(
                download_config.cookies_file if use_cookies else None
            ) as tmp_cookie:
                if tmp_cookie is not None:
                    ydl_opts["cookiefile"] = str(tmp_cookie)

                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(url, download=False)
                    if not info:
                        raise RuntimeError(f"yt-dlp returned no metadata for {url}")

                    video_id = sanitize_filename_component(str(info.get("id") or "video"), fallback="video")
                    safe_ext = sanitize_filename_component(download_config.merge_output_format, fallback="mp4")
                    expected_mp4 = ensure_within_dir(target_dir / f"{video_id}.{safe_ext}", target_dir)

                    if expected_mp4.is_file() and expected_mp4.stat().st_size > 0 and not overwrite:
                        logger.info("Using existing download: %s", expected_mp4)
                        return expected_mp4

                    info = ydl.extract_info(url, download=True)
                    prepared = ensure_within_dir(Path(ydl.prepare_filename(info)), target_dir)
                    merged = ensure_within_dir(prepared.with_suffix(f".{safe_ext}"), target_dir)

                    if merged.is_file() and merged.stat().st_size > 0:
                        return merged
                    if prepared.is_file() and prepared.stat().st_size > 0:
                        return prepared
                    if expected_mp4.is_file() and expected_mp4.stat().st_size > 0:
                        return expected_mp4

                    raise FileNotFoundError(
                        f"Download completed for {url}, but output file was not found in {target_dir}"
                    )
        except FileNotFoundError:
            raise
        except Exception as exc:
            safe_exc = redact_secrets(str(exc))
            category = classify_ytdlp_error(
                safe_exc,
                warnings=capture_logger.warnings + capture_logger.errors,
                used_cookies=use_cookies,
            )
            logger.warning(
                "Download attempt %d/%d failed for %s (client=%s, cookies=%s, cause=%s): %s",
                idx + 1,
                len(plan),
                url,
                client or "default",
                use_cookies,
                category,
                safe_exc,
            )
            attempts.append(
                DownloadAttemptRecord(
                    client=client,
                    used_cookies=use_cookies,
                    category=category,
                    message=safe_exc,
                    warnings=tuple(capture_logger.warnings),
                )
            )

    diagnostic = format_failure_diagnostic(
        url=url,
        attempts=attempts,
        cookies_file=download_config.cookies_file,
        cookies_fallback_enabled=download_config.cookies_fallback,
        use_po_token=download_config.use_po_token,
    )
    logger.error("%s", diagnostic)
    raise YouTubeDownloadError(diagnostic)
