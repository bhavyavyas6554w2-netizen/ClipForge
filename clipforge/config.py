"""Configuration loader for ClipForge (reads config.json and .env)."""

from __future__ import annotations

import json
import logging
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from clipforge.ai.providers import (
    AIConfig,
    DEFAULT_MAX_TOKENS,
    DEFAULT_TEMPERATURE,
    DEFAULT_TIMEOUT_SECONDS,
    SUPPORTED_AI_PROVIDERS,
    normalize_provider_name,
    parse_provider_order,
)
from clipforge.campaigns.models import (
    CampaignBrief,
    CampaignDiscoveryFilters,
    CampaignsConfig,
    normalize_platform_list,
)

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.json"

SUPPORTED_SOURCE_PLATFORMS = ("youtube", "kick", "twitch", "custom")
SUPPORTED_MUSIC_SOURCES = ("local", "drive", "local_or_drive")
SUPPORTED_MUSIC_SELECTION_MODES = ("auto_pool", "fixed")
SUPPORTED_MUSIC_POOL_STRATEGIES = ("energy_match", "round_robin", "random_no_repeat")
SUPPORTED_MUSIC_VOLUME_MODES = ("auto", "manual")
SUPPORTED_MUSIC_MOODS = ("hype", "gaming", "chill", "suspense", "cinematic", "comedy")
SUPPORTED_MUSIC_ENERGIES = ("high", "medium", "low")
SUPPORTED_STORAGE_MODES = ("auto", "lite_15gb", "high_capacity")
SUPPORTED_HEALER_MODES = ("hybrid", "auto_push", "pr", "dry_run")
SUPPORTED_CREATOR_TAG_POSITIONS = (
    "below_cam",
    "top_left",
    "top_right",
    "bottom_left",
    "bottom_right",
    "custom",
)


def resolve_timezone_value(
    raw_value: str | None = None,
    config_path: Path | str | None = None,
    *,
    fallback: str = "UTC",
) -> str:
    """Extract a clean IANA timezone string from raw env text (handling pasted JSON) or config.json."""
    candidate = str(raw_value or "").strip()
    if candidate:
        json_candidate = candidate
        if re.match(r'^["\']schedule["\']\s*:', candidate):
            json_candidate = f"{{{candidate}}}"
        if json_candidate.startswith("{"):
            try:
                parsed = json.loads(json_candidate)
                if isinstance(parsed, dict):
                    inner = parsed.get("schedule") if isinstance(parsed.get("schedule"), dict) else parsed
                    tz_val = str(inner.get("timezone") or "").strip()
                    if tz_val:
                        return tz_val
            except Exception:
                pass
        elif "\n" not in candidate and not candidate.startswith('"'):
            return candidate

    if config_path is not None:
        cfg_file = Path(config_path)
        if cfg_file.is_file():
            try:
                doc = json.loads(cfg_file.read_text(encoding="utf-8"))
                if isinstance(doc, dict) and isinstance(doc.get("schedule"), dict):
                    cfg_tz = str(doc["schedule"].get("timezone") or "").strip()
                    if cfg_tz:
                        return cfg_tz
            except Exception:
                pass

    return str(fallback or "UTC").strip() or "UTC"
SUPPORTED_LOGO_SHAPES = ("original", "rounded", "circle")
_ENV_VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def is_valid_env_var_name(value: str) -> bool:
    """Return True if value is a clean environment variable identifier (never a raw token)."""
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 64:
        return False
    if any(cleaned.startswith(prefix) for prefix in ("sk-", "ghp_", "gho_", "eyJ", "ya29.", "AIza")):
        return False
    return bool(_ENV_VAR_NAME_RE.match(cleaned))


def _safe_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_int(value: Any, default: int) -> int:
    if value is None or isinstance(value, bool) or value == "":
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num):
        return default
    return int(round(num))


def _safe_float(value: Any, default: float) -> float:
    if value is None or isinstance(value, bool) or value == "":
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return num if math.isfinite(num) else default


def _optional_clamped_percent(
    value: Any,
    min_val: float = 0.0,
    max_val: float = 100.0,
) -> float | None:
    """Parse an optional percentage field, returning None if omitted or non-finite."""
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return max(min_val, min(max_val, num))


@dataclass(frozen=True)
class ChannelConfig:
    """Configuration for a single monitored source channel (YouTube, Kick, Twitch, or custom URL)."""

    name: str
    channel_id: str = ""
    handle: str | None = None
    enabled: bool = True
    platform: str = "youtube"
    source_url: str | None = None


@dataclass(frozen=True)
class ScannerConfig:
    """Configuration for the 24h RSS + yt-dlp scanner."""

    lookback_hours: int = 24
    max_rss_entries: int = 15
    request_timeout_seconds: int = 15
    include_shorts: bool = True
    english_only: bool = True
    allow_unknown_language: bool = True


DEFAULT_FORMAT_SPEC = (
    "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=en][format_note*=original][ext=m4a]/"
    "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=en][ext=m4a]/"
    "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=en]/"
    "bestvideo[ext=mp4]+bestaudio[language^=en][ext=m4a]/"
    "bestvideo[ext=mp4]+bestaudio[language^=en]/"
    "bestvideo+bestaudio[language^=en]/"
    "best[language^=en][ext=mp4]/"
    "best[language^=en]/"
    "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=?en][ext=m4a]/"
    "bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=?en]/"
    "bestvideo[ext=mp4]+bestaudio[language^=?en][ext=m4a]/"
    "bestvideo[ext=mp4]+bestaudio[language^=?en]/"
    "bestvideo+bestaudio[language^=?en]/"
    "best[language^=?en][ext=mp4]/"
    "best[language^=?en]"
)


DEFAULT_PLAYER_CLIENTS: tuple[str, ...] = (
    "tv_downgraded",
    "tv_samsung",
    "web_embedded",
    "android_vr",
    "mweb",
    "web_safari",
    "web",
)
SUPPORTED_PO_TOKEN_MODES = ("auto", "server", "script", "off")


@dataclass(frozen=True)
class DownloadConfig:
    """Configuration for video downloading, sectioning, and 1-hour chunking."""

    output_dir: Path
    chunks_dir: Path
    format_spec: str = DEFAULT_FORMAT_SPEC
    format_sort: tuple[str, ...] = ("lang", "vcodec:h264", "ext:mp4:m4a", "acodec:aac")
    js_runtimes: tuple[str, ...] = ("deno", "node")
    use_po_token: bool = True
    po_token_mode: str = "auto"
    po_token_server_url: str = "http://127.0.0.1:4416"
    player_clients: tuple[str, ...] = DEFAULT_PLAYER_CLIENTS
    cookies_fallback: bool = True
    merge_output_format: str = "mp4"
    cookies_file: Path | None = None
    chunk_duration_seconds: int = 3600
    section_duration_seconds: int = 5400
    long_video_threshold_seconds: int = 7200
    full_download_max_hours: float = 6.0
    long_video_max_height: int = 720
    disk_safety_ratio: float = 0.50


@dataclass(frozen=True)
class MomentsConfig:
    """Configuration for Phase 2 best-moment detection and extraction."""

    clips_dir: Path
    min_clip_seconds: float = 20.0
    max_clip_seconds: float = 60.0
    target_clip_seconds: float = 45.0
    min_gap_seconds: float = 15.0
    energy_threshold_z: float = 1.0
    min_score_threshold: float = 0.5
    whisper_model: str = "base"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_cpu_threads: int = 2
    profanity_filter_enabled: bool = True
    profanity_filter_mode: str = "mask"
    custom_blocked_words: tuple[str, ...] = ()
    whisper_language: str | None = None
    freellm_model: str = "gpt-4o-mini"
    freellm_timeout_seconds: int = 90
    reencode_clips: bool = False
    deduplicate_clips: bool = True
    dedup_overlap_ratio: float = 0.5
    clip_history_file: Path | None = None
    windowed_transcription: bool = True
    use_groq_whisper: bool = True
    groq_whisper_model: str = "whisper-large-v3-turbo"
    groq_whisper_timeout_seconds: int = 120
    section_overlap_seconds: float = 15.0


