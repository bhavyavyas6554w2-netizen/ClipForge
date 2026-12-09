"""Configuration loader for ClipForge (reads config.json and .env)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.json"


@dataclass(frozen=True)
class ChannelConfig:
    """Configuration for a single monitored YouTube channel."""

    name: str
    channel_id: str
    handle: str | None = None
    enabled: bool = True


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


@dataclass(frozen=True)
class DownloadConfig:
    """Configuration for video downloading and 1-hour chunking."""

    output_dir: Path
    chunks_dir: Path
    format_spec: str = DEFAULT_FORMAT_SPEC
    format_sort: tuple[str, ...] = ("lang", "vcodec:h264", "ext:mp4:m4a", "acodec:aac")
    js_runtimes: tuple[str, ...] = ("node",)
    merge_output_format: str = "mp4"
    cookies_file: Path | None = None
    chunk_duration_seconds: int = 3600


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
    whisper_language: str | None = None
    freellm_model: str = "gpt-4o-mini"
    freellm_timeout_seconds: int = 90
    reencode_clips: bool = True
    deduplicate_clips: bool = True
    dedup_overlap_ratio: float = 0.5
    clip_history_file: Path | None = None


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
    """Configuration for Google Drive stage folders and Top-K selection."""

    credentials_file: Path
    token_file: Path
    aclips_folder_id: str | None = None
    cclips_folder_id: str | None = None
    pclips_folder_id: str | None = None
    aclips_folder_name: str = "Aclips"
    cclips_folder_name: str = "Cclips"
    pclips_folder_name: str = "Pclips"
    top_k: int = 6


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


@dataclass(frozen=True)
class SubtitlesConfig:
    """Configuration for Phase 3 word-level subtitle generation and styling."""

    enabled: bool = True
    font: str = "Montserrat Captions"
    size: int = 54
    position: str = "bottom"
    weight: str = "bold"
    animation: str = "karaoke_color_fill"
    filter: str = "thick_outer_stroke"
    fonts_dir: Path = PROJECT_ROOT / "assets" / "fonts"
    max_words_per_line: int = 4
    primary_color: str = "#FFFFFF"
    highlight_color: str = "#FFE600"
    whisper_model: str = "base"


@dataclass(frozen=True)
class BrandingConfig:
    """Configuration for Phase 3 ClipForge branding and watermark."""

    enabled: bool = True
    brand_text: str = "ClipForge"
    watermark_position: str = "top_left"
    watermark_opacity: float = 0.78
    end_card_enabled: bool = True
    end_card_seconds: float = 1.6
    end_card_subtitle: str = "Subscribe & Follow"


@dataclass(frozen=True)
class EditorConfig:
    """Configuration for Phase 3 editing pipeline and Stage 2 output."""

    output_dir: Path
    target_width: int = 1080
    target_height: int = 1920
    fps: int = 30
    video_crf: int = 20
    video_preset: str = "fast"
    audio_bitrate: str = "192k"
    facecam: FacecamConfig = field(default_factory=FacecamConfig)
    subtitles: SubtitlesConfig = field(default_factory=SubtitlesConfig)
    branding: BrandingConfig = field(default_factory=BrandingConfig)


@dataclass(frozen=True)
class ScheduleConfig:
    """Configuration for Phase 4 daily edit/upload windows, cadence, and backlog alerts."""

    edit_start_time: str = "05:00"
    upload_start_time: str = "07:00"
    upload_interval_minutes: int = 10
    daily_upload_cap: int = 6
    backlog_alert_days: int = 7
    timezone: str = "UTC"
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
class AppConfig:
    """Top-level application configuration."""

    brand_name: str
    channels: list[ChannelConfig]
    scanner: ScannerConfig
    download: DownloadConfig
    moments: MomentsConfig | None = None
    freellm: FreeLLMConfig | None = None
    drive: DriveConfig | None = None
    editor: EditorConfig | None = None
    schedule: ScheduleConfig | None = None
    uploader: UploaderConfig | None = None
    gmail_alert: GmailAlertConfig | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def get_channel(self, identifier: str) -> ChannelConfig | None:
        """Find a channel by channel_id, handle, or case-insensitive name."""
        needle = identifier.strip().lower()
        for ch in self.channels:
            if ch.channel_id.lower() == needle:
                return ch
            if ch.name.lower() == needle:
                return ch
            if ch.handle and ch.handle.lower().lstrip("@") == needle.lstrip("@"):
                return ch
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
        data: dict[str, Any] = json.load(fh)

    channels = [
        ChannelConfig(
            name=ch["name"],
            channel_id=ch["channel_id"],
            handle=ch.get("handle"),
            enabled=bool(ch.get("enabled", True)),
        )
        for ch in data.get("channels", [])
    ]

    scanner_raw = data.get("scanner", {})
    scanner = ScannerConfig(
        lookback_hours=int(scanner_raw.get("lookback_hours", 24)),
        max_rss_entries=int(scanner_raw.get("max_rss_entries", 15)),
        request_timeout_seconds=int(scanner_raw.get("request_timeout_seconds", 15)),
        include_shorts=bool(scanner_raw.get("include_shorts", True)),
        english_only=bool(scanner_raw.get("english_only", True)),
        allow_unknown_language=bool(scanner_raw.get("allow_unknown_language", True)),
    )

    dl_raw = data.get("download", {})
    env_cookies = os.getenv("YT_COOKIES_FILE", "").strip()
    raw_cookies = env_cookies or str(dl_raw.get("cookies_file", "")).strip()
    cookies_path = _resolve_path(raw_cookies, base_dir) if raw_cookies else None

    download = DownloadConfig(
        output_dir=_resolve_path(dl_raw.get("output_dir", "temp/downloads"), base_dir),
        chunks_dir=_resolve_path(dl_raw.get("chunks_dir", "temp/chunks"), base_dir),
        format_spec=str(dl_raw.get("format_spec", DEFAULT_FORMAT_SPEC)),
        format_sort=tuple(
            dl_raw.get("format_sort", ["lang", "vcodec:h264", "ext:mp4:m4a", "acodec:aac"])
        ),
        js_runtimes=tuple(dl_raw.get("js_runtimes", ["node"])),
        merge_output_format=str(dl_raw.get("merge_output_format", "mp4")),
        cookies_file=cookies_path,
        chunk_duration_seconds=int(dl_raw.get("chunk_duration_seconds", 3600)),
    )

    moments_raw = data.get("moments", {})
    raw_lang = moments_raw.get("whisper_language")
    raw_overlap = float(moments_raw.get("dedup_overlap_ratio", 0.5))
    moments = MomentsConfig(
        clips_dir=_resolve_path(moments_raw.get("clips_dir", "temp/aclips"), base_dir),
        min_clip_seconds=float(moments_raw.get("min_clip_seconds", 20.0)),
        max_clip_seconds=float(moments_raw.get("max_clip_seconds", 60.0)),
        target_clip_seconds=float(moments_raw.get("target_clip_seconds", 45.0)),
        min_gap_seconds=float(moments_raw.get("min_gap_seconds", 15.0)),
        energy_threshold_z=float(moments_raw.get("energy_threshold_z", 1.0)),
        min_score_threshold=float(moments_raw.get("min_score_threshold", 0.5)),
        whisper_model=str(moments_raw.get("whisper_model", "base")),
        whisper_device=str(moments_raw.get("whisper_device", "cpu")),
        whisper_compute_type=str(moments_raw.get("whisper_compute_type", "int8")),
        whisper_cpu_threads=int(moments_raw.get("whisper_cpu_threads", 2)),
        whisper_language=str(raw_lang).strip() if raw_lang else None,
        freellm_model=str(moments_raw.get("freellm_model", "gpt-4o-mini")),
        freellm_timeout_seconds=int(moments_raw.get("freellm_timeout_seconds", 90)),
        reencode_clips=bool(moments_raw.get("reencode_clips", True)),
        deduplicate_clips=bool(moments_raw.get("deduplicate_clips", True)),
        dedup_overlap_ratio=max(0.1, min(1.0, raw_overlap)),
        clip_history_file=_resolve_path(
            str(moments_raw.get("clip_history_file", "temp/clip_history.json")), base_dir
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

    drive_raw = data.get("drive", {})
    creds_env = os.getenv("GOOGLE_DRIVE_CREDENTIALS_FILE", "").strip() or "credentials.json"
    token_env = os.getenv("GOOGLE_TOKEN_FILE", "").strip() or "token.json"
    drive = DriveConfig(
        credentials_file=_resolve_path(creds_env, base_dir),
        token_file=_resolve_path(token_env, base_dir),
        aclips_folder_id=os.getenv("DRIVE_ACLIPS_FOLDER_ID", "").strip() or None,
        cclips_folder_id=os.getenv("DRIVE_CCLIPS_FOLDER_ID", "").strip() or None,
        pclips_folder_id=os.getenv("DRIVE_PCLIPS_FOLDER_ID", "").strip() or None,
        aclips_folder_name=str(drive_raw.get("aclips_folder_name", "Aclips")),
        cclips_folder_name=str(drive_raw.get("cclips_folder_name", "Cclips")),
        pclips_folder_name=str(drive_raw.get("pclips_folder_name", "Pclips")),
        top_k=int(drive_raw.get("top_k", 6)),
    )

    editor_raw = data.get("editor", {})
    facecam_raw = editor_raw.get("facecam", {})
    subtitles_raw = editor_raw.get("subtitles", {})
    branding_raw = editor_raw.get("branding", {})

    raw_model_path = str(facecam_raw.get("model_path", "")).strip()
    facecam = FacecamConfig(
        enabled=bool(facecam_raw.get("enabled", True)),
        layout=str(facecam_raw.get("layout", "round")),
        radius=int(facecam_raw.get("radius", 24)),
        size_ratio=float(facecam_raw.get("size_ratio", 0.28)),
        split_ratio=float(facecam_raw.get("split_ratio", 0.5)),
        position=str(facecam_raw.get("position", "top_right")),
        margin_x=int(facecam_raw.get("margin_x", 36)),
        margin_y=int(facecam_raw.get("margin_y", 72)),
        x_offset=int(facecam_raw["x_offset"]) if facecam_raw.get("x_offset") is not None else None,
        y_offset=int(facecam_raw["y_offset"]) if facecam_raw.get("y_offset") is not None else None,
        sample_frames=int(facecam_raw.get("sample_frames", 12)),
        min_detection_confidence=float(facecam_raw.get("min_detection_confidence", 0.5)),
        model_path=_resolve_path(raw_model_path, base_dir)
        if raw_model_path
        else _resolve_path("assets/models/blaze_face_short_range.tflite", base_dir),
    )

    subtitles = SubtitlesConfig(
        enabled=bool(subtitles_raw.get("enabled", True)),
        font=str(subtitles_raw.get("font", "Montserrat Captions")),
        size=int(subtitles_raw.get("size", 54)),
        position=str(subtitles_raw.get("position", "bottom")),
        weight=str(subtitles_raw.get("weight", "bold")),
        animation=str(subtitles_raw.get("animation", "karaoke_color_fill")),
        filter=str(subtitles_raw.get("filter", "thick_outer_stroke")),
        fonts_dir=_resolve_path(str(subtitles_raw.get("fonts_dir", "assets/fonts")), base_dir),
        max_words_per_line=int(subtitles_raw.get("max_words_per_line", 4)),
        primary_color=str(subtitles_raw.get("primary_color", "#FFFFFF")),
        highlight_color=str(subtitles_raw.get("highlight_color", "#FFE600")),
        whisper_model=str(subtitles_raw.get("whisper_model", moments.whisper_model)),
    )

    brand_name = str(data.get("brand_name", "ClipForge"))
    branding = BrandingConfig(
        enabled=bool(branding_raw.get("enabled", True)),
        brand_text=str(branding_raw.get("brand_text", brand_name)),
        watermark_position=str(branding_raw.get("watermark_position", "top_left")),
        watermark_opacity=float(branding_raw.get("watermark_opacity", 0.78)),
        end_card_enabled=bool(branding_raw.get("end_card_enabled", True)),
        end_card_seconds=float(branding_raw.get("end_card_seconds", 1.6)),
        end_card_subtitle=str(branding_raw.get("end_card_subtitle", "Subscribe & Follow")),
    )

    editor = EditorConfig(
        output_dir=_resolve_path(str(editor_raw.get("output_dir", "temp/cclips")), base_dir),
        target_width=int(editor_raw.get("target_width", 1080)),
        target_height=int(editor_raw.get("target_height", 1920)),
        fps=int(editor_raw.get("fps", 30)),
        video_crf=int(editor_raw.get("video_crf", 20)),
        video_preset=str(editor_raw.get("video_preset", "fast")),
        audio_bitrate=str(editor_raw.get("audio_bitrate", "192k")),
        facecam=facecam,
        subtitles=subtitles,
        branding=branding,
    )

    schedule_raw = data.get("schedule", {})
    raw_platforms = schedule_raw.get("platforms", ["youtube", "instagram", "facebook"])
    schedule = ScheduleConfig(
        edit_start_time=str(schedule_raw.get("edit_start_time", "05:00")),
        upload_start_time=str(schedule_raw.get("upload_start_time", "07:00")),
        upload_interval_minutes=int(schedule_raw.get("upload_interval_minutes", 10)),
        daily_upload_cap=int(schedule_raw.get("daily_upload_cap", 6)),
        backlog_alert_days=int(schedule_raw.get("backlog_alert_days", 7)),
        timezone=os.getenv("CLIPFORGE_TIMEZONE", "").strip()
        or str(schedule_raw.get("timezone", "UTC")),
        state_file=_resolve_path(
            str(schedule_raw.get("state_file", "temp/scheduler_state.json")), base_dir
        ),
        platforms=tuple(str(p).strip().lower() for p in raw_platforms if str(p).strip()),
    )

    uploader_raw = data.get("uploader", {})
    yt_secrets_env = os.getenv("YOUTUBE_CLIENT_SECRETS_FILE", "").strip() or creds_env
    yt_token_env = os.getenv("YOUTUBE_TOKEN_FILE", "").strip() or token_env
    graph_ver = str(uploader_raw.get("graph_api_version", "v21.0"))
    uploader = UploaderConfig(
        youtube_client_secrets_file=_resolve_path(yt_secrets_env, base_dir),
        youtube_token_file=_resolve_path(yt_token_env, base_dir),
        youtube_privacy_status=str(uploader_raw.get("youtube_privacy_status", "public")),
        youtube_category_id=str(uploader_raw.get("youtube_category_id", "20")),
        instagram_access_token=os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip() or None,
        instagram_ig_user_id=os.getenv("INSTAGRAM_IG_USER_ID", "").strip() or None,
        instagram_graph_api_version=str(uploader_raw.get("instagram_graph_api_version", graph_ver)),
        facebook_access_token=os.getenv("FACEBOOK_ACCESS_TOKEN", "").strip() or None,
        facebook_page_id=os.getenv("FACEBOOK_PAGE_ID", "").strip() or None,
        facebook_graph_api_version=str(uploader_raw.get("facebook_graph_api_version", graph_ver)),
        public_video_base_url=os.getenv("PUBLIC_VIDEO_BASE_URL", "").strip() or None,
        request_timeout_seconds=int(uploader_raw.get("request_timeout_seconds", 120)),
    )

    gmail_alert = GmailAlertConfig(
        email=os.getenv("GMAIL_ALERT_EMAIL", "").strip() or None,
        app_password=os.getenv("GMAIL_APP_PASSWORD", "").strip() or None,
        to_email=os.getenv("GMAIL_ALERT_TO", "").strip() or None,
        smtp_host=os.getenv("GMAIL_SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com",
        smtp_port=int(os.getenv("GMAIL_SMTP_PORT", "465").strip() or "465"),
    )

    return AppConfig(
        brand_name=brand_name,
        channels=channels,
        scanner=scanner,
        download=download,
        moments=moments,
        freellm=freellm,
        drive=drive,
        editor=editor,
        schedule=schedule,
        uploader=uploader,
        gmail_alert=gmail_alert,
        raw=data,
    )
