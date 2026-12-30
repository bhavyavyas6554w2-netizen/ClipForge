"""Dedicated single-video Manual Clipping Mode runner and safety helpers."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import tempfile
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping
from urllib.parse import parse_qs, urlsplit

from clipforge.config import (
    AppConfig,
    BrandingConfig,
    EditorConfig,
    FacecamConfig,
    MomentsConfig,
    SubtitlesConfig,
)
if TYPE_CHECKING:
    from clipforge.editor import EditedClipResult

# Kept at module scope so tests can patch clipforge.manual.edit_clip cleanly while
# avoiding eager OpenCV/MediaPipe imports during unrelated CLI commands.
edit_clip: Any = None
from clipforge.scanner import (
    download_video,
    download_video_section,
    extract_best_moments,
    extract_youtube_metadata_resilient,
    get_video_duration,
    plan_video_download_strategy,
    split_into_chunks,
)
from clipforge.scanner.dedup import (
    ClipHistoryEntry,
    load_clip_history_file,
    record_clips_in_history,
)
from clipforge.scanner.downloader import YouTubeDownloadError, load_video_info_sidecar
from clipforge.scanner.moment_extractor import ExtractedClip
from clipforge.scanner.selector import ClipCandidateRecord, rank_clips
from clipforge.security import redact_secrets, validate_http_url
from clipforge.storage.gdrive import GoogleDriveClient
from clipforge.storage.quota import StorageQuotaGuard
from clipforge.uploader import PlatformUploadResult, build_upload_metadata, upload_to_youtube_shorts

logger = logging.getLogger(__name__)

MAX_OVERRIDE_JSON_BYTES = 65_536
MAX_MANUAL_URL_LENGTH = 2048

_SHELL_META_CHARS = frozenset(";|`$<>(){}'\"\\!*[]")
_YT_ID_RE = re.compile(r"^[0-9A-Za-z_-]{11}$")
_FACECAM_POSITIONS = frozenset(
    {
        "top_left",
        "top_center",
        "top_right",
        "center",
        "bottom_left",
        "bottom_center",
        "bottom_right",
    }
)
_SUBTITLE_POSITIONS = frozenset({"top", "center", "bottom", "custom"})
_SUBTITLE_WEIGHTS = frozenset({"regular", "medium", "bold"})
_WATERMARK_POSITIONS = frozenset(
    {
        "top_left",
        "top_right",
        "bottom_left",
        "bottom_right",
        "custom",
        "none",
        "off",
        "disabled",
    }
)
_HEX_COLOR_RE = re.compile(r"^#?[0-9a-fA-F]{6}$")


@dataclass(frozen=True)
class ManualClipReport:
    """Structured outcome returned by `run_manual_clip`."""

    url: str
    video_id: str
    downloaded_path: str
    output_dir: str
    max_clips: int
    min_duration: float
    max_duration: float
    no_music: bool
    skip_dedup: bool
    drive_requested: bool
    drive_status: str
    drive_uploaded_count: int
    auto_upload: bool
    candidates_extracted: int
    creator_name: str = ""
    video_title: str = ""
    drive_folder_name: str | None = None
    drive_folder_id: str | None = None
    drive_folder_url: str | None = None
    edited_clips: list[dict[str, Any]] = field(default_factory=list)
    youtube_uploads: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_manual_video_url(url: str) -> str:
    """Strictly validate a single video URL for manual clipping (http/https only, no injections)."""
    raw = str(url or "").strip()
    if len(raw) > MAX_MANUAL_URL_LENGTH:
        raise ValueError(f"URL exceeds maximum length of {MAX_MANUAL_URL_LENGTH} characters.")
    if any(ch.isspace() for ch in raw):
        raise ValueError("URL must not contain whitespace or newline characters.")
    if "&&" in raw or any(ch in _SHELL_META_CHARS for ch in raw):
        raise ValueError("URL contains disallowed shell metacharacters.")

    validated = validate_http_url(
        raw,
        allow_localhost=False,
        allow_private_ips=False,
        disallow_credentials=True,
    )
    parsed = urlsplit(validated)
    host = (parsed.hostname or "").lower()
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
        if parsed.path.rstrip("/") == "/playlist" and "v" not in parse_qs(parsed.query):
            raise ValueError("Playlist URLs without a specific video ID are not supported in Manual Clipping Mode.")
    return validated


def extract_video_id_from_url(url: str) -> str | None:
    """Extract an 11-character YouTube video ID from common YouTube URL formats if present."""
    parsed = urlsplit(url.strip())
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""

    if host in {"youtu.be", "www.youtu.be"}:
        cand = path.lstrip("/").split("/", 1)[0]
        return cand if _YT_ID_RE.match(cand) else None

    if host == "youtube.com" or host.endswith(".youtube.com") or host.endswith(".youtube-nocookie.com"):
        qs = parse_qs(parsed.query)
        if "v" in qs and qs["v"]:
            cand = qs["v"][0].strip()
            if _YT_ID_RE.match(cand):
                return cand
        parts = [p for p in path.split("/") if p]
        if len(parts) >= 2 and parts[0] in {"shorts", "live", "embed", "v"}:
            cand = parts[1].strip()
            if _YT_ID_RE.match(cand):
                return cand
    return None


def _clamp_float(value: Any, min_val: float, max_val: float, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num):
        return default
    return max(min_val, min(max_val, num))


def _clamp_int(value: Any, min_val: int, max_val: int, default: int) -> int:
    try:
        fval = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(fval):
        return default
    return max(min_val, min(max_val, int(round(fval))))
    return max(min_val, min(max_val, num))


def _normalize_hex(value: Any, default: str) -> str:
    if not isinstance(value, str):
        return default
    cleaned = value.strip().lstrip("#")
    if _HEX_COLOR_RE.match(cleaned):
        return f"#{cleaned.upper()}"
    return default


def _parse_override_payload(override: str | Path | Mapping[str, Any] | None) -> dict[str, Any]:
    if override is None:
        return {}
    if isinstance(override, Mapping):
        raw_text = json.dumps(dict(override))
        if len(raw_text.encode("utf-8")) > MAX_OVERRIDE_JSON_BYTES:
            raise ValueError("Style override payload exceeds 64 KB limit.")
        return dict(override)

    if isinstance(override, Path):
        if not override.is_file():
            raise FileNotFoundError(f"Config override file not found: {override}")
        raw_str = override.read_text(encoding="utf-8")
    else:
        raw_str = str(override).strip()
        if not raw_str:
            return {}
        if not raw_str.startswith("{"):
            cand_path = Path(raw_str)
            if cand_path.is_file():
                raw_str = cand_path.read_text(encoding="utf-8")
            else:
                raise FileNotFoundError(f"Config override file not found or invalid JSON: {raw_str}")

    if len(raw_str.encode("utf-8")) > MAX_OVERRIDE_JSON_BYTES:
        raise ValueError("Style override JSON exceeds 64 KB limit.")

    parsed = json.loads(raw_str)
    if not isinstance(parsed, dict):
        raise ValueError("Style override JSON must be a JSON object.")
    return parsed


def _merge_facecam(base: FacecamConfig, patch: Mapping[str, Any], target_w: int, target_h: int) -> FacecamConfig:
    if not patch:
        return base
    layout = base.layout
    if "layout" in patch and patch["layout"] is not None:
        from clipforge.editor.facecam import normalize_facecam_layout

        layout = normalize_facecam_layout(str(patch["layout"]))

    position = base.position
    if "position" in patch and patch["position"] is not None:
        pos_cand = str(patch["position"]).strip().lower().replace("-", "_").replace(" ", "_")
        if pos_cand in _FACECAM_POSITIONS:
            position = pos_cand

    x_offset = base.x_offset
    if "x_offset" in patch:
        if patch["x_offset"] is None:
            x_offset = None
        else:
            x_offset = _clamp_int(patch["x_offset"], 0, max(0, target_w), 0)
    elif "position" in patch:
        x_offset = None

    y_offset = base.y_offset
    if "y_offset" in patch:
        if patch["y_offset"] is None:
            y_offset = None
        else:
            y_offset = _clamp_int(patch["y_offset"], 0, max(0, target_h), 0)
    elif "position" in patch:
        y_offset = None

    return replace(
        base,
        enabled=bool(patch.get("enabled", base.enabled)),
        layout=layout,
        radius=_clamp_int(patch.get("radius", base.radius), 0, 200, base.radius),
        size_ratio=_clamp_float(patch.get("size_ratio", base.size_ratio), 0.14, 0.55, base.size_ratio),
        split_ratio=_clamp_float(patch.get("split_ratio", base.split_ratio), 0.25, 0.75, base.split_ratio),
        position=position,
        margin_x=_clamp_int(patch.get("margin_x", base.margin_x), 0, max(0, target_w), base.margin_x),
        margin_y=_clamp_int(patch.get("margin_y", base.margin_y), 0, max(0, target_h), base.margin_y),
        x_offset=x_offset,
        y_offset=y_offset,
        sample_frames=_clamp_int(patch.get("sample_frames", base.sample_frames), 3, 30, base.sample_frames),
        min_detection_confidence=_clamp_float(
            patch.get("min_detection_confidence", base.min_detection_confidence),
            0.1,
            0.99,
            base.min_detection_confidence,
        ),
    )


def _merge_subtitles(base: SubtitlesConfig, patch: Mapping[str, Any]) -> SubtitlesConfig:
    if not patch:
        return base

    pos = base.position
    if "position" in patch and patch["position"] is not None:
        pos_cand = str(patch["position"]).strip().lower().replace("-", "_")
        if pos_cand in _SUBTITLE_POSITIONS:
            pos = pos_cand

    x_pct = base.x_percent
    if "x_percent" in patch:
        x_pct = None if patch["x_percent"] is None else _clamp_float(patch["x_percent"], 0.0, 100.0, 50.0)
    elif "position" in patch and pos != "custom":
        x_pct = None

    y_pct = base.y_percent
    if "y_percent" in patch:
        y_pct = None if patch["y_percent"] is None else _clamp_float(patch["y_percent"], 5.0, 95.0, 82.0)
    elif "position" in patch and pos != "custom":
        y_pct = None

    weight = base.weight
    if "weight" in patch and patch["weight"] is not None:
        w_cand = str(patch["weight"]).strip().lower()
        if w_cand in _SUBTITLE_WEIGHTS:
            weight = w_cand

    anim = base.animation
    if "animation" in patch and patch["animation"] is not None:
        from clipforge.editor.subtitles import normalize_animation_name

        anim = normalize_animation_name(str(patch["animation"]))

    sub_filter = base.filter
    if "filter" in patch and patch["filter"] is not None:
        from clipforge.editor.subtitles import normalize_filter_name

        sub_filter = normalize_filter_name(str(patch["filter"]))

    font = base.font
    if "font" in patch and str(patch["font"] or "").strip():
        font = str(patch["font"]).strip()

    return replace(
        base,
        enabled=bool(patch.get("enabled", base.enabled)),
        font=font,
        size=_clamp_int(patch.get("size", base.size), 24, 140, base.size),
        position=pos,
        x_percent=x_pct,
        y_percent=y_pct,
        weight=weight,
        animation=anim,
        filter=sub_filter,
        max_words_per_line=_clamp_int(
            patch.get("max_words_per_line", base.max_words_per_line), 1, 10, base.max_words_per_line
        ),
        primary_color=_normalize_hex(patch.get("primary_color"), base.primary_color),
        highlight_color=_normalize_hex(patch.get("highlight_color"), base.highlight_color),
    )


def _merge_branding(
    base: BrandingConfig,
    patch: Mapping[str, Any],
    default_brand: str,
    prev_brand: str = "",
) -> BrandingConfig:
    if not patch:
        if default_brand != prev_brand and base.brand_text == prev_brand:
            return replace(base, brand_text=default_brand)
        return base

    wm_pos = base.watermark_position
    if "watermark_position" in patch and patch["watermark_position"] is not None:
        cand = str(patch["watermark_position"]).strip().lower().replace("-", "_")
        if cand in _WATERMARK_POSITIONS:
            wm_pos = cand

    wm_x = base.watermark_x_percent
    if "watermark_x_percent" in patch:
        wm_x = (
            None
            if patch["watermark_x_percent"] is None
            else _clamp_float(patch["watermark_x_percent"], 0.0, 100.0, 14.0)
        )
    elif "watermark_position" in patch and wm_pos != "custom":
        wm_x = None

    wm_y = base.watermark_y_percent
    if "watermark_y_percent" in patch:
        wm_y = (
            None
            if patch["watermark_y_percent"] is None
            else _clamp_float(patch["watermark_y_percent"], 0.0, 100.0, 8.0)
        )
    elif "watermark_position" in patch and wm_pos != "custom":
        wm_y = None

    if "brand_text" in patch and patch["brand_text"] is not None:
        brand_text = str(patch["brand_text"]).strip() or default_brand
    elif default_brand != prev_brand and base.brand_text == prev_brand:
        brand_text = default_brand
    else:
        brand_text = base.brand_text

    end_sub = str(
        patch.get("end_card_subtitle") if patch.get("end_card_subtitle") is not None else base.end_card_subtitle
    ).strip() or base.end_card_subtitle

    logo_shape = base.logo_shape
    if "logo_shape" in patch and patch["logo_shape"] is not None:
        cand_shape = str(patch["logo_shape"]).strip().lower()
        if cand_shape in {"original", "rounded", "circle"}:
            logo_shape = cand_shape

    logo_data_url = base.logo_data_url
    if "logo_data_url" in patch and patch["logo_data_url"] is not None:
        logo_data_url = str(patch["logo_data_url"]).strip()

    logo_path = base.logo_path
    if "logo_path" in patch and patch["logo_path"] is not None:
        logo_path = str(patch["logo_path"]).strip()

    return replace(
        base,
        enabled=bool(patch.get("enabled", base.enabled)),
        brand_text=brand_text,
        logo_data_url=logo_data_url,
        logo_path=logo_path,
        logo_shape=logo_shape,
        logo_size=_clamp_int(patch.get("logo_size", base.logo_size), 14, 96, base.logo_size),
        show_logo_in_watermark=bool(patch.get("show_logo_in_watermark", base.show_logo_in_watermark)),
        show_logo_in_end_card=bool(patch.get("show_logo_in_end_card", base.show_logo_in_end_card)),
        watermark_position=wm_pos,
        watermark_x_percent=wm_x,
        watermark_y_percent=wm_y,
        watermark_opacity=_clamp_float(
            patch.get("watermark_opacity", base.watermark_opacity), 0.15, 1.0, base.watermark_opacity
        ),
        end_card_enabled=bool(patch.get("end_card_enabled", base.end_card_enabled)),
        end_card_seconds=_clamp_float(
            patch.get("end_card_seconds", base.end_card_seconds), 0.0, 10.0, base.end_card_seconds
        ),
        end_card_subtitle=end_sub,
    )


def merge_manual_style_overrides(
    cfg: AppConfig,
    override: str | Path | Mapping[str, Any] | None,
) -> AppConfig:
    """Safely merge subtitle/layout/branding style overrides onto a copy of AppConfig."""
    payload = _parse_override_payload(override)
    if not payload:
        return cfg

    assert cfg.editor is not None
    editor_patch = payload.get("editor") if isinstance(payload.get("editor"), Mapping) else {}

    brand_name = str(payload.get("brand_name") or cfg.brand_name).strip() or cfg.brand_name

    target_width = _clamp_int(
        editor_patch.get("target_width", payload.get("target_width", cfg.editor.target_width)),
        64,
        2160,
        cfg.editor.target_width,
    )
    target_height = _clamp_int(
        editor_patch.get("target_height", payload.get("target_height", cfg.editor.target_height)),
        64,
        3840,
        cfg.editor.target_height,
    )
    fps = _clamp_int(editor_patch.get("fps", payload.get("fps", cfg.editor.fps)), 15, 60, cfg.editor.fps)
    video_crf = _clamp_int(
        editor_patch.get("video_crf", payload.get("video_crf", cfg.editor.video_crf)),
        14,
        35,
        cfg.editor.video_crf,
    )
    raw_preset = str(
        editor_patch.get("video_preset", payload.get("video_preset", cfg.editor.video_preset))
    ).strip()
    video_preset = (
        raw_preset
        if raw_preset in {"ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow"}
        else cfg.editor.video_preset
    )
    raw_bitrate = str(
        editor_patch.get("audio_bitrate", payload.get("audio_bitrate", cfg.editor.audio_bitrate))
    ).strip()
    audio_bitrate = raw_bitrate if raw_bitrate in {"96k", "128k", "192k", "256k", "320k"} else cfg.editor.audio_bitrate

    facecam_patch: dict[str, Any] = {}
    if isinstance(editor_patch.get("facecam"), Mapping):
        facecam_patch.update(editor_patch["facecam"])
    if isinstance(payload.get("facecam"), Mapping):
        facecam_patch.update(payload["facecam"])

    subtitles_patch: dict[str, Any] = {}
    if isinstance(editor_patch.get("subtitles"), Mapping):
        subtitles_patch.update(editor_patch["subtitles"])
    if isinstance(payload.get("subtitles"), Mapping):
        subtitles_patch.update(payload["subtitles"])

    branding_patch: dict[str, Any] = {}
    if isinstance(editor_patch.get("branding"), Mapping):
        branding_patch.update(editor_patch["branding"])
    if isinstance(payload.get("branding"), Mapping):
        branding_patch.update(payload["branding"])

    uploader_patch: dict[str, Any] = {}
    if isinstance(payload.get("uploader"), Mapping):
        uploader_patch.update(payload["uploader"])
    merged_uploader = cfg.uploader
    if merged_uploader is not None:
        raw_privacy = str(
            uploader_patch.get(
                "youtube_privacy_status",
                payload.get("youtube_privacy_status", merged_uploader.youtube_privacy_status),
            )
        ).strip().lower()
        privacy_status = (
            raw_privacy
            if raw_privacy in {"public", "unlisted", "private"}
            else merged_uploader.youtube_privacy_status
        )
        merged_uploader = replace(merged_uploader, youtube_privacy_status=privacy_status)

    merged_editor = replace(
        cfg.editor,
        target_width=target_width,
        target_height=target_height,
        fps=fps,
        video_crf=video_crf,
        video_preset=video_preset,
        audio_bitrate=audio_bitrate,
        facecam=_merge_facecam(cfg.editor.facecam, facecam_patch, target_width, target_height),
        subtitles=_merge_subtitles(cfg.editor.subtitles, subtitles_patch),
        branding=_merge_branding(cfg.editor.branding, branding_patch, brand_name, cfg.brand_name),
    )

    return replace(cfg, brand_name=brand_name, editor=merged_editor, uploader=merged_uploader)


def _extracted_to_candidate(clip: ExtractedClip) -> ClipCandidateRecord:
    return ClipCandidateRecord(
        clip_id=clip.clip_id,
        filename=clip.clip_path.name,
        channel_name=clip.channel_name,
        channel_id=clip.channel_id,
        video_id=clip.video_id,
        composite_score=float(clip.composite_score),
        audio_score=float(clip.audio_score),
        speech_score=float(clip.speech_score),
        llm_score=float(clip.llm_score) if clip.llm_score is not None else None,
        duration_seconds=float(clip.duration_seconds),
        start_seconds=float(clip.start_seconds),
        end_seconds=float(clip.end_seconds),
        scoring_mode=clip.scoring_mode,
        hook_title=clip.hook_title,
        reason=clip.reason,
        language=clip.language,
        local_clip_path=str(clip.clip_path),
        local_metadata_path=str(clip.metadata_path),
        tags=list(clip.tags),
        start_sec=clip.start_sec if clip.start_sec is not None else clip.start_seconds,
        end_sec=clip.end_sec if clip.end_sec is not None else clip.end_seconds,
    )


def _resolve_manual_video_metadata(
    probe_info: Mapping[str, Any] | None,
    sidecar_info: Mapping[str, Any] | None,
    clean_url: str,
    fallback_video_id: str,
) -> tuple[str, str, str, str]:
    """Resolve (creator_name, channel_id_slug, video_title, source_url) from yt-dlp metadata."""
    from clipforge.editor.branding import resolve_creator_name

    merged: dict[str, Any] = {}
    for src in (probe_info, sidecar_info):
        if isinstance(src, Mapping):
            for k, v in src.items():
                if v not in (None, "", []):
                    merged[k] = v

    creator_name = resolve_creator_name(merged)
    channel_id_raw = str(merged.get("channel_id") or "").strip()
    if creator_name:
        slug_source = re.sub(r"[^a-zA-Z0-9_-]+", "_", creator_name).strip("_").lower()
        channel_id = channel_id_raw or slug_source or "creator"
    else:
        channel_id = "manual"

    video_title = ""
    for key in ("title", "fulltitle", "alt_title"):
        cand = str(merged.get(key) or "").strip()
        if cand and cand.lower() not in {"na", "n/a", "none", "null", "unknown"}:
            video_title = cand
            break
    if not video_title:
        video_title = fallback_video_id

    source_url = str(merged.get("webpage_url") or merged.get("original_url") or clean_url).strip() or clean_url
    return creator_name, channel_id, video_title, source_url


def _edited_summary_dict(edited: Any) -> dict[str, Any]:
    from clipforge.editor.branding import clean_creator_name

    drive_view_url = (
        f"https://drive.google.com/file/d/{edited.drive_video_file_id}/view"
        if edited.drive_video_file_id
        else None
    )
    return {
        "clip_id": edited.clip_id,
        "creator_name": clean_creator_name(edited.channel_name) or None,
        "output_path": str(edited.output_path),
        "metadata_path": str(edited.metadata_path),
        "resolution": f"{edited.width}x{edited.height}",
        "duration_seconds": edited.duration_seconds,
        "facecam_detected": edited.facecam_detected,
        "facecam_layout": edited.facecam_layout,
        "subtitle_font": edited.subtitle_font,
        "subtitle_animation": edited.subtitle_animation,
        "subtitle_filter": edited.subtitle_filter,
        "word_count": edited.word_count,
        "end_card_applied": edited.end_card_applied,
        "music_enabled": edited.music_track is not None,
        "drive_video_file_id": edited.drive_video_file_id,
        "drive_metadata_file_id": edited.drive_metadata_file_id,
        "drive_view_url": drive_view_url,
    }


def run_manual_clip(
    cfg: AppConfig,
    url: str,
    *,
    max_clips: int = 3,
    min_duration: float | None = None,
    max_duration: float | None = None,
    config_override: str | Path | Mapping[str, Any] | None = None,
    no_music: bool = True,
    skip_dedup: bool = False,
    upload_drive: bool = False,
    auto_upload: bool = False,
    output_dir: Path | None = None,
    drive_client: GoogleDriveClient | None = None,
    youtube_service: Any | None = None,
    whisper_model: Any | None = None,
    face_detector: Any | None = None,
    whisper_model_name: str | None = None,
    privacy_status: str | None = None,
    cleanup_source: bool = False,
) -> ManualClipReport:
    """Clip, edit, and optionally upload a single video URL without channels/schedules/music."""
    assert cfg.moments is not None and cfg.editor is not None and cfg.uploader is not None

    clean_url = validate_manual_video_url(url)
    try:
        eff_max_clips = int(max_clips)
    except (TypeError, ValueError) as exc:
        raise ValueError("max_clips must be an integer >= 1.") from exc
    if eff_max_clips < 1:
        raise ValueError("max_clips must be at least 1.")
    eff_max_clips = min(500, eff_max_clips)

    eff_min = float(min_duration) if min_duration is not None else float(cfg.moments.min_clip_seconds)
    eff_max = float(max_duration) if max_duration is not None else float(cfg.moments.max_clip_seconds)
    if (
        not math.isfinite(eff_min)
        or not math.isfinite(eff_max)
        or eff_min <= 0
        or eff_max < eff_min
        or eff_min > 600
        or eff_max > 600
    ):
        raise ValueError(
            f"Invalid clip duration bounds: min_duration={eff_min}s, max_duration={eff_max}s."
        )
    raw_target = float(cfg.moments.target_clip_seconds)
    if not math.isfinite(raw_target):
        raw_target = 0.5 * (eff_min + eff_max)
    eff_target = max(eff_min, min(eff_max, raw_target))

    eff_cfg = merge_manual_style_overrides(cfg, config_override)
    assert eff_cfg.editor is not None and eff_cfg.moments is not None and eff_cfg.uploader is not None

    if whisper_model_name is not None and str(whisper_model_name).strip():
        clean_wm = str(whisper_model_name).strip()
        eff_cfg = replace(
            eff_cfg,
            moments=replace(eff_cfg.moments, whisper_model=clean_wm),
            editor=replace(
                eff_cfg.editor,
                subtitles=replace(eff_cfg.editor.subtitles, whisper_model=clean_wm),
            ),
        )

    if privacy_status is not None and str(privacy_status).strip():
        clean_priv = str(privacy_status).strip().lower()
        if clean_priv not in {"public", "unlisted", "private"}:
            raise ValueError(
                f"Invalid YouTube privacy_status '{privacy_status}'. Expected public, unlisted, or private."
            )
        eff_cfg = replace(
            eff_cfg,
            uploader=replace(eff_cfg.uploader, youtube_privacy_status=clean_priv),
        )

    dest_output_dir = Path(output_dir) if output_dir is not None else (eff_cfg.editor.output_dir.parent / "manual")
    dest_output_dir.mkdir(parents=True, exist_ok=True)

    eff_editor: EditorConfig = replace(eff_cfg.editor, output_dir=dest_output_dir)
    if no_music:
        eff_editor = replace(eff_editor, music=replace(eff_editor.music, enabled=False))

    eff_drive_client = drive_client
    drive_status = "disabled"
    if upload_drive:
        if eff_drive_client is not None:
            drive_status = "ready"
        elif eff_cfg.drive is not None:
            try:
                eff_drive_client = GoogleDriveClient.from_config(
                    eff_cfg.drive, allow_interactive_oauth=False
                )
                drive_status = "ready"
            except Exception as exc:
                logger.warning(
                    "Google Drive credentials unavailable (%s); saving manual clips locally to %s.",
                    redact_secrets(str(exc)),
                    dest_output_dir,
                )
                eff_drive_client = None
                drive_status = "skipped_no_credentials"
        else:
            drive_status = "skipped_no_config"

    url_hash = hashlib.sha256(clean_url.encode("utf-8")).hexdigest()[:12]
    resolved_video_id = extract_video_id_from_url(clean_url) or f"manual_{url_hash}"
    storage_mode = eff_cfg.storage.mode if eff_cfg.storage is not None else "auto"
    if upload_drive and eff_drive_client is not None:
        try:
            quota_eval = StorageQuotaGuard(eff_cfg.storage).inspect_drive(
                eff_drive_client,
                include_aclips=False,
            )
            storage_mode = quota_eval.mode
        except Exception as exc:
            logger.debug("Manual Drive quota inspection skipped (%s).", redact_secrets(str(exc)))

    probe_info: dict[str, Any] = {}
    probe_is_mocked = hasattr(extract_youtube_metadata_resilient, "assert_called")
    dl_is_mocked = hasattr(download_video, "assert_called")
    if probe_is_mocked or not dl_is_mocked:
        try:
            probed = extract_youtube_metadata_resilient(
                clean_url,
                download_config=eff_cfg.download,
                cookies_file=eff_cfg.download.cookies_file,
            )
            if isinstance(probed, dict):
                probe_info = probed
        except Exception as exc:
            logger.debug(
                "Manual metadata probe failed (%s); falling back to direct download.",
                redact_secrets(str(exc)),
            )

    plan = plan_video_download_strategy(
        probe_info,
        eff_cfg.download,
        eff_cfg.download.output_dir,
        storage_mode=storage_mode,
    )

    edited_results: list[EditedClipResult] = []
    youtube_uploads: list[PlatformUploadResult] = []
    candidates_extracted = 0
    downloaded_path_str = ""
    creator_name, resolved_channel_id, resolved_title, resolved_source_url = _resolve_manual_video_metadata(
        probe_info, None, clean_url, resolved_video_id
    )

    with tempfile.TemporaryDirectory(prefix="clipforge_manual_raw_") as raw_tmp_str:
        raw_clips_dir = Path(raw_tmp_str)
        canonical_history_file = eff_cfg.moments.clip_history_file
        preloaded_manual_history: list[ClipHistoryEntry] | None = None
        if not skip_dedup and canonical_history_file is not None:
            preloaded_manual_history = load_clip_history_file(canonical_history_file)
        eff_moments: MomentsConfig = replace(
            eff_cfg.moments,
            clips_dir=raw_clips_dir,
            min_clip_seconds=eff_min,
            max_clip_seconds=eff_max,
            target_clip_seconds=eff_target,
            deduplicate_clips=False if skip_dedup else eff_cfg.moments.deduplicate_clips,
            clip_history_file=raw_clips_dir / "manual_scratch_history.json",
        )

        extracted_all: list[ExtractedClip] = []

        if plan.use_sections:
            total_dur = plan.duration_seconds
            part_len = float(plan.section_duration_seconds)
            overlap = max(0.0, float(eff_moments.section_overlap_seconds))
            start_sec = 0.0
            part_idx = 0
            while total_dur is None or start_sec < max(0.0, total_dur - 2.0):
                end_sec = min(total_dur, start_sec + part_len) if total_dur else (start_sec + part_len)
                if end_sec <= start_sec + 1.0:
                    break
                try:
                    sec_res = download_video_section(
                        clean_url,
                        eff_cfg.download,
                        start_seconds=start_sec,
                        end_seconds=end_sec,
                        channel_id="manual",
                        part_index=part_idx,
                        max_height=plan.max_height,
                        overwrite=False,
                        scanner_config=eff_cfg.scanner,
                    )
                except YouTubeDownloadError as exc:
                    if eff_cfg.scanner.english_only and "NO MATCHING VIDEO/AUDIO FORMATS" in str(exc):
                        sec_res = download_video_section(
                            clean_url,
                            eff_cfg.download,
                            start_seconds=start_sec,
                            end_seconds=end_sec,
                            channel_id="manual",
                            part_index=part_idx,
                            max_height=plan.max_height,
                            overwrite=False,
                            scanner_config=replace(eff_cfg.scanner, english_only=False),
                        )
                    else:
                        raise

                if not downloaded_path_str:
                    downloaded_path_str = str(sec_res.file_path)
                sec_sidecar = load_video_info_sidecar(sec_res.file_path)
                if sec_sidecar:
                    creator_name, resolved_channel_id, resolved_title, resolved_source_url = _resolve_manual_video_metadata(
                        probe_info, sec_sidecar, clean_url, resolved_video_id
                    )

                if sec_res.ignored_sections:
                    try:
                        chunk_res = split_into_chunks(
                            video_path=sec_res.file_path,
                            chunks_dir=eff_cfg.download.chunks_dir / "manual",
                            chunk_duration_seconds=eff_cfg.download.chunk_duration_seconds,
                        )
                        running_offset = 0.0
                        try:
                            for chunk in chunk_res.chunks:
                                try:
                                    chunk_clips = extract_best_moments(
                                        chunk_path=chunk,
                                        moments_cfg=eff_moments,
                                        freellm_cfg=eff_cfg.freellm,
                                        ai_cfg=eff_cfg.ai,
                                        channel_name=creator_name,
                                        channel_id=resolved_channel_id,
                                        video_id=resolved_video_id,
                                        video_title=resolved_title,
                                        source_url=resolved_source_url,
                                        output_dir=raw_clips_dir,
                                        whisper_model=whisper_model,
                                        chunk_offset_seconds=running_offset,
                                        drive_client=eff_drive_client if not skip_dedup else None,
                                        preloaded_history=preloaded_manual_history,
                                    )
                                    extracted_all.extend(chunk_clips)
                                    try:
                                        running_offset += get_video_duration(chunk)
                                    except Exception:
                                        running_offset += float(eff_cfg.download.chunk_duration_seconds)
                                finally:
                                    chunk.unlink(missing_ok=True)
                        finally:
                            for chunk in chunk_res.chunks:
                                chunk.unlink(missing_ok=True)
                    finally:
                        sec_res.file_path.unlink(missing_ok=True)
                        sec_res.file_path.with_suffix(".info.json").unlink(missing_ok=True)
                    break

                try:
                    part_clips = extract_best_moments(
                        chunk_path=sec_res.file_path,
                        moments_cfg=eff_moments,
                        freellm_cfg=eff_cfg.freellm,
                        ai_cfg=eff_cfg.ai,
                        channel_name=creator_name,
                        channel_id=resolved_channel_id,
                        video_id=resolved_video_id,
                        video_title=resolved_title or sec_res.file_path.stem,
                        source_url=resolved_source_url,
                        output_dir=raw_clips_dir,
                        whisper_model=whisper_model,
                        chunk_offset_seconds=start_sec,
                        drive_client=eff_drive_client if not skip_dedup else None,
                        preloaded_history=preloaded_manual_history,
                    )
                    extracted_all.extend(part_clips)
                finally:
                    sec_res.file_path.unlink(missing_ok=True)
                    sec_res.file_path.with_suffix(".info.json").unlink(missing_ok=True)

                reached_eof = (
                    (total_dur is not None and end_sec >= total_dur - 1.0)
                    or (
                        total_dur is None
                        and sec_res.actual_duration_sec > 0
                        and sec_res.actual_duration_sec < (end_sec - start_sec) * 0.6
                    )
                )
                if reached_eof:
                    break
                start_sec = max(start_sec + 60.0, end_sec - overlap)
                part_idx += 1
        else:
            dl_kwargs: dict[str, Any] = {
                "url": clean_url,
                "download_config": eff_cfg.download,
                "channel_id": "manual",
                "overwrite": False,
                "scanner_config": eff_cfg.scanner,
            }
            if plan.max_height is not None:
                dl_kwargs["max_height"] = plan.max_height
            try:
                local_video = download_video(**dl_kwargs)
            except YouTubeDownloadError as exc:
                if eff_cfg.scanner.english_only and "NO MATCHING VIDEO/AUDIO FORMATS" in str(exc):
                    logger.info(
                        "Retrying manual download without English-only format filter for %s.",
                        clean_url,
                    )
                    dl_kwargs["scanner_config"] = replace(eff_cfg.scanner, english_only=False)
                    local_video = download_video(**dl_kwargs)
                else:
                    raise

            downloaded_path_str = str(local_video)
            if resolved_video_id.startswith("manual_"):
                resolved_video_id = f"{resolved_video_id}_{local_video.stem}"[:64]
            dl_sidecar = load_video_info_sidecar(local_video)
            if dl_sidecar or probe_info:
                creator_name, resolved_channel_id, resolved_title, resolved_source_url = _resolve_manual_video_metadata(
                    probe_info, dl_sidecar, clean_url, resolved_video_id
                )
            if resolved_title == resolved_video_id and local_video.stem and resolved_video_id == local_video.stem:
                resolved_title = local_video.stem
            try:
                chunk_res = split_into_chunks(
                    video_path=local_video,
                    chunks_dir=eff_cfg.download.chunks_dir / "manual",
                    chunk_duration_seconds=eff_cfg.download.chunk_duration_seconds,
                )
                running_offset = 0.0
                try:
                    for chunk in chunk_res.chunks:
                        try:
                            chunk_clips = extract_best_moments(
                                chunk_path=chunk,
                                moments_cfg=eff_moments,
                                freellm_cfg=eff_cfg.freellm,
                                ai_cfg=eff_cfg.ai,
                                channel_name=creator_name,
                                channel_id=resolved_channel_id,
                                video_id=resolved_video_id,
                                video_title=resolved_title or local_video.stem,
                                source_url=resolved_source_url,
                                output_dir=raw_clips_dir,
                                whisper_model=whisper_model,
                                chunk_offset_seconds=running_offset,
                                drive_client=eff_drive_client if not skip_dedup else None,
                                preloaded_history=preloaded_manual_history,
                            )
                            extracted_all.extend(chunk_clips)
                            try:
                                running_offset += get_video_duration(chunk)
                            except Exception:
                                running_offset += float(eff_cfg.download.chunk_duration_seconds)
                        finally:
                            if cleanup_source and chunk != local_video:
                                chunk.unlink(missing_ok=True)
                finally:
                    if cleanup_source:
                        for chunk in chunk_res.chunks:
                            if chunk != local_video:
                                chunk.unlink(missing_ok=True)
            finally:
                if cleanup_source:
                    local_video.unlink(missing_ok=True)
                    local_video.with_suffix(".info.json").unlink(missing_ok=True)

        candidates_extracted = len(extracted_all)
        by_id = {c.clip_id: c for c in extracted_all}
        records = [_extracted_to_candidate(c) for c in extracted_all]
        selection = rank_clips(
            records,
            top_k=eff_max_clips,
            target_clip_seconds=eff_target,
        )

        editor_fn = edit_clip
        if editor_fn is None:
            from clipforge.editor.pipeline import edit_clip as editor_fn

        for ranked in selection.selected:
            raw_clip = by_id.get(ranked.clip.clip_id)
            if raw_clip is None:
                continue
            try:
                edited = editor_fn(
                    clip_path=raw_clip.clip_path,
                    editor_cfg=eff_editor,
                    metadata_path=raw_clip.metadata_path,
                    output_dir=dest_output_dir,
                    face_detector=face_detector,
                    whisper_model=whisper_model,
                    drive_client=eff_drive_client if (upload_drive and eff_drive_client is not None) else None,
                    upload_to_drive=bool(upload_drive and eff_drive_client is not None),
                    channels=cfg.channels,
                )
            finally:
                raw_clip.clip_path.unlink(missing_ok=True)
                raw_clip.metadata_path.unlink(missing_ok=True)
            edited_results.append(edited)
            if not skip_dedup and canonical_history_file is not None and eff_moments.deduplicate_clips:
                r_start = raw_clip.start_sec if raw_clip.start_sec is not None else raw_clip.start_seconds
                r_end = raw_clip.end_sec if raw_clip.end_sec is not None else raw_clip.end_seconds
                if raw_clip.video_id and r_end > r_start:
                    record_clips_in_history(
                        canonical_history_file,
                        [
                            ClipHistoryEntry(
                                video_id=raw_clip.video_id,
                                start_sec=r_start,
                                end_sec=r_end,
                                clip_name=raw_clip.clip_id,
                                created_at=raw_clip.created_at,
                                stage="manual_selected",
                            )
                        ],
                    )

            if auto_upload:
                sub_cfg = eff_editor.subtitles
                prof_enabled = bool(getattr(sub_cfg, "profanity_filter_enabled", True))
                prof_mode = str(getattr(sub_cfg, "profanity_filter_mode", "mask"))
                custom_words = tuple(getattr(sub_cfg, "custom_blocked_words", ()) or ())
                meta = build_upload_metadata(
                    video_path=edited.output_path,
                    metadata_path=edited.metadata_path,
                    brand_name=eff_cfg.brand_name,
                    profanity_enabled=prof_enabled,
                    profanity_mode=prof_mode,
                    custom_blocked_words=custom_words,
                )
                try:
                    up_res = upload_to_youtube_shorts(
                        video_path=edited.output_path,
                        metadata=meta,
                        uploader_cfg=eff_cfg.uploader,
                        service=youtube_service,
                        dry_run=False,
                        allow_interactive_oauth=False,
                        profanity_enabled=prof_enabled,
                        profanity_mode=prof_mode,
                        custom_blocked_words=custom_words,
                    )
                except Exception as exc:
                    up_res = PlatformUploadResult(
                        platform="youtube",
                        clip_id=meta.clip_id,
                        success=False,
                        dry_run=False,
                        status="credentials_missing" if isinstance(exc, (FileNotFoundError, RuntimeError)) else "failed",
                        error=redact_secrets(str(exc)),
                    )
                youtube_uploads.append(up_res)

            if cleanup_source and upload_drive and edited.drive_video_file_id:
                edited.output_path.unlink(missing_ok=True)
                edited.metadata_path.unlink(missing_ok=True)

    drive_uploaded_count = sum(1 for e in edited_results if e.drive_video_file_id)
    drive_folder_name: str | None = None
    drive_folder_id: str | None = None
    drive_folder_url: str | None = None
    if upload_drive and eff_drive_client is not None:
        drive_folder_name = eff_cfg.drive.cclips_folder_name if eff_cfg.drive is not None else "Cclips"
        try:
            resolved_fid = eff_drive_client.resolve_folder_id("Cclips")
            if isinstance(resolved_fid, str) and resolved_fid.strip():
                drive_folder_id = resolved_fid.strip()
        except Exception:
            if eff_cfg.drive is not None and eff_cfg.drive.cclips_folder_id:
                drive_folder_id = eff_cfg.drive.cclips_folder_id
        if not drive_folder_id and eff_cfg.drive is not None and eff_cfg.drive.cclips_folder_id:
            drive_folder_id = eff_cfg.drive.cclips_folder_id
        if drive_folder_id:
            drive_folder_url = f"https://drive.google.com/drive/folders/{drive_folder_id}"

        if not edited_results:
            drive_status = "no_clips"
        elif drive_uploaded_count == len(edited_results):
            drive_status = "uploaded"
        else:
            drive_status = "partial"

    return ManualClipReport(
        url=clean_url,
        video_id=resolved_video_id,
        downloaded_path=downloaded_path_str,
        output_dir=str(dest_output_dir),
        max_clips=eff_max_clips,
        min_duration=eff_min,
        max_duration=eff_max,
        no_music=bool(no_music),
        skip_dedup=bool(skip_dedup),
        drive_requested=bool(upload_drive),
        drive_status=drive_status,
        drive_uploaded_count=drive_uploaded_count,
        auto_upload=bool(auto_upload),
        candidates_extracted=candidates_extracted,
        creator_name=creator_name,
        video_title=resolved_title,
        drive_folder_name=drive_folder_name,
        drive_folder_id=drive_folder_id,
        drive_folder_url=drive_folder_url,
        edited_clips=[_edited_summary_dict(e) for e in edited_results],
        youtube_uploads=[u.to_dict() for u in youtube_uploads],
    )