@dataclass(frozen=True)
class FreeLLMConfig:
    """Configuration for OpenAI-compatible FreeLLMAPI scoring."""

    api_key: str | None = None
    base_url: str | None = None
    model: str = "gpt-4o-mini"
    timeout_seconds: int = 90

    @property
    def is_configured(self) -> bool:
        """Return True when both API key and base URL are provided."""
        return bool(self.api_key and self.base_url)


@dataclass(frozen=True)
class DriveConfig:
    """Configuration for Google Drive stage folders, state store, and Top-K selection."""

    credentials_file: Path
    token_file: Path
    aclips_folder_id: str | None = None
    cclips_folder_id: str | None = None
    pclips_folder_id: str | None = None
    music_folder_id: str | None = None
    state_folder_id: str | None = None
    aclips_folder_name: str = "Aclips"
    cclips_folder_name: str = "Cclips"
    pclips_folder_name: str = "Pclips"
    music_folder_name: str = "Music"
    state_folder_name: str = "_clipforge_state"
    top_k: int = 6


@dataclass(frozen=True)
class StorageConfig:
    """Auto-adaptive Drive quota guard and rolling batch configuration."""

    mode: str = "auto"
    safety_buffer_gb: float = 2.0
    lite_threshold_gb: float = 30.0
    lite_aclips_cap: int = 12
    high_aclips_cap: int = 200
    lite_matrix_workers: int = 3
    high_matrix_workers: int = 6
    delete_after_upload: bool = True
    state_folder_name: str = "_clipforge_state"
    soft_timeout_minutes: int = 270
    ingestion_state_file: Path = PROJECT_ROOT / "temp" / "ingestion_state.json"


@dataclass(frozen=True)
class FacecamConfig:
    """Configuration for Phase 3 facecam auto-detection and layout."""

    enabled: bool = True
    layout: str = "round"
    radius: int = 24
    size_ratio: float = 0.28
    split_ratio: float = 0.5
    position: str = "top_right"
    margin_x: int = 36
    margin_y: int = 72
    x_offset: int | None = None
    y_offset: int | None = None
    sample_frames: int = 12
    min_detection_confidence: float = 0.5
    model_path: Path | None = None
    creator_tag_enabled: bool = True
    creator_tag_position: str = "below_cam"
    creator_tag_x: float = 0.5
    creator_tag_y: float = 0.36
    creator_tag_bg_opacity: float = 0.70


@dataclass(frozen=True)
class SubtitlesConfig:
    """Configuration for Phase 3 word-level subtitle generation and styling."""

    enabled: bool = True
    font: str = "Montserrat Captions"
    size: int = 54
    position: str = "bottom"
    x_percent: float | None = None
    y_percent: float | None = None
    weight: str = "bold"
    animation: str = "karaoke_color_fill"
    filter: str = "thick_outer_stroke"
    fonts_dir: Path = PROJECT_ROOT / "assets" / "fonts"
    max_words_per_line: int = 4
    primary_color: str = "#FFFFFF"
    highlight_color: str = "#FFE600"
    whisper_model: str = "base"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_cpu_threads: int = 2
    profanity_filter_enabled: bool = True
    profanity_filter_mode: str = "mask"
    custom_blocked_words: tuple[str, ...] = ()


@dataclass(frozen=True)
class BrandingConfig:
    """Configuration for Phase 3 ClipForge branding and watermark."""

    enabled: bool = True
    brand_text: str = "ClipForge"
    logo_data_url: str = ""
    logo_path: str = ""
    logo_shape: str = "rounded"
    logo_size: int = 28
    show_logo_in_watermark: bool = True
    show_logo_in_end_card: bool = True
    watermark_position: str = "top_left"
    watermark_x_percent: float | None = None
    watermark_y_percent: float | None = None
    watermark_opacity: float = 0.78
    watermark_bg_opacity: float = 0.78
    end_card_enabled: bool = True
    end_card_seconds: float = 1.6
    end_card_subtitle: str = "Subscribe & Follow"


@dataclass(frozen=True)
class MusicTrackConfig:
    """Single background music track entry in the 4-6 track pool."""

    id: str
    title: str
    filename: str
    mood: str = "hype"
    energy: str = "medium"
    enabled: bool = True
    source_note: str = "YouTube Studio Audio Library"


def default_music_tracks() -> list[MusicTrackConfig]:
    """Return the default 6 YouTube Studio Audio Library preset slots."""
    return [
        MusicTrackConfig(
            id="track_01",
            title="Turbo Arena Rush",
            filename="turbo_arena_rush.mp3",
            mood="hype",
            energy="high",
        ),
        MusicTrackConfig(
            id="track_02",
            title="Neon Pixel Drift",
            filename="neon_pixel_drift.mp3",
            mood="gaming",
            energy="high",
        ),
        MusicTrackConfig(
            id="track_03",
            title="Lo-Fi Late Night",
            filename="lofi_late_night.mp3",
            mood="chill",
            energy="low",
        ),
        MusicTrackConfig(
            id="track_04",
            title="Shadow Clutch Tension",
            filename="shadow_clutch_tension.mp3",
            mood="suspense",
            energy="medium",
        ),
        MusicTrackConfig(
            id="track_05",
            title="Epic Horizon Rise",
            filename="epic_horizon_rise.mp3",
            mood="cinematic",
            energy="medium",
        ),
        MusicTrackConfig(
            id="track_06",
            title="Quirky Arcade Bounce",
            filename="quirky_arcade_bounce.mp3",
            mood="comedy",
            energy="medium",
        ),
    ]


@dataclass(frozen=True)
class MusicConfig:
    """Configuration for background music pooling, Drive/local lookup, and mixing."""

    enabled: bool = False
    source: str = "local_or_drive"
    local_music_dir: Path = PROJECT_ROOT / "assets" / "music"
    drive_music_folder_name: str = "Music"
    selection_mode: str = "auto_pool"
    pool_strategy: str = "energy_match"
    fixed_track_id: str = ""
    volume_mode: str = "auto"
    manual_volume: float = 0.18
    auto_duck_level_db: float = -24.0
    auto_normal_level_db: float = -15.0
    voice_volume: float = 1.0
    fade_in_seconds: float = 0.8
    fade_out_seconds: float = 1.2
    loop_if_shorter: bool = True
    tracks: list[MusicTrackConfig] = field(default_factory=default_music_tracks)
    history_file: Path | None = None


@dataclass(frozen=True)
class EditorConfig:
    """Configuration for Phase 3 editing pipeline and Stage 2 output."""

    output_dir: Path
    target_width: int = 1080
    target_height: int = 1920
    fps: int = 30
    video_crf: int = 22
    video_preset: str = "veryfast"
    audio_bitrate: str = "192k"
    facecam: FacecamConfig = field(default_factory=FacecamConfig)
    subtitles: SubtitlesConfig = field(default_factory=SubtitlesConfig)
    branding: BrandingConfig = field(default_factory=BrandingConfig)
    music: MusicConfig = field(default_factory=MusicConfig)


@dataclass(frozen=True)
class ScheduleConfig:
    """Configuration for Phase 4 daily edit/upload windows, cadence, and backlog alerts."""

    edit_start_time: str = "17:00"
    upload_start_time: str = "07:00"
    upload_interval_minutes: int = 10
    daily_upload_cap: int = 6
    backlog_alert_days: int = 7
    timezone: str = "America/New_York"
    state_file: Path = PROJECT_ROOT / "temp" / "scheduler_state.json"
    platforms: tuple[str, ...] = ("youtube", "instagram", "facebook")


