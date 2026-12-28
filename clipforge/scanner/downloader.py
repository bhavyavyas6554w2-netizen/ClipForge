"""Video downloader using yt-dlp with PO Token first strategy, multi-client fallback, and safe cookie handling."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence
from urllib.parse import urlparse

import yt_dlp
from yt_dlp.utils import download_range_func

from clipforge.config import (
    DEFAULT_FORMAT_SPEC,
    DEFAULT_PLAYER_CLIENTS,
    DownloadConfig,
    ScannerConfig,
)
from clipforge.scanner.chunker import get_video_duration
from clipforge.scanner.pot_provider import prepare_pot_extractor_args, resolve_js_runtimes
from clipforge.security import (
    chmod_owner_only,
    ensure_within_dir,
    redact_secrets,
    redact_url_for_log,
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
class SectionDownloadResult:
    """Result of downloading a video section or full fallback file."""

    file_path: Path
    requested_start_sec: float
    requested_end_sec: float
    actual_duration_sec: float
    ignored_sections: bool = False
    max_height_applied: int | None = None


@dataclass(frozen=True)
class DownloadPlanDecision:
    """Decision on full vs sectioned download and adaptive height cap."""

    use_sections: bool
    duration_seconds: float | None
    estimated_bytes: int | None
    free_disk_bytes: int
    max_height: int | None
    section_duration_seconds: int
    reason: str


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
    safe_url = redact_url_for_log(url)
    return (
        f"YouTube download/extraction failed for {safe_url}.\n"
        f"Diagnosis: {root_cause}\n"
        f"PO Token mode: {'enabled' if use_po_token else 'disabled'} | "
        f"Cookie-less attempts: {len(cookieless_attempts)} | "
        f"Cookies fallback: {cookie_status}\n"
        f"Action: {hint}\n"
        "Attempts:\n" + "\n".join(attempt_lines)
    )


def _apply_max_height_to_selector(selector: str, max_height: int | None) -> str:
    """Inject ``[height<=N]`` into video terms while keeping full-selector fallback safely."""
    if max_height is None or max_height <= 0:
        return selector
    cap = f"[height<={int(max_height)}]"
    capped_parts: list[str] = []
    for branch in selector.split("/"):
        b = branch.strip()
        if not b:
            continue
        if "height<=" in b:
            capped_parts.append(b)
            continue
        if b.startswith("bestvideo"):
            capped_parts.append(b.replace("bestvideo", f"bestvideo{cap}", 1))
        elif b.startswith("bv*"):
            capped_parts.append(b.replace("bv*", f"bv*{cap}", 1))
        elif b.startswith("best[") or b == "best":
            capped_parts.append(b.replace("best", f"best{cap}", 1))
        elif b.startswith("b[") or b == "b":
            capped_parts.append(b.replace("b", f"b{cap}", 1))
        else:
            capped_parts.append(b)
    if not capped_parts:
        return selector
    return "/".join(capped_parts) + "/" + selector


def build_format_selector(
    download_config: DownloadConfig,
    scanner_config: ScannerConfig | None = None,
    *,
    max_height: int | None = None,
) -> str:
    """Build yt-dlp format selector honoring English-only, AI-dub, and optional max height."""
    eff_scanner = scanner_config or ScannerConfig()
    configured = (download_config.format_spec or "").strip()
    is_default = not configured or configured in {DEFAULT_FORMAT_SPEC, _LEGACY_DEFAULT_FORMAT_SPEC}

    if not eff_scanner.english_only:
        base = ANY_LANGUAGE_FORMAT_SPEC if is_default else configured
    elif is_default:
        if eff_scanner.allow_unknown_language:
            base = f"{ENGLISH_STRICT_FORMAT_SPEC}/{UNKNOWN_LANG_SAFE_FALLBACK_SPEC}"
        else:
            base = ENGLISH_STRICT_FORMAT_SPEC
    elif "[language" in configured:
        base = configured
    elif eff_scanner.allow_unknown_language:
        base = f"{ENGLISH_STRICT_FORMAT_SPEC}/{configured}"
    else:
        base = ENGLISH_STRICT_FORMAT_SPEC

    return _apply_max_height_to_selector(base, max_height=max_height)


def estimate_video_size_bytes(
    info: Mapping[str, Any],
    *,
    max_height: int | None = None,
) -> int | None:
    """Estimate full video+audio download size in bytes from yt-dlp metadata."""
    duration = info.get("duration")
    dur_val = float(duration) if duration not in (None, "") else None

    formats = [f for f in (info.get("formats") or []) if isinstance(f, Mapping)]
    if formats:
        video_fmts = [
            f
            for f in formats
            if str(f.get("vcodec") or "none").lower() != "none"
            and (max_height is None or int(f.get("height") or 0) <= max_height or f.get("height") is None)
        ]
        audio_fmts = [
            f
            for f in formats
            if str(f.get("acodec") or "none").lower() != "none"
            and str(f.get("vcodec") or "none").lower() == "none"
        ]

        def _fmt_bytes(fmt: Mapping[str, Any]) -> int | None:
            raw = fmt.get("filesize") or fmt.get("filesize_approx")
            if raw not in (None, ""):
                return int(raw)
            tbr = fmt.get("tbr") or fmt.get("vbr") or fmt.get("abr")
            if tbr not in (None, "") and dur_val and dur_val > 0:
                return int(dur_val * float(tbr) * 1000.0 / 8.0)
            return None

        best_v_sizes = [sz for sz in (_fmt_bytes(f) for f in video_fmts) if sz]
        best_a_sizes = [sz for sz in (_fmt_bytes(f) for f in audio_fmts) if sz]
        if best_v_sizes:
            return max(best_v_sizes) + (max(best_a_sizes) if best_a_sizes else 0)

    raw_size = info.get("filesize") or info.get("filesize_approx")
    if raw_size not in (None, ""):
        return int(raw_size)

    req_fmts = [f for f in (info.get("requested_formats") or []) if isinstance(f, Mapping)]
    if req_fmts:
        total = sum(int(f.get("filesize") or f.get("filesize_approx") or 0) for f in req_fmts)
        if total > 0:
            return total

    tbr = info.get("tbr")
    if tbr not in (None, "") and dur_val and dur_val > 0:
        return int(dur_val * float(tbr) * 1000.0 / 8.0)
    return None


def plan_video_download_strategy(
    info: Mapping[str, Any],
    download_config: DownloadConfig,
    output_dir: Path | None = None,
    *,
    storage_mode: str = "auto",
) -> DownloadPlanDecision:
    """Decide whether to download full video once or 1.5h sections, and apply 720p cap."""
    target_dir = Path(output_dir or download_config.output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    free_bytes = int(shutil.disk_usage(target_dir).free)

    raw_dur = info.get("duration")
    duration = float(raw_dur) if raw_dur not in (None, "") else None
    long_thresh = float(getattr(download_config, "long_video_threshold_seconds", 7200))
    full_max_secs = float(getattr(download_config, "full_download_max_hours", 6.0)) * 3600.0
    long_max_h = int(getattr(download_config, "long_video_max_height", 720))
    section_secs = max(300, int(getattr(download_config, "section_duration_seconds", 5400)))
    safety_ratio = float(getattr(download_config, "disk_safety_ratio", 0.50))

    is_long = duration is not None and duration > long_thresh
    use_720 = is_long or (storage_mode == "lite_15gb")
    max_height = long_max_h if use_720 else None
    est_bytes = estimate_video_size_bytes(info, max_height=max_height)

    if duration is not None and duration > full_max_secs:
        return DownloadPlanDecision(
            use_sections=True,
            duration_seconds=duration,
            estimated_bytes=est_bytes,
            free_disk_bytes=free_bytes,
            max_height=max_height,
            section_duration_seconds=section_secs,
            reason=f"duration {duration:.0f}s > {full_max_secs:.0f}s full-download limit",
        )
    if is_long:
        return DownloadPlanDecision(
            use_sections=True,
            duration_seconds=duration,
            estimated_bytes=est_bytes,
            free_disk_bytes=free_bytes,
            max_height=max_height,
            section_duration_seconds=section_secs,
            reason=f"duration {duration:.0f}s > {long_thresh:.0f}s threshold",
        )
    if est_bytes is not None and est_bytes > int(free_bytes * safety_ratio):
        return DownloadPlanDecision(
            use_sections=True,
            duration_seconds=duration,
            estimated_bytes=est_bytes,
            free_disk_bytes=free_bytes,
            max_height=long_max_h,
            section_duration_seconds=section_secs,
            reason=f"estimated_bytes {est_bytes} > {safety_ratio:.0%} of free disk {free_bytes}",
        )
    return DownloadPlanDecision(
        use_sections=False,
        duration_seconds=duration,
        estimated_bytes=est_bytes,
        free_disk_bytes=free_bytes,
        max_height=max_height,
        section_duration_seconds=section_secs,
        reason="fits runner disk and duration <= 2h",
    )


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


def _write_video_info_sidecar(
    video_path: Path,
    ydl: Any,
    info: Mapping[str, Any] | None,
) -> Path | None:
    """Persist sanitized yt-dlp metadata next to the downloaded MP4 for creator/title resolution."""
    if not info or not isinstance(info, Mapping):
        return None
    try:
        raw_dict = dict(info)
        sanitize_fn = getattr(ydl, "sanitize_info", None)
        sanitized = sanitize_fn(raw_dict) if callable(sanitize_fn) else raw_dict
        if not isinstance(sanitized, dict):
            sanitized = raw_dict
        compact = {
            k: sanitized.get(k)
            for k in (
                "id",
                "title",
                "fulltitle",
                "alt_title",
                "channel",
                "channel_id",
                "channel_url",
                "uploader",
                "uploader_id",
                "uploader_url",
                "creator",
                "creators",
                "webpage_url",
                "original_url",
                "duration",
                "live_status",
                "was_live",
                "language",
            )
            if sanitized.get(k) is not None
        }
        if not compact:
            return None
        sidecar_path = video_path.with_suffix(".info.json")
        sidecar_path.write_text(
            json.dumps(compact, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        return sidecar_path
    except Exception as exc:
        logger.debug("Could not write video info sidecar for %s: %s", video_path, exc)
        return None


def load_video_info_sidecar(video_path: Path) -> dict[str, Any]:
    """Load persisted yt-dlp .info.json metadata next to ``video_path`` if available."""
    sidecar_path = Path(video_path).with_suffix(".info.json")
    if not sidecar_path.is_file():
        return {}
    try:
        data = json.loads(sidecar_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def download_video(
    url: str,
    download_config: DownloadConfig,
    channel_id: str | None = None,
    overwrite: bool = False,
    scanner_config: ScannerConfig | None = None,
    *,
    max_height: int | None = None,
) -> Path:
    """Download a full video or VOD (YouTube, Kick, Twitch, custom URL) as MP4 and return the path."""
    url = validate_http_url(url)
    safe_channel_id = sanitize_filename_component(channel_id, fallback="") if channel_id else ""
    target_dir = (
        ensure_within_dir(download_config.output_dir / safe_channel_id, download_config.output_dir)
        if safe_channel_id
        else download_config.output_dir
    )
    target_dir.mkdir(parents=True, exist_ok=True)

    js_runtimes = resolve_js_runtimes(download_config.js_runtimes)
    format_selector = build_format_selector(
        download_config,
        scanner_config=scanner_config,
        max_height=max_height,
    )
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
                        if not expected_mp4.with_suffix(".info.json").is_file():
                            _write_video_info_sidecar(expected_mp4, ydl, info)
                        return expected_mp4

                    info = ydl.extract_info(url, download=True)
                    prepared = ensure_within_dir(Path(ydl.prepare_filename(info)), target_dir)
                    merged = ensure_within_dir(prepared.with_suffix(f".{safe_ext}"), target_dir)

                    if merged.is_file() and merged.stat().st_size > 0:
                        _write_video_info_sidecar(merged, ydl, info)
                        return merged
                    if prepared.is_file() and prepared.stat().st_size > 0:
                        _write_video_info_sidecar(prepared, ydl, info)
                        return prepared
                    if expected_mp4.is_file() and expected_mp4.stat().st_size > 0:
                        _write_video_info_sidecar(expected_mp4, ydl, info)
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
                redact_url_for_log(url),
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


def download_video_section(
    url: str,
    download_config: DownloadConfig,
    *,
    start_seconds: float,
    end_seconds: float,
    channel_id: str | None = None,
    part_index: int = 0,
    max_height: int | None = None,
    overwrite: bool = False,
    scanner_config: ScannerConfig | None = None,
) -> SectionDownloadResult:
    """Download a full-video time slice via yt-dlp download_ranges with fresh PO token per part."""
    if end_seconds <= start_seconds:
        raise ValueError(f"Invalid section bounds: start={start_seconds}, end={end_seconds}")

    url = validate_http_url(url)
    safe_channel_id = sanitize_filename_component(channel_id, fallback="") if channel_id else ""
    target_dir = (
        ensure_within_dir(download_config.output_dir / safe_channel_id, download_config.output_dir)
        if safe_channel_id
        else download_config.output_dir
    )
    target_dir.mkdir(parents=True, exist_ok=True)

    js_runtimes = resolve_js_runtimes(download_config.js_runtimes)
    eff_max_h = max_height if max_height is not None else download_config.long_video_max_height
    format_selector = build_format_selector(
        download_config,
        scanner_config=scanner_config,
        max_height=eff_max_h,
    )
    pot_args = (
        prepare_pot_extractor_args(
            use_po_token=download_config.use_po_token,
            mode=download_config.po_token_mode,
            server_url=download_config.po_token_server_url,
        )
        if is_youtube_url(url)
        else {}
    )

    plan = _build_attempt_plan(url, download_config, download_config.cookies_file)
    attempts: list[DownloadAttemptRecord] = []
    part_tag = f"part{int(part_index):03d}"
    requested_dur = float(end_seconds) - float(start_seconds)

    for idx, (client, use_cookies) in enumerate(plan):
        capture_logger = _CaptureYdlLogger(suppress_output=False)
        ydl_opts: dict[str, Any] = {
            "format": format_selector,
            "format_sort": list(download_config.format_sort),
            "merge_output_format": download_config.merge_output_format,
            "js_runtimes": js_runtimes,
            "outtmpl": str(target_dir / f"%(id)s_{part_tag}.%(ext)s"),
            "download_ranges": download_range_func(None, [(float(start_seconds), float(end_seconds))]),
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
                    expected_mp4 = ensure_within_dir(
                        target_dir / f"{video_id}_{part_tag}.{safe_ext}",
                        target_dir,
                    )
                    if not (expected_mp4.is_file() and expected_mp4.stat().st_size > 0 and not overwrite):
                        info = ydl.extract_info(url, download=True)
                        prepared = ensure_within_dir(Path(ydl.prepare_filename(info)), target_dir)
                        merged = ensure_within_dir(prepared.with_suffix(f".{safe_ext}"), target_dir)
                        if merged.is_file() and merged.stat().st_size > 0:
                            expected_mp4 = merged
                        elif prepared.is_file() and prepared.stat().st_size > 0:
                            expected_mp4 = prepared

                    if not expected_mp4.is_file() or expected_mp4.stat().st_size == 0:
                        raise FileNotFoundError(
                            f"Section download finished for {url}, but output missing in {target_dir}"
                        )

                    _write_video_info_sidecar(expected_mp4, ydl, info)
                    try:
                        actual_dur = get_video_duration(expected_mp4)
                    except Exception:
                        actual_dur = requested_dur
                    ignored = actual_dur > (requested_dur + 600.0)
                    return SectionDownloadResult(
                        file_path=expected_mp4,
                        requested_start_sec=float(start_seconds),
                        requested_end_sec=float(end_seconds),
                        actual_duration_sec=actual_dur,
                        ignored_sections=ignored,
                        max_height_applied=eff_max_h,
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
                "Section download attempt %d/%d failed for %s [%s %.0f-%.0fs] (client=%s, cookies=%s): %s",
                idx + 1,
                len(plan),
                url,
                part_tag,
                start_seconds,
                end_seconds,
                client or "default",
                use_cookies,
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