@dataclass(frozen=True)
class UploaderConfig:
    """Configuration for YouTube Shorts, Instagram Reels, and Facebook Reels uploaders."""

    youtube_client_secrets_file: Path = PROJECT_ROOT / "credentials.json"
    youtube_token_file: Path = PROJECT_ROOT / "token.json"
    youtube_privacy_status: str = "public"
    youtube_category_id: str = "20"
    instagram_access_token: str | None = None
    instagram_ig_user_id: str | None = None
    instagram_graph_api_version: str = "v21.0"
    facebook_access_token: str | None = None
    facebook_page_id: str | None = None
    facebook_graph_api_version: str = "v21.0"
    public_video_base_url: str | None = None
    request_timeout_seconds: int = 120


@dataclass(frozen=True)
class GmailAlertConfig:
    """Configuration for Gmail SMTP 7-day backlog alerts."""

    email: str | None = None
    app_password: str | None = None
    to_email: str | None = None
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465

    @property
    def recipient_email(self) -> str | None:
        """Return the destination email address (defaults to sender email)."""
        return self.to_email or self.email

    @property
    def is_configured(self) -> bool:
        """Return True when sender Gmail address and app password are configured."""
        return bool(self.email and self.app_password)


@dataclass(frozen=True)
class CustomPlatformUploadConfig:
    """Upload API configuration for a user-defined custom destination platform."""

    enabled: bool = True
    endpoint_url: str = ""
    method: str = "POST"
    auth_type: str = "bearer"
    auth_header_name: str = "Authorization"
    api_key_env_var: str = ""
    payload_mode: str = "multipart_file"
    file_field_name: str = "video"
    extra_headers: dict[str, str] = field(default_factory=dict)
    extra_fields: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CustomPlatformMetricsMap:
    """Dot-notation JSON response paths for custom platform analytics."""

    views_path: str = "views"
    likes_path: str = "likes"
    comments_path: str = "comments"
    shares_path: str = "shares"
    followers_path: str = "followers"


@dataclass(frozen=True)
class CustomPlatformAnalyticsConfig:
    """Analytics API configuration for a user-defined custom destination platform."""

    enabled: bool = False
    endpoint_url: str = ""
    method: str = "GET"
    auth_type: str = "bearer"
    auth_header_name: str = "Authorization"
    api_key_env_var: str = ""
    metrics_map: CustomPlatformMetricsMap = field(default_factory=CustomPlatformMetricsMap)


@dataclass(frozen=True)
class CustomPlatformConfig:
    """Extensible plug-and-play custom destination platform (upload + analytics)."""

    id: str
    name: str
    enabled: bool = True
    accent_color: str = "#38BDF8"
    upload: CustomPlatformUploadConfig = field(default_factory=CustomPlatformUploadConfig)
    analytics: CustomPlatformAnalyticsConfig = field(default_factory=CustomPlatformAnalyticsConfig)


@dataclass(frozen=True)
class HealerConfig:
    """Configuration for built-in self-healing AI bug fixer (ClipForge Fix)."""

    enabled: bool = True
    mode: str = "hybrid"
    max_attempts_per_error: int = 2
    max_auto_push_files: int = 3
    max_auto_push_changed_lines: int = 120
    rerun_failed_workflow: bool = True
    notify_gmail_on_fix: bool = True
    notify_gmail_on_escalation: bool = True
    state_file: Path = PROJECT_ROOT / "temp" / "healer_state.json"


@dataclass(frozen=True)
class DirectUploadConfig:
    """Configuration for Direct-Upload Mode (Google Drive folder -> social platforms)."""

    enabled: bool = False
    drive_folder: str = "CVideo"
    skip_clipping_pipeline: bool = False
    delete_after_upload: bool = False
    use_ai_metadata: bool = False
    default_hashtags: tuple[str, ...] = ("#shorts", "#viral")
    title_template: str = "{filename}"
    description_template: str = ""
    platforms: tuple[str, ...] = ()
    max_uploads_per_run: int = 1
    history_filename: str = "direct_upload_history.json"


@dataclass(frozen=True)
class AppConfig:
    """Top-level application configuration."""

    brand_name: str
    channels: list[ChannelConfig]
    scanner: ScannerConfig
    download: DownloadConfig
    moments: MomentsConfig | None = None
    freellm: FreeLLMConfig | None = None
    ai: AIConfig = field(default_factory=AIConfig)
    drive: DriveConfig | None = None
    storage: StorageConfig = field(default_factory=StorageConfig)
    editor: EditorConfig | None = None
    schedule: ScheduleConfig | None = None
    uploader: UploaderConfig | None = None
    gmail_alert: GmailAlertConfig | None = None
    custom_platforms: list[CustomPlatformConfig] = field(default_factory=list)
    campaigns: CampaignsConfig = field(default_factory=CampaignsConfig)
    healer: HealerConfig = field(default_factory=HealerConfig)
    direct_upload: DirectUploadConfig = field(default_factory=DirectUploadConfig)
    raw: dict[str, Any] = field(default_factory=dict)

    def get_channel(self, identifier: str) -> ChannelConfig | None:
        """Find a channel by channel_id, handle, source_url, or case-insensitive name."""
        needle = identifier.strip().lower()
        for ch in self.channels:
            if ch.channel_id and ch.channel_id.lower() == needle:
                return ch
            if ch.name.lower() == needle:
                return ch
            if ch.handle and ch.handle.lower().lstrip("@") == needle.lstrip("@"):
                return ch
            if ch.source_url and ch.source_url.lower() == needle:
                return ch
        return None

    def get_custom_platform(self, identifier: str) -> CustomPlatformConfig | None:
        """Find a custom platform by id or case-insensitive name."""
        needle = identifier.strip().lower()
        for cp in self.custom_platforms:
            if cp.id.lower() == needle or cp.name.lower() == needle:
                return cp
        return None

    def get_campaign(self, identifier: str) -> CampaignBrief | None:
        """Find an active campaign brief by id or case-insensitive name."""
        needle = identifier.strip().lower()
        for camp in self.campaigns.active_campaigns:
            if camp.id.lower() == needle or camp.name.strip().lower() == needle:
                return camp
        return None


def _resolve_path(raw_path: str, base_dir: Path) -> Path:
    path = Path(raw_path)
    return path if path.is_absolute() else (base_dir / path).resolve()


def load_config(
    config_path: Path | str = DEFAULT_CONFIG_PATH,
    env_path: Path | str | None = None,
) -> AppConfig:
    """Load .env environment variables and config.json into an AppConfig."""
    cfg_path = Path(config_path).resolve()
    base_dir = cfg_path.parent

    if env_path is not None:
        load_dotenv(dotenv_path=Path(env_path), override=False)
    else:
        default_env = base_dir / ".env"
        if default_env.is_file():
            load_dotenv(dotenv_path=default_env, override=False)

    if not cfg_path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {cfg_path}")

    with cfg_path.open("r", encoding="utf-8") as fh:
        raw_loaded: Any = json.load(fh)
    if not isinstance(raw_loaded, dict):
        raise ValueError(f"Configuration root in {cfg_path} must be a JSON object.")
    data: dict[str, Any] = raw_loaded

    channels: list[ChannelConfig] = []
    raw_channels = data.get("channels")
    if isinstance(raw_channels, list):
        for ch in raw_channels:
            if not isinstance(ch, dict):
                continue
            raw_plat = str(ch.get("platform") or "youtube").strip().lower()
            plat = raw_plat if raw_plat in SUPPORTED_SOURCE_PLATFORMS else "custom"
            raw_url = ch.get("source_url")
            channels.append(
                ChannelConfig(
                    name=str(ch.get("name") or ""),
                    channel_id=str(ch.get("channel_id") or ""),
                    handle=ch.get("handle"),
                    enabled=bool(ch.get("enabled", True)),
                    platform=plat,
                    source_url=str(raw_url).strip() if raw_url else None,
                )
            )

    scanner_raw = _safe_dict(data.get("scanner"))
    scanner = ScannerConfig(
        lookback_hours=max(1, min(720, _safe_int(scanner_raw.get("lookback_hours"), 24))),
        max_rss_entries=max(1, min(100, _safe_int(scanner_raw.get("max_rss_entries"), 15))),
        request_timeout_seconds=max(1, min(300, _safe_int(scanner_raw.get("request_timeout_seconds"), 15))),
        include_shorts=bool(scanner_raw.get("include_shorts", True)),
        english_only=bool(scanner_raw.get("english_only", True)),
        allow_unknown_language=bool(scanner_raw.get("allow_unknown_language", True)),
    )

    dl_raw = _safe_dict(data.get("download"))
    env_cookies = os.getenv("YT_COOKIES_FILE", "").strip()
    raw_cookies = env_cookies or str(dl_raw.get("cookies_file") or "").strip()
    cookies_path = _resolve_path(raw_cookies, base_dir) if raw_cookies else None

    raw_js_runtimes = dl_raw.get("js_runtimes")
    js_runtimes = (
        tuple(str(r).strip() for r in raw_js_runtimes if str(r).strip())
        if isinstance(raw_js_runtimes, (list, tuple))
        else ("deno", "node")
    ) or ("deno", "node")

    raw_pot_mode = str(dl_raw.get("po_token_mode") or "auto").strip().lower()
    po_token_mode = raw_pot_mode if raw_pot_mode in SUPPORTED_PO_TOKEN_MODES else "auto"

    raw_pot_url = (
        os.getenv("YT_POT_SERVER_URL", "").strip()
        or str(dl_raw.get("po_token_server_url") or "http://127.0.0.1:4416").strip()
        or "http://127.0.0.1:4416"
    )
    raw_clients = dl_raw.get("player_clients")
    player_clients = (
        tuple(str(c).strip() for c in raw_clients if str(c).strip())
        if isinstance(raw_clients, (list, tuple))
        else DEFAULT_PLAYER_CLIENTS
    ) or DEFAULT_PLAYER_CLIENTS

    env_use_pot = os.getenv("YT_USE_PO_TOKEN", "").strip().lower()
    if env_use_pot in {"0", "false", "no", "off"}:
        use_po_token = False
    elif env_use_pot in {"1", "true", "yes", "on"}:
        use_po_token = True
    else:
        use_po_token = bool(dl_raw.get("use_po_token", True))

    raw_format_sort = dl_raw.get("format_sort")
    download = DownloadConfig(
        output_dir=_resolve_path(str(dl_raw.get("output_dir") or "temp/downloads"), base_dir),
        chunks_dir=_resolve_path(str(dl_raw.get("chunks_dir") or "temp/chunks"), base_dir),
        format_spec=str(dl_raw.get("format_spec") or DEFAULT_FORMAT_SPEC),
        format_sort=(
            tuple(str(s) for s in raw_format_sort if str(s).strip())
            if isinstance(raw_format_sort, (list, tuple))
            else ("lang", "vcodec:h264", "ext:mp4:m4a", "acodec:aac")
        ),
        js_runtimes=js_runtimes,
        use_po_token=use_po_token,
        po_token_mode=po_token_mode,
        po_token_server_url=raw_pot_url,
        player_clients=player_clients,
        cookies_fallback=bool(dl_raw.get("cookies_fallback", True)),
        merge_output_format=str(dl_raw.get("merge_output_format") or "mp4"),
        cookies_file=cookies_path,
        chunk_duration_seconds=max(60, _safe_int(dl_raw.get("chunk_duration_seconds"), 3600)),
        section_duration_seconds=max(
            300, _safe_int(dl_raw.get("section_duration_seconds"), 5400)
        ),
        long_video_threshold_seconds=max(
            600, _safe_int(dl_raw.get("long_video_threshold_seconds"), 7200)
        ),
        full_download_max_hours=max(
            0.5, _safe_float(dl_raw.get("full_download_max_hours"), 6.0)
        ),
        long_video_max_height=max(
            360, _safe_int(dl_raw.get("long_video_max_height"), 720)
        ),
        disk_safety_ratio=max(
            0.1, min(0.9, _safe_float(dl_raw.get("disk_safety_ratio"), 0.50))
        ),
    )

    moments_raw = _safe_dict(data.get("moments"))
    raw_lang = moments_raw.get("whisper_language")
    raw_overlap = _safe_float(moments_raw.get("dedup_overlap_ratio"), 0.5)
    min_clip_s = max(1.0, min(600.0, _safe_float(moments_raw.get("min_clip_seconds"), 20.0)))
    max_clip_s = max(min_clip_s, min(600.0, _safe_float(moments_raw.get("max_clip_seconds"), 60.0)))
    target_clip_s = max(min_clip_s, min(max_clip_s, _safe_float(moments_raw.get("target_clip_seconds"), 45.0)))
    moments = MomentsConfig(
        clips_dir=_resolve_path(str(moments_raw.get("clips_dir") or "temp/aclips"), base_dir),
        min_clip_seconds=min_clip_s,
        max_clip_seconds=max_clip_s,
        target_clip_seconds=target_clip_s,
        min_gap_seconds=max(0.0, min(600.0, _safe_float(moments_raw.get("min_gap_seconds"), 15.0))),
        energy_threshold_z=max(-5.0, min(20.0, _safe_float(moments_raw.get("energy_threshold_z"), 1.0))),
        min_score_threshold=max(0.0, min(1.0, _safe_float(moments_raw.get("min_score_threshold"), 0.5))),
        whisper_model=str(moments_raw.get("whisper_model") or "base"),
        whisper_device=str(moments_raw.get("whisper_device") or "cpu"),
        whisper_compute_type=str(moments_raw.get("whisper_compute_type") or "int8"),
        whisper_cpu_threads=max(1, min(32, _safe_int(moments_raw.get("whisper_cpu_threads"), 2))),
        whisper_language=str(raw_lang).strip() if raw_lang else None,
        freellm_model=str(moments_raw.get("freellm_model") or "gpt-4o-mini"),
        freellm_timeout_seconds=max(10, min(600, _safe_int(moments_raw.get("freellm_timeout_seconds"), 90))),
        reencode_clips=bool(moments_raw.get("reencode_clips", False)),
        deduplicate_clips=bool(moments_raw.get("deduplicate_clips", True)),
        dedup_overlap_ratio=max(0.1, min(1.0, raw_overlap)),
        clip_history_file=_resolve_path(
            str(moments_raw.get("clip_history_file") or "temp/clip_history.json"), base_dir
        ),
        windowed_transcription=bool(moments_raw.get("windowed_transcription", True)),
        use_groq_whisper=bool(moments_raw.get("use_groq_whisper", True)),
        groq_whisper_model=str(
            moments_raw.get("groq_whisper_model") or "whisper-large-v3-turbo"
        ).strip()
        or "whisper-large-v3-turbo",
        groq_whisper_timeout_seconds=max(
            15, _safe_int(moments_raw.get("groq_whisper_timeout_seconds"), 120)
        ),
        section_overlap_seconds=max(
            0.0, min(60.0, _safe_float(moments_raw.get("section_overlap_seconds"), 15.0))
        ),
    )

    freellm_key = os.getenv("FREELLM_API_KEY", "").strip() or None
    freellm_base = os.getenv("FREELLM_BASE_URL", "").strip() or None
    freellm_model = os.getenv("FREELLM_MODEL", "").strip() or moments.freellm_model
    freellm = FreeLLMConfig(
        api_key=freellm_key,
        base_url=freellm_base,
        model=freellm_model,
        timeout_seconds=moments.freellm_timeout_seconds,
    )

    ai_raw = data.get("ai") or {}
    if not isinstance(ai_raw, dict):
        ai_raw = {}
    if ai_raw.get("api_key"):
        logger.warning(
            "Ignoring 'ai.api_key' in config.json; API keys must only be set via environment variables or GitHub Secrets."
        )
    ai_provider = normalize_provider_name(
        os.getenv("LLM_PROVIDER", "").strip() or str(ai_raw.get("provider") or "auto"),
        default="auto",
    )
    ai_model = os.getenv("LLM_MODEL", "").strip() or str(ai_raw.get("model") or "").strip()
    ai_base_url = os.getenv("LLM_BASE_URL", "").strip() or str(ai_raw.get("base_url") or "").strip()
    raw_temp = ai_raw.get("temperature", DEFAULT_TEMPERATURE)
    ai_temp = max(
        0.0,
        min(2.0, float(DEFAULT_TEMPERATURE if raw_temp is None else raw_temp)),
    )
    raw_max_tokens = ai_raw.get("max_tokens", DEFAULT_MAX_TOKENS)
    ai_max_tokens = max(
        64,
        int(DEFAULT_MAX_TOKENS if raw_max_tokens is None else raw_max_tokens),
    )
    raw_ai_timeout = ai_raw.get(
        "timeout_seconds",
        moments_raw.get("freellm_timeout_seconds", DEFAULT_TIMEOUT_SECONDS),
    )
    ai_timeout = max(
        10,
        int(DEFAULT_TIMEOUT_SECONDS if raw_ai_timeout is None else raw_ai_timeout),
    )
    raw_fallbacks = ai_raw.get("fallback_providers") or []
    fallbacks: list[str] = []
    if isinstance(raw_fallbacks, (list, tuple)):
        for fb in raw_fallbacks:
            norm_fb = normalize_provider_name(str(fb), default="auto")
            if norm_fb != "auto" and norm_fb not in fallbacks:
                fallbacks.append(norm_fb)
    raw_provider_order = ai_raw.get("provider_order")
    ai_provider_order = (
        parse_provider_order(raw_provider_order)
        if raw_provider_order not in (None, "", [])
        else ()
    )
    ai = AIConfig(
        provider=ai_provider,
        model=ai_model,
        base_url=ai_base_url,
        temperature=ai_temp,
        max_tokens=ai_max_tokens,
        timeout_seconds=ai_timeout,
        fallback_providers=tuple(fallbacks),
        legacy_freellm_model=moments.freellm_model,
        provider_order=ai_provider_order,
    )

    editor_raw = _safe_dict(data.get("editor"))
    facecam_raw = _safe_dict(editor_raw.get("facecam"))
    subtitles_raw = _safe_dict(editor_raw.get("subtitles"))
    branding_raw = _safe_dict(editor_raw.get("branding"))
    music_raw = _safe_dict(editor_raw.get("music"))

    drive_raw = _safe_dict(data.get("drive"))
    storage_raw = _safe_dict(data.get("storage"))
    creds_env = os.getenv("GOOGLE_DRIVE_CREDENTIALS_FILE", "").strip() or "credentials.json"
    token_env = os.getenv("GOOGLE_TOKEN_FILE", "").strip() or "token.json"
    drive_music_name = str(
        drive_raw.get("music_folder_name")
        or music_raw.get("drive_music_folder_name")
        or "Music"
    ).strip() or "Music"
    state_folder_name = (
        str(
            drive_raw.get("state_folder_name")
            or storage_raw.get("state_folder_name")
            or "_clipforge_state"
        ).strip()
        or "_clipforge_state"
    )
    drive = DriveConfig(
        credentials_file=_resolve_path(creds_env, base_dir),
        token_file=_resolve_path(token_env, base_dir),
        aclips_folder_id=os.getenv("DRIVE_ACLIPS_FOLDER_ID", "").strip() or None,
        cclips_folder_id=os.getenv("DRIVE_CCLIPS_FOLDER_ID", "").strip() or None,
        pclips_folder_id=os.getenv("DRIVE_PCLIPS_FOLDER_ID", "").strip() or None,
        music_folder_id=os.getenv("DRIVE_MUSIC_FOLDER_ID", "").strip() or None,
        state_folder_id=os.getenv("DRIVE_STATE_FOLDER_ID", "").strip() or None,
        aclips_folder_name=str(drive_raw.get("aclips_folder_name") or "Aclips"),
        cclips_folder_name=str(drive_raw.get("cclips_folder_name") or "Cclips"),
        pclips_folder_name=str(drive_raw.get("pclips_folder_name") or "Pclips"),
        music_folder_name=drive_music_name,
        state_folder_name=state_folder_name,
        top_k=max(1, min(100, _safe_int(drive_raw.get("top_k"), 6))),
    )

    raw_storage_mode = str(
        os.getenv("CLIPFORGE_STORAGE_MODE", "").strip()
        or storage_raw.get("mode", "auto")
    ).strip().lower()
    storage_mode = raw_storage_mode if raw_storage_mode in SUPPORTED_STORAGE_MODES else "auto"
    storage = StorageConfig(
        mode=storage_mode,
        safety_buffer_gb=max(0.25, _safe_float(storage_raw.get("safety_buffer_gb"), 2.0)),
        lite_threshold_gb=max(2.0, _safe_float(storage_raw.get("lite_threshold_gb"), 30.0)),
        lite_aclips_cap=max(1, _safe_int(storage_raw.get("lite_aclips_cap"), 12)),
        high_aclips_cap=max(1, _safe_int(storage_raw.get("high_aclips_cap"), 200)),
        lite_matrix_workers=max(1, min(5, _safe_int(storage_raw.get("lite_matrix_workers"), 3))),
        high_matrix_workers=max(1, min(10, _safe_int(storage_raw.get("high_matrix_workers"), 6))),
        delete_after_upload=bool(storage_raw.get("delete_after_upload", True)),
        state_folder_name=state_folder_name,
        soft_timeout_minutes=max(15, min(350, _safe_int(storage_raw.get("soft_timeout_minutes"), 270))),
        ingestion_state_file=_resolve_path(
            str(storage_raw.get("ingestion_state_file") or "temp/ingestion_state.json"),
            base_dir,
        ),
    )

    raw_model_path = str(facecam_raw.get("model_path") or "").strip()
    raw_ct_pos = str(facecam_raw.get("creator_tag_position") or "below_cam").strip().lower().replace("-", "_")
    ct_pos = raw_ct_pos if raw_ct_pos in SUPPORTED_CREATOR_TAG_POSITIONS else "below_cam"
    ct_x = max(0.0, min(1.0, _safe_float(facecam_raw.get("creator_tag_x"), 0.5)))
    ct_y = max(0.0, min(1.0, _safe_float(facecam_raw.get("creator_tag_y"), 0.36)))
    ct_bg_op = max(0.0, min(1.0, _safe_float(facecam_raw.get("creator_tag_bg_opacity"), 0.70)))
    facecam = FacecamConfig(
        enabled=bool(facecam_raw.get("enabled", True)),
        layout=str(facecam_raw.get("layout") or "round"),
        radius=max(0, min(200, _safe_int(facecam_raw.get("radius"), 24))),
        size_ratio=max(0.1, min(0.8, _safe_float(facecam_raw.get("size_ratio"), 0.28))),
        split_ratio=max(0.1, min(0.9, _safe_float(facecam_raw.get("split_ratio"), 0.5))),
        position=str(facecam_raw.get("position") or "top_right"),
        margin_x=max(0, min(400, _safe_int(facecam_raw.get("margin_x"), 36))),
        margin_y=max(0, min(600, _safe_int(facecam_raw.get("margin_y"), 72))),
        x_offset=_safe_int(facecam_raw["x_offset"], 0) if facecam_raw.get("x_offset") is not None else None,
        y_offset=_safe_int(facecam_raw["y_offset"], 0) if facecam_raw.get("y_offset") is not None else None,
        sample_frames=max(1, min(60, _safe_int(facecam_raw.get("sample_frames"), 12))),
        min_detection_confidence=max(
            0.1, min(0.99, _safe_float(facecam_raw.get("min_detection_confidence"), 0.5))
        ),
        model_path=_resolve_path(raw_model_path, base_dir)
        if raw_model_path
        else _resolve_path("assets/models/blaze_face_short_range.tflite", base_dir),
        creator_tag_enabled=bool(facecam_raw.get("creator_tag_enabled", True)),
        creator_tag_position=ct_pos,
        creator_tag_x=ct_x,
        creator_tag_y=ct_y,
        creator_tag_bg_opacity=ct_bg_op,
    )

    sub_pos = str(subtitles_raw.get("position") or "bottom").strip().lower().replace("-", "_")
    if sub_pos not in {"top", "center", "bottom", "custom"}:
        sub_pos = "bottom"
    raw_prof_mode = str(subtitles_raw.get("profanity_filter_mode") or "mask").strip().lower()
    prof_mode = raw_prof_mode if raw_prof_mode in {"mask", "remove", "off"} else "mask"
    raw_custom_blocked = subtitles_raw.get("custom_blocked_words") or ()
    if isinstance(raw_custom_blocked, str):
        raw_custom_blocked = [raw_custom_blocked]
    elif not isinstance(raw_custom_blocked, (list, tuple)):
        raw_custom_blocked = ()
    custom_blocked = tuple(
        str(w).strip() for w in raw_custom_blocked if str(w).strip()
    )
    subtitles = SubtitlesConfig(
        enabled=bool(subtitles_raw.get("enabled", True)),
        font=str(subtitles_raw.get("font") or "Montserrat Captions"),
        size=max(12, min(140, _safe_int(subtitles_raw.get("size"), 54))),
        position=sub_pos,
        x_percent=_optional_clamped_percent(subtitles_raw.get("x_percent"), 0.0, 100.0),
        y_percent=_optional_clamped_percent(subtitles_raw.get("y_percent"), 0.0, 100.0),
        weight=str(subtitles_raw.get("weight") or "bold"),
        animation=str(subtitles_raw.get("animation") or "karaoke_color_fill"),
        filter=str(subtitles_raw.get("filter") or "thick_outer_stroke"),
        fonts_dir=_resolve_path(str(subtitles_raw.get("fonts_dir") or "assets/fonts"), base_dir),
        max_words_per_line=max(1, min(10, _safe_int(subtitles_raw.get("max_words_per_line"), 4))),
        primary_color=str(subtitles_raw.get("primary_color") or "#FFFFFF"),
        highlight_color=str(subtitles_raw.get("highlight_color") or "#FFE600"),
        whisper_model=str(subtitles_raw.get("whisper_model") or moments.whisper_model),
        whisper_device=str(subtitles_raw.get("whisper_device") or moments.whisper_device),
        whisper_compute_type=str(
            subtitles_raw.get("whisper_compute_type") or moments.whisper_compute_type
        ),
        whisper_cpu_threads=max(
            1, min(32, _safe_int(subtitles_raw.get("whisper_cpu_threads"), moments.whisper_cpu_threads))
        ),
        profanity_filter_enabled=bool(subtitles_raw.get("profanity_filter_enabled", True)),
        profanity_filter_mode=prof_mode,
        custom_blocked_words=custom_blocked,
    )

    brand_name = str(data.get("brand_name") or "ClipForge")
    wm_pos = str(branding_raw.get("watermark_position") or "top_left").strip().lower().replace("-", "_")
    if wm_pos not in {
        "top_left",
        "top_right",
        "bottom_left",
        "bottom_right",
        "custom",
        "none",
        "off",
        "disabled",
    }:
        wm_pos = "top_left"
    raw_logo_shape = str(branding_raw.get("logo_shape") or "rounded").strip().lower()
    logo_shape = raw_logo_shape if raw_logo_shape in SUPPORTED_LOGO_SHAPES else "rounded"
    logo_size = max(14, min(96, _safe_int(branding_raw.get("logo_size"), 28)))
    branding = BrandingConfig(
        enabled=bool(branding_raw.get("enabled", True)),
        brand_text=str(branding_raw.get("brand_text", brand_name) or brand_name),
        logo_data_url=str(branding_raw.get("logo_data_url") or "").strip(),
        logo_path=str(branding_raw.get("logo_path") or "").strip(),
        logo_shape=logo_shape,
        logo_size=logo_size,
        show_logo_in_watermark=bool(branding_raw.get("show_logo_in_watermark", True)),
        show_logo_in_end_card=bool(branding_raw.get("show_logo_in_end_card", True)),
        watermark_position=wm_pos,
        watermark_x_percent=_optional_clamped_percent(
            branding_raw.get("watermark_x_percent"), 0.0, 100.0
        ),
        watermark_y_percent=_optional_clamped_percent(
            branding_raw.get("watermark_y_percent"), 0.0, 100.0
        ),
        watermark_opacity=max(0.15, min(1.0, _safe_float(branding_raw.get("watermark_opacity"), 0.78))),
        watermark_bg_opacity=max(0.0, min(1.0, _safe_float(branding_raw.get("watermark_bg_opacity"), 0.78))),
        end_card_enabled=bool(branding_raw.get("end_card_enabled", True)),
        end_card_seconds=max(0.0, min(10.0, _safe_float(branding_raw.get("end_card_seconds"), 1.6))),
        end_card_subtitle=str(branding_raw.get("end_card_subtitle") or "Subscribe & Follow"),
    )

    music_source = str(music_raw.get("source") or "local_or_drive").strip().lower()
    if music_source not in SUPPORTED_MUSIC_SOURCES:
        music_source = "local_or_drive"
    music_sel_mode = str(music_raw.get("selection_mode") or "auto_pool").strip().lower()
    if music_sel_mode not in SUPPORTED_MUSIC_SELECTION_MODES:
        music_sel_mode = "auto_pool"
    music_strategy = str(music_raw.get("pool_strategy") or "energy_match").strip().lower()
    if music_strategy not in SUPPORTED_MUSIC_POOL_STRATEGIES:
        music_strategy = "energy_match"
    music_vol_mode = str(music_raw.get("volume_mode") or "auto").strip().lower()
    if music_vol_mode not in SUPPORTED_MUSIC_VOLUME_MODES:
        music_vol_mode = "auto"

    if "tracks" in music_raw and isinstance(music_raw["tracks"], list):
        music_tracks: list[MusicTrackConfig] = []
        for idx, tr in enumerate(music_raw["tracks"]):
            if not isinstance(tr, dict):
                continue
            tr_id = str(tr.get("id") or f"track_{idx + 1:02d}").strip()
            tr_mood = str(tr.get("mood") or "hype").strip().lower()
            if tr_mood not in SUPPORTED_MUSIC_MOODS:
                tr_mood = "hype"
            tr_energy = str(tr.get("energy") or "medium").strip().lower()
            if tr_energy not in SUPPORTED_MUSIC_ENERGIES:
                tr_energy = "medium"
            music_tracks.append(
                MusicTrackConfig(
                    id=tr_id,
                    title=str(tr.get("title") or tr_id).strip(),
                    filename=str(tr.get("filename") or "").strip(),
                    mood=tr_mood,
                    energy=tr_energy,
                    enabled=bool(tr.get("enabled", True)),
                    source_note=str(
                        tr.get("source_note") or "YouTube Studio Audio Library"
                    ).strip(),
                )
            )
    else:
        music_tracks = default_music_tracks()

    raw_manual_vol = _safe_float(music_raw.get("manual_volume"), 0.18)
    raw_voice_vol = _safe_float(music_raw.get("voice_volume"), 1.0)
    raw_normal_db = _safe_float(music_raw.get("auto_normal_level_db"), -15.0)
    raw_duck_db = _safe_float(music_raw.get("auto_duck_level_db"), -24.0)
    raw_music_hist = str(music_raw.get("history_file") or "temp/music_history.json").strip()
    music = MusicConfig(
        enabled=bool(music_raw.get("enabled", False)),
        source=music_source,
        local_music_dir=_resolve_path(
            str(music_raw.get("local_music_dir") or "assets/music"), base_dir
        ),
        drive_music_folder_name=str(
            music_raw.get("drive_music_folder_name") or drive.music_folder_name or "Music"
        ).strip()
        or "Music",
        selection_mode=music_sel_mode,
        pool_strategy=music_strategy,
        fixed_track_id=str(music_raw.get("fixed_track_id") or "").strip(),
        volume_mode=music_vol_mode,
        manual_volume=max(0.0, min(1.0, raw_manual_vol)),
        auto_duck_level_db=max(-48.0, min(0.0, raw_duck_db)),
        auto_normal_level_db=max(-40.0, min(0.0, raw_normal_db)),
        voice_volume=max(0.0, min(1.5, raw_voice_vol)),
        fade_in_seconds=max(0.0, min(10.0, _safe_float(music_raw.get("fade_in_seconds"), 0.8))),
        fade_out_seconds=max(0.0, min(10.0, _safe_float(music_raw.get("fade_out_seconds"), 1.2))),
        loop_if_shorter=bool(music_raw.get("loop_if_shorter", True)),
        tracks=music_tracks,
        history_file=_resolve_path(raw_music_hist, base_dir),
    )

    editor = EditorConfig(
        output_dir=_resolve_path(str(editor_raw.get("output_dir") or "temp/cclips"), base_dir),
        target_width=max(64, min(2160, _safe_int(editor_raw.get("target_width"), 1080))),
        target_height=max(64, min(3840, _safe_int(editor_raw.get("target_height"), 1920))),
        fps=max(15, min(60, _safe_int(editor_raw.get("fps"), 30))),
        video_crf=max(14, min(35, _safe_int(editor_raw.get("video_crf"), 22))),
        video_preset=str(editor_raw.get("video_preset") or "veryfast"),
        audio_bitrate=str(editor_raw.get("audio_bitrate") or "192k"),
        facecam=facecam,
        subtitles=subtitles,
        branding=branding,
        music=music,
    )

    schedule_raw = _safe_dict(data.get("schedule"))
    raw_platforms = schedule_raw.get("platforms")
    if isinstance(raw_platforms, (list, tuple)):
        schedule_platforms = tuple(str(p).strip().lower() for p in raw_platforms if str(p).strip())
    else:
        schedule_platforms = ("youtube", "instagram", "facebook")
    schedule = ScheduleConfig(
        edit_start_time=str(schedule_raw.get("edit_start_time") or "05:00"),
        upload_start_time=str(schedule_raw.get("upload_start_time") or "07:00"),
        upload_interval_minutes=max(1, min(120, _safe_int(schedule_raw.get("upload_interval_minutes"), 10))),
        daily_upload_cap=max(0, min(50, _safe_int(schedule_raw.get("daily_upload_cap"), 6))),
        backlog_alert_days=max(1, min(90, _safe_int(schedule_raw.get("backlog_alert_days"), 7))),
        timezone=resolve_timezone_value(
            os.getenv("CLIPFORGE_TIMEZONE", ""),
            fallback=str(schedule_raw.get("timezone") or "UTC"),
        ),
        state_file=_resolve_path(
            str(schedule_raw.get("state_file") or "temp/scheduler_state.json"), base_dir
        ),
        platforms=schedule_platforms,
    )

    uploader_raw = _safe_dict(data.get("uploader"))
    yt_secrets_env = os.getenv("YOUTUBE_CLIENT_SECRETS_FILE", "").strip() or creds_env
    yt_token_env = os.getenv("YOUTUBE_TOKEN_FILE", "").strip() or token_env
    graph_ver = str(uploader_raw.get("graph_api_version") or "v21.0")
    uploader = UploaderConfig(
        youtube_client_secrets_file=_resolve_path(yt_secrets_env, base_dir),
        youtube_token_file=_resolve_path(yt_token_env, base_dir),
        youtube_privacy_status=str(uploader_raw.get("youtube_privacy_status") or "public"),
        youtube_category_id=str(uploader_raw.get("youtube_category_id") or "20"),
        instagram_access_token=os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip() or None,
        instagram_ig_user_id=os.getenv("INSTAGRAM_IG_USER_ID", "").strip() or None,
        instagram_graph_api_version=str(uploader_raw.get("instagram_graph_api_version") or graph_ver),
        facebook_access_token=os.getenv("FACEBOOK_ACCESS_TOKEN", "").strip() or None,
        facebook_page_id=os.getenv("FACEBOOK_PAGE_ID", "").strip() or None,
        facebook_graph_api_version=str(uploader_raw.get("facebook_graph_api_version") or graph_ver),
        public_video_base_url=os.getenv("PUBLIC_VIDEO_BASE_URL", "").strip() or None,
        request_timeout_seconds=max(5, min(600, _safe_int(uploader_raw.get("request_timeout_seconds"), 120))),
    )

    gmail_alert = GmailAlertConfig(
        email=os.getenv("GMAIL_ALERT_EMAIL", "").strip() or None,
        app_password=os.getenv("GMAIL_APP_PASSWORD", "").strip() or None,
        to_email=os.getenv("GMAIL_ALERT_TO", "").strip() or None,
        smtp_host=os.getenv("GMAIL_SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com",
        smtp_port=int(os.getenv("GMAIL_SMTP_PORT", "465").strip() or "465"),
    )

    custom_platforms: list[CustomPlatformConfig] = []
    for idx, cp_raw in enumerate(data.get("custom_platforms") or []):
        if not isinstance(cp_raw, dict):
            continue
        cp_id = str(cp_raw.get("id") or f"custom_{idx + 1}").strip().lower()
        cp_name = str(cp_raw.get("name") or cp_id).strip()
        up_raw = cp_raw.get("upload") or {}
        an_raw = cp_raw.get("analytics") or {}
        mmap_raw = an_raw.get("metrics_map") or {}

        up_env = str(up_raw.get("api_key_env_var") or "").strip()
        if up_env and not is_valid_env_var_name(up_env):
            logger.warning(
                "Custom platform '%s' upload.api_key_env_var does not look like an env var name; "
                "never place raw secrets in config.json.",
                cp_id,
            )
        an_env = str(an_raw.get("api_key_env_var") or "").strip()
        if an_env and not is_valid_env_var_name(an_env):
            logger.warning(
                "Custom platform '%s' analytics.api_key_env_var does not look like an env var name; "
                "never place raw secrets in config.json.",
                cp_id,
            )

        up_method = str(up_raw.get("method") or "POST").strip().upper()
        if up_method not in {"POST", "PUT"}:
            up_method = "POST"
        up_auth = str(up_raw.get("auth_type") or "bearer").strip().lower()
        if up_auth not in {"bearer", "header", "none"}:
            up_auth = "bearer"
        up_payload = str(up_raw.get("payload_mode") or "multipart_file").strip().lower()
        if up_payload not in {"multipart_file", "json_video_url"}:
            up_payload = "multipart_file"

        an_method = str(an_raw.get("method") or "GET").strip().upper()
        if an_method not in {"GET", "POST"}:
            an_method = "GET"
        an_auth = str(an_raw.get("auth_type") or "bearer").strip().lower()
        if an_auth not in {"bearer", "header", "none"}:
            an_auth = "bearer"

        raw_extra_headers = up_raw.get("extra_headers")
        extra_headers = (
            {str(k): str(v) for k, v in raw_extra_headers.items()}
            if isinstance(raw_extra_headers, dict)
            else {}
        )
        raw_extra_fields = up_raw.get("extra_fields")
        extra_fields = dict(raw_extra_fields) if isinstance(raw_extra_fields, dict) else {}

        custom_platforms.append(
            CustomPlatformConfig(
                id=cp_id,
                name=cp_name,
                enabled=bool(cp_raw.get("enabled", True)),
                accent_color=str(cp_raw.get("accent_color") or "#38BDF8").strip() or "#38BDF8",
                upload=CustomPlatformUploadConfig(
                    enabled=bool(up_raw.get("enabled", True)),
                    endpoint_url=str(up_raw.get("endpoint_url") or "").strip(),
                    method=up_method,
                    auth_type=up_auth,
                    auth_header_name=str(up_raw.get("auth_header_name") or "Authorization").strip() or "Authorization",
                    api_key_env_var=up_env,
                    payload_mode=up_payload,
                    file_field_name=str(up_raw.get("file_field_name") or "video").strip() or "video",
                    extra_headers=extra_headers,
                    extra_fields=extra_fields,
                ),
                analytics=CustomPlatformAnalyticsConfig(
                    enabled=bool(an_raw.get("enabled", False)),
                    endpoint_url=str(an_raw.get("endpoint_url") or "").strip(),
                    method=an_method,
                    auth_type=an_auth,
                    auth_header_name=str(an_raw.get("auth_header_name") or "Authorization").strip() or "Authorization",
                    api_key_env_var=an_env,
                    metrics_map=CustomPlatformMetricsMap(
                        views_path=str(mmap_raw.get("views_path") or "views").strip() or "views",
                        likes_path=str(mmap_raw.get("likes_path") or "likes").strip() or "likes",
                        comments_path=str(mmap_raw.get("comments_path") or "comments").strip() or "comments",
                        shares_path=str(mmap_raw.get("shares_path") or "shares").strip() or "shares",
                        followers_path=str(mmap_raw.get("followers_path") or "followers").strip() or "followers",
                    ),
                ),
            )
        )

    campaigns_raw = data.get("campaigns") or {}
    if not isinstance(campaigns_raw, dict):
        campaigns_raw = {}
    disc_env_var = str(
        campaigns_raw.get("discovery_api_key_env_var") or "CAMPAIGN_DISCOVERY_API_KEY"
    ).strip() or "CAMPAIGN_DISCOVERY_API_KEY"
    if disc_env_var and not is_valid_env_var_name(disc_env_var):
        logger.warning(
            "campaigns.discovery_api_key_env_var does not look like an env var name; "
            "never place raw API keys in config.json."
        )

    filters_raw = campaigns_raw.get("filters") or {}
    if not isinstance(filters_raw, dict):
        filters_raw = {}
    raw_allowed_plats = filters_raw.get("allowed_platforms")
    allowed_plats = (
        normalize_platform_list(raw_allowed_plats)
        if raw_allowed_plats is not None
        else ("youtube", "instagram")
    )
    campaign_filters = CampaignDiscoveryFilters(
        min_cpm_usd=max(0.0, float(filters_raw.get("min_cpm_usd", 1.0) or 0.0)),
        min_remaining_budget_usd=max(
            0.0, float(filters_raw.get("min_remaining_budget_usd", 500.0) or 0.0)
        ),
        allowed_platforms=allowed_plats,
        open_only=bool(filters_raw.get("open_only", True)),
    )

    raw_min_score = campaigns_raw.get("min_compliance_score", 70)
    min_compliance_score = max(0, min(100, int(70 if raw_min_score is None else raw_min_score)))

    active_campaigns: list[CampaignBrief] = []
    for idx, camp_raw in enumerate(campaigns_raw.get("active_campaigns") or []):
        if isinstance(camp_raw, dict):
            active_campaigns.append(CampaignBrief.from_dict(camp_raw, index=idx))

    campaigns = CampaignsConfig(
        enabled=bool(campaigns_raw.get("enabled", False)),
        discovery_feed_url=str(campaigns_raw.get("discovery_feed_url") or "").strip(),
        discovery_api_key_env_var=disc_env_var,
        filters=campaign_filters,
        min_compliance_score=min_compliance_score,
        active_campaigns=active_campaigns,
        submissions_file=_resolve_path(
            str(campaigns_raw.get("submissions_file") or "temp/campaign_submissions.json"),
            base_dir,
        ),
    )

    healer_raw = data.get("healer") or {}
    if not isinstance(healer_raw, dict):
        healer_raw = {}
    raw_healer_mode = str(healer_raw.get("mode") or "hybrid").strip().lower()
    healer_mode = raw_healer_mode if raw_healer_mode in SUPPORTED_HEALER_MODES else "hybrid"
    healer = HealerConfig(
        enabled=bool(healer_raw.get("enabled", True)),
        mode=healer_mode,
        max_attempts_per_error=max(1, int(healer_raw.get("max_attempts_per_error", 2))),
        max_auto_push_files=max(1, int(healer_raw.get("max_auto_push_files", 3))),
        max_auto_push_changed_lines=max(
            1, int(healer_raw.get("max_auto_push_changed_lines", 120))
        ),
        rerun_failed_workflow=bool(healer_raw.get("rerun_failed_workflow", True)),
        notify_gmail_on_fix=bool(healer_raw.get("notify_gmail_on_fix", True)),
        notify_gmail_on_escalation=bool(healer_raw.get("notify_gmail_on_escalation", True)),
        state_file=_resolve_path(
            str(healer_raw.get("state_file") or "temp/healer_state.json"),
            base_dir,
        ),
    )

    du_raw = data.get("direct_upload") or {}
    if not isinstance(du_raw, dict):
        du_raw = {}
    raw_du_hashtags = du_raw.get("default_hashtags")
    if isinstance(raw_du_hashtags, (list, tuple)):
        du_hashtags = tuple(
            (f"#{str(t).strip().lstrip('#')}" if str(t).strip().lstrip("#") else "")
            for t in raw_du_hashtags
            if str(t).strip().lstrip("#")
        )
    elif isinstance(raw_du_hashtags, str):
        du_hashtags = tuple(
            f"#{tok.strip().lstrip('#')}"
            for tok in re.split(r"[\s,]+", raw_du_hashtags)
            if tok.strip().lstrip("#")
        )
    else:
        du_hashtags = ("#shorts", "#viral")

    raw_du_plats = du_raw.get("platforms")
    if isinstance(raw_du_plats, (list, tuple)):
        du_platforms = tuple(str(p).strip().lower() for p in raw_du_plats if str(p).strip())
    else:
        du_platforms = ()

    raw_du_max = du_raw.get("max_uploads_per_run", 1)
    direct_upload = DirectUploadConfig(
        enabled=bool(du_raw.get("enabled", False)),
        drive_folder=str(du_raw.get("drive_folder") or "CVideo").strip() or "CVideo",
        skip_clipping_pipeline=bool(du_raw.get("skip_clipping_pipeline", False)),
        delete_after_upload=bool(du_raw.get("delete_after_upload", False)),
        use_ai_metadata=bool(du_raw.get("use_ai_metadata", False)),
        default_hashtags=du_hashtags,
        title_template=(
            str(du_raw["title_template"])
            if du_raw.get("title_template") is not None
            else "{filename}"
        ),
        description_template=str(du_raw.get("description_template") or ""),
        platforms=du_platforms,
        max_uploads_per_run=max(1, int(1 if raw_du_max is None else raw_du_max)),
        history_filename=str(du_raw.get("history_filename") or "direct_upload_history.json").strip()
        or "direct_upload_history.json",
    )

    return AppConfig(
        brand_name=brand_name,
        channels=channels,
        scanner=scanner,
        download=download,
        moments=moments,
        freellm=freellm,
        ai=ai,
        drive=drive,
        storage=storage,
        editor=editor,
        schedule=schedule,
        uploader=uploader,
        gmail_alert=gmail_alert,
        custom_platforms=custom_platforms,
        campaigns=campaigns,
        healer=healer,
        direct_upload=direct_upload,
        raw=data,
    )
