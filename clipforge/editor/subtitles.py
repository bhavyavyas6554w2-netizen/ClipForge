"""Phase 3 Step 8: faster-whisper word-level subtitle engine with ASS styles & FFmpeg filters."""

from __future__ import annotations

import logging
import math
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from PIL import Image, ImageDraw

from clipforge.config import MomentsConfig, SubtitlesConfig
from clipforge.editor.fonts import ResolvedFont, resolve_font
from clipforge.scanner.moment_extractor import extract_audio_wav, transcribe_audio_with_words
from clipforge.utils.profanity import sanitize_text, sanitize_word_token

logger = logging.getLogger(__name__)

ANIMATION_ALIASES: dict[str, str] = {
    "karaoke_color_fill": "karaoke_color_fill",
    "karaoke": "karaoke_color_fill",
    "karaoke_highlight": "karaoke_color_fill",
    "moving_background_box": "moving_background_box",
    "moving_box": "moving_background_box",
    "box": "moving_background_box",
    "active_word_pop": "active_word_pop",
    "scale_up": "active_word_pop",
    "active_word_pop_scale_up": "active_word_pop",
    "spring_elastic_pop_in": "spring_elastic_pop_in",
    "spring": "spring_elastic_pop_in",
    "elastic_pop_in": "spring_elastic_pop_in",
    "blur_in": "blur_in",
    "mask_slide_up": "mask_slide_up",
    "slide_up": "mask_slide_up",
    "drop_shadow": "drop_shadow",
    "thick_outer_stroke": "thick_outer_stroke",
    "stroke": "thick_outer_stroke",
    "glitch_rgb_split": "glitch_rgb_split",
    "glitch": "glitch_rgb_split",
    "rgb_split": "glitch_rgb_split",
    "tracking_expand": "tracking_expand",
}

FILTER_ALIASES: dict[str, str] = {
    "thick_outer_stroke": "thick_outer_stroke",
    "stroke": "thick_outer_stroke",
    "soft_white_glow": "soft_white_glow",
    "glow": "soft_white_glow",
    "deep_glow": "deep_glow",
    "soft_drop_shadow": "soft_drop_shadow",
    "shadow": "soft_drop_shadow",
    "hard_drop_shadow": "hard_drop_shadow",
    "dark_bottom_vignette": "dark_bottom_vignette",
    "vignette": "dark_bottom_vignette",
    "box": "box",
    "moving_box": "box",
    "karaoke_highlight": "karaoke_highlight",
    "gradient_overlay": "gradient_overlay",
    # Optional heavy filters (handled via OptionalOverlayFilterRenderer fallback)
    "halation": "halation",
    "glassmorphism": "glassmorphism",
    "metallic_chrome": "metallic_chrome",
    "chrome": "metallic_chrome",
    "chromatic_aberration": "chromatic_aberration",
    "3d_extrude": "3d_extrude",
    "bevel_emboss": "3d_extrude",
    "motion_blur": "motion_blur",
}

CORE_FILTERS = frozenset(
    {
        "thick_outer_stroke",
        "soft_white_glow",
        "deep_glow",
        "soft_drop_shadow",
        "hard_drop_shadow",
        "dark_bottom_vignette",
        "box",
        "karaoke_highlight",
        "gradient_overlay",
    }
)


@dataclass(frozen=True)
class SubtitleWord:
    """Word with clip-relative start/end timestamps in seconds."""

    text: str
    start: float
    end: float


@dataclass(frozen=True)
class SubtitleLine:
    """Short punchy caption line containing word-level timings."""

    words: list[SubtitleWord]
    start: float
    end: float

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


def normalize_animation_name(name: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    if key in ANIMATION_ALIASES:
        return ANIMATION_ALIASES[key]
    raise ValueError(f"Unsupported subtitle animation '{name}'.")


def normalize_filter_name(name: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    if key in FILTER_ALIASES:
        return FILTER_ALIASES[key]
    raise ValueError(f"Unsupported subtitle filter '{name}'.")


def hex_to_ass_bgr(hex_color: str, alpha: int = 0) -> str:
    """Convert '#RRGGBB' into ASS '&HAABBGGRR&' color notation."""
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        cleaned = "FFFFFF"
    r = int(cleaned[0:2], 16)
    g = int(cleaned[2:4], 16)
    b = int(cleaned[4:6], 16)
    a = max(0, min(255, int(alpha)))
    return f"&H{a:02X}{b:02X}{g:02X}{r:02X}"


def _coerce_finite_float(value: Any, default: float | None = 0.0) -> float | None:
    """Parse value as a finite float or return default."""
    if value is None:
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return num if math.isfinite(num) else default


def format_ass_timestamp(seconds: float) -> str:
    """Format seconds into ASS H:MM:SS.cc timestamp, safely bounding non-finite values."""
    try:
        val = float(seconds)
    except (TypeError, ValueError):
        val = 0.0
    if not math.isfinite(val):
        s = 359999.99 if val > 0 else 0.0
    else:
        s = max(0.0, min(val, 999999.99))
    cs_total = int(round(s * 100.0))
    hours, rem = divmod(cs_total, 360000)
    minutes, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a filesystem path for single-quoted FFmpeg libass filter arguments on Windows/POSIX."""
    posix = path.resolve().as_posix()
    posix = posix.replace("\\", "/")
    posix = posix.replace(":", r"\:")
    posix = posix.replace("'", r"'\''")
    return posix


def _escape_ass_text(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")


def coerce_subtitle_words(
    raw_words: Sequence[Any],
    max_duration: float | None = None,
    *,
    profanity_enabled: bool = True,
    profanity_mode: str = "mask",
    custom_blocked_words: Sequence[str] = (),
) -> list[SubtitleWord]:
    """Normalize word dicts or TranscriptWord objects into sorted, sanitized SubtitleWord items."""
    safe_max_dur: float | None = None
    if max_duration is not None:
        parsed_max = _coerce_finite_float(max_duration, None)
        if parsed_max is None or parsed_max <= 0.0:
            return []
        safe_max_dur = parsed_max

    out: list[SubtitleWord] = []
    for item in raw_words or ():
        if isinstance(item, SubtitleWord):
            w_text = str(item.text or "").strip()
            raw_start: Any = item.start
            raw_end: Any = item.end
        elif isinstance(item, dict):
            w_text = str(item.get("word") or item.get("text") or "").strip()
            raw_start = item.get("start", 0.0)
            raw_end = item.get("end")
        else:
            w_text = str(getattr(item, "word", getattr(item, "text", ""))).strip()
            raw_start = getattr(item, "start", 0.0)
            raw_end = getattr(item, "end", None)

        w_start = _coerce_finite_float(raw_start, None)
        if w_start is None:
            continue
        w_start = max(0.0, w_start)
        w_end = _coerce_finite_float(raw_end, w_start + 0.2)
        if w_end is None:
            w_end = w_start + 0.2

        w_text = sanitize_word_token(
            w_text,
            enabled=profanity_enabled,
            mode=profanity_mode,
            custom_blocked_words=custom_blocked_words,
        )
        if not w_text:
            continue
        w_end = max(w_start + 0.06, w_end)
        if safe_max_dur is not None:
            if w_start >= safe_max_dur:
                continue
            w_end = min(safe_max_dur, w_end)
            if w_end <= w_start:
                continue
        out.append(SubtitleWord(text=w_text, start=round(w_start, 3), end=round(w_end, 3)))

    out.sort(key=lambda w: w.start)
    return out


def extract_word_timestamps_for_clip(
    clip_path: Path,
    subtitles_cfg: SubtitlesConfig,
    existing_words: Sequence[Any] | None = None,
    clip_duration: float | None = None,
    whisper_model: Any | None = None,
    trim_lead_seconds: float = 0.0,
) -> list[SubtitleWord]:
    """Return word-level timestamps from sidecar metadata or faster-whisper (CPU int8, 2 threads)."""
    prof_enabled = bool(getattr(subtitles_cfg, "profanity_filter_enabled", True))
    prof_mode = str(getattr(subtitles_cfg, "profanity_filter_mode", "mask"))
    custom_words = tuple(getattr(subtitles_cfg, "custom_blocked_words", ()) or ())

    if existing_words:
        parsed = coerce_subtitle_words(
            existing_words,
            max_duration=clip_duration,
            profanity_enabled=prof_enabled,
            profanity_mode=prof_mode,
            custom_blocked_words=custom_words,
        )
        if parsed:
            return parsed

    with tempfile.TemporaryDirectory(prefix="clipforge_subs_") as tmp_dir:
        wav_path = Path(tmp_dir) / f"{clip_path.stem}.wav"
        has_audio = extract_audio_wav(clip_path, wav_path)
        if not has_audio:
            return []

        moments_cfg = MomentsConfig(
            clips_dir=Path(tmp_dir),
            whisper_model=subtitles_cfg.whisper_model,
            whisper_device=subtitles_cfg.whisper_device,
            whisper_compute_type=subtitles_cfg.whisper_compute_type,
            whisper_cpu_threads=subtitles_cfg.whisper_cpu_threads,
        )
        segments, _ = transcribe_audio_with_words(
            wav_path=wav_path,
            moments_cfg=moments_cfg,
            whisper_model=whisper_model,
        )

    raw_lead = _coerce_finite_float(trim_lead_seconds, 0.0)
    lead = max(0.0, raw_lead if raw_lead is not None else 0.0)
    all_words: list[Any] = []
    for seg in segments:
        if seg.words:
            for w in seg.words:
                w_text = str(getattr(w, "word", getattr(w, "text", ""))).strip()
                if not w_text:
                    continue
                raw_ws = _coerce_finite_float(getattr(w, "start", None), None)
                if raw_ws is None:
                    continue
                w_start = raw_ws - lead
                raw_we = _coerce_finite_float(getattr(w, "end", None), raw_ws + 0.2)
                w_end = (raw_we if raw_we is not None else raw_ws + 0.2) - lead
                if w_end <= 0.02:
                    continue
                all_words.append(SubtitleWord(text=w_text, start=max(0.0, w_start), end=w_end))
        elif seg.text.strip():
            # Fallback if model returned segment without word items; preserve timing per token
            tokens = seg.text.strip().split()
            seg_start = _coerce_finite_float(getattr(seg, "start", 0.0), 0.0) or 0.0
            seg_end = _coerce_finite_float(getattr(seg, "end", seg_start + 0.1), seg_start + 0.1) or (seg_start + 0.1)
            span = max(0.1, seg_end - seg_start) / max(1, len(tokens))
            for i, tok in enumerate(tokens):
                w_start = (seg_start + i * span) - lead
                w_end = (seg_start + (i + 1) * span) - lead
                if w_end <= 0.02:
                    continue
                all_words.append(
                    SubtitleWord(
                        text=tok,
                        start=max(0.0, w_start),
                        end=w_end,
                    )
                )
    return coerce_subtitle_words(
        all_words,
        max_duration=clip_duration,
        profanity_enabled=prof_enabled,
        profanity_mode=prof_mode,
        custom_blocked_words=custom_words,
    )


def group_words_into_lines(
    words: Sequence[SubtitleWord],
    max_words_per_line: int = 4,
    max_chars_per_line: int = 26,
    pause_threshold_s: float = 0.45,
) -> list[SubtitleLine]:
    """Group word timestamps into readable short-form caption lines."""
    if not words:
        return []

    max_w = max(1, int(max_words_per_line))
    lines: list[SubtitleLine] = []
    buf: list[SubtitleWord] = []

    def _flush() -> None:
        if not buf:
            return
        lines.append(
            SubtitleLine(
                words=list(buf),
                start=buf[0].start,
                end=max(buf[-1].end, buf[0].start + 0.12),
            )
        )
        buf.clear()

    for w in words:
        if buf:
            prev = buf[-1]
            char_len = sum(len(x.text) for x in buf) + len(buf) + len(w.text)
            gap = w.start - prev.end
            ends_sentence = prev.text.endswith((".", "!", "?"))
            if len(buf) >= max_w or char_len > max_chars_per_line or gap > pause_threshold_s or ends_sentence:
                _flush()
        buf.append(w)

    _flush()

    # Ensure strictly non-overlapping line boundaries
    fixed: list[SubtitleLine] = []
    for idx, line in enumerate(lines):
        end = line.end
        if idx + 1 < len(lines):
            next_start = lines[idx + 1].start
            if end > next_start:
                end = max(line.start + 0.08, next_start - 0.01)
        fixed.append(SubtitleLine(words=line.words, start=line.start, end=round(end, 3)))
    return fixed


def _resolve_position_layout(
    position: str,
    canvas_w: int,
    canvas_h: int,
    x_percent: float | None = None,
    y_percent: float | None = None,
) -> tuple[int, int, int, int]:
    """Return (alignment, margin_v, anchor_x, anchor_y) for ASS PlayRes 1080x1920."""
    pos = position.strip().lower().replace("-", "_")
    if pos == "custom" or x_percent is not None or y_percent is not None:
        fallback_y = 12.0 if pos == "top" else (50.0 if pos == "center" else 82.0)
        xp = max(0.0, min(100.0, float(50.0 if x_percent is None else x_percent)))
        yp = max(0.0, min(100.0, float(fallback_y if y_percent is None else y_percent)))
        anchor_x = int(round((xp / 100.0) * canvas_w))
        anchor_y = int(round((yp / 100.0) * canvas_h))
        return 5, 0, anchor_x, anchor_y

    cx = canvas_w // 2
    if pos == "top":
        return 8, 170, cx, 190
    if pos == "center":
        return 5, 0, cx, canvas_h // 2
    # Default: bottom (safe above Shorts/Reels description & action buttons)
    return 2, 270, cx, canvas_h - 270


def create_bottom_vignette_png(
    width: int,
    height: int,
    out_path: Path,
    band_ratio: float = 0.42,
    max_alpha: int = 190,
) -> Path:
    """Create a smooth vertical dark gradient PNG overlay for dark_bottom_vignette/gradient_overlay."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    start_y = int(height * (1.0 - band_ratio))
    span = max(1, height - start_y)
    for y in range(start_y, height):
        t = (y - start_y) / float(span)
        alpha = int(round((t ** 1.45) * max_alpha))
        draw.line([(0, y), (width, y)], fill=(0, 0, 0, alpha))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


class OptionalOverlayFilterRenderer:
    """Optional style translator for heavy CSS/shader-inspired filters (non-blocking MVP fallback)."""

    HEAVY_FILTER_STYLES: dict[str, dict[str, Any]] = {
        "halation": {"outline": 5, "shadow": 2, "glow_alpha": "55", "glow_blur": 14, "glow_color": "&H0066AAFF"},
        "glassmorphism": {"border_style": 3, "outline": 12, "shadow": 0, "back_color": "&H88222222"},
        "metallic_chrome": {"outline": 5, "shadow": 5, "primary_override": "&H00EAEAEA"},
        "chromatic_aberration": {"outline": 4, "shadow": 2, "rgb_split": True},
        "3d_extrude": {"outline": 5, "shadow": 10, "hard_shadow": True},
        "motion_blur": {"outline": 5, "shadow": 3, "entry_blur": True},
    }

    @classmethod
    def get_ass_overrides(cls, canonical_filter: str) -> dict[str, Any]:
        return dict(cls.HEAVY_FILTER_STYLES.get(canonical_filter, {}))


def _style_parameters_for_filter(
    canonical_filter: str,
    primary_ass: str,
    highlight_ass: str,
    is_bold: int,
) -> dict[str, Any]:
    """Compute ASS style parameters for core filters and optional heavy filters."""
    params: dict[str, Any] = {
        "primary": primary_ass,
        "secondary": highlight_ass,
        "outline_color": "&H00000000",
        "back_color": "&H90000000",
        "border_style": 1,
        "outline": 6,
        "shadow": 2,
        "bold": is_bold,
        "glow_layer": False,
        "glow_color": "&H00FFFFFF",
        "glow_alpha": "70",
        "glow_blur": 11,
        "rgb_split": False,
        "entry_blur": False,
        "needs_vignette": False,
        "extra_tag": "",
    }

    if canonical_filter == "thick_outer_stroke":
        params["outline"] = 7
        params["shadow"] = 2
    elif canonical_filter == "soft_drop_shadow":
        params["outline"] = 3
        params["shadow"] = 6
        params["extra_tag"] = r"\blur1.2"
    elif canonical_filter == "hard_drop_shadow":
        params["outline"] = 3
        params["shadow"] = 8
    elif canonical_filter == "soft_white_glow":
        params["outline"] = 4
        params["shadow"] = 1
        params["glow_layer"] = True
        params["glow_color"] = "&H00FFFFFF"
        params["glow_alpha"] = "75"
        params["glow_blur"] = 11
    elif canonical_filter == "deep_glow":
        params["outline"] = 4
        params["shadow"] = 1
        params["glow_layer"] = True
        params["glow_color"] = highlight_ass
        params["glow_alpha"] = "55"
        params["glow_blur"] = 15
    elif canonical_filter in {"dark_bottom_vignette", "gradient_overlay"}:
        params["outline"] = 6
        params["shadow"] = 3
        params["needs_vignette"] = True
    elif canonical_filter == "box":
        params["border_style"] = 3
        params["outline"] = 12
        params["shadow"] = 0
        params["back_color"] = "&H66000000"
        params["outline_color"] = "&H66000000"
    elif canonical_filter == "karaoke_highlight":
        params["outline"] = 6
        params["shadow"] = 3
    else:
        overrides = OptionalOverlayFilterRenderer.get_ass_overrides(canonical_filter)
        if "outline" in overrides:
            params["outline"] = overrides["outline"]
        if "shadow" in overrides:
            params["shadow"] = overrides["shadow"]
        if "border_style" in overrides:
            params["border_style"] = overrides["border_style"]
            params["outline_color"] = overrides.get("back_color", "&H80000000")
        if "back_color" in overrides:
            params["back_color"] = overrides["back_color"]
        if "glow_color" in overrides:
            params["glow_layer"] = True
            params["glow_color"] = overrides["glow_color"]
            params["glow_alpha"] = overrides.get("glow_alpha", "60")
            params["glow_blur"] = overrides.get("glow_blur", 14)
        if "primary_override" in overrides:
            params["primary"] = overrides["primary_override"]
        params["rgb_split"] = bool(overrides.get("rgb_split", False))
        params["entry_blur"] = bool(overrides.get("entry_blur", False))

    return params


def _line_entry_tags(animation: str, anchor_x: int, anchor_y: int, entry_blur: bool) -> str:
    if animation == "spring_elastic_pop_in":
        return r"\fscx62\fscy62\t(0,95,\fscx118\fscy118)\t(95,180,\fscx96\fscy96)\t(180,240,\fscx100\fscy100)"
    if animation == "blur_in" or entry_blur:
        return r"\be6\blur8\alpha&HAA&\t(0,180,\be0\blur0\alpha&H00&)"
    if animation == "mask_slide_up":
        return rf"\move({anchor_x},{anchor_y + 36},{anchor_x},{anchor_y},0,160)\fad(100,40)"
    if animation == "drop_shadow":
        return r"\shad7\fad(80,40)"
    if animation == "thick_outer_stroke":
        return r"\bord8\fad(70,35)"
    if animation == "tracking_expand":
        return r"\fsp-3\t(0,220,\fsp5)"
    return ""


def generate_ass_subtitles(
    lines: Sequence[SubtitleLine],
    out_ass_path: Path,
    subtitles_cfg: SubtitlesConfig,
    resolved_font: ResolvedFont,
    canvas_w: int = 1080,
    canvas_h: int = 1920,
) -> tuple[Path, bool]:
    """Write a styled .ass subtitle script and return (ass_path, needs_vignette_overlay)."""
    canonical_anim = normalize_animation_name(subtitles_cfg.animation)
    canonical_filter = normalize_filter_name(subtitles_cfg.filter)
    primary_ass = hex_to_ass_bgr(subtitles_cfg.primary_color, alpha=0)
    highlight_ass = hex_to_ass_bgr(subtitles_cfg.highlight_color, alpha=0)
    is_bold = -1 if resolved_font.weight == "bold" else 0

    style = _style_parameters_for_filter(
        canonical_filter=canonical_filter,
        primary_ass=primary_ass,
        highlight_ass=highlight_ass,
        is_bold=is_bold,
    )

    if canonical_anim == "moving_background_box":
        style["border_style"] = 3
        style["outline"] = max(10, style["outline"])
        style["back_color"] = "&H70000000"
        style["outline_color"] = "&H70000000"

    pos_norm = subtitles_cfg.position.strip().lower().replace("-", "_")
    is_custom_xy = (
        pos_norm == "custom"
        or subtitles_cfg.x_percent is not None
        or subtitles_cfg.y_percent is not None
    )
    alignment, margin_v, anchor_x, anchor_y = _resolve_position_layout(
        subtitles_cfg.position,
        canvas_w=canvas_w,
        canvas_h=canvas_h,
        x_percent=subtitles_cfg.x_percent,
        y_percent=subtitles_cfg.y_percent,
    )

    font_size = max(24, int(subtitles_cfg.size))
    header = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {canvas_w}",
            f"PlayResY: {canvas_h}",
            "ScaledBorderAndShadow: yes",
            "WrapStyle: 2",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
            "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding",
            (
                f"Style: Default,{resolved_font.ass_font_name},{font_size},"
                f"{style['primary']},{style['secondary']},{style['outline_color']},{style['back_color']},"
                f"{style['bold']},0,0,0,100,100,0,0,{style['border_style']},"
                f"{style['outline']},{style['shadow']},{alignment},60,60,{margin_v},1"
            ),
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )

    events: list[str] = []
    word_level_anims = {"karaoke_color_fill", "active_word_pop", "moving_background_box"}

    for line in lines:
        if not line.words:
            continue

        entry_tag = _line_entry_tags(
            canonical_anim,
            anchor_x=anchor_x,
            anchor_y=anchor_y,
            entry_blur=bool(style["entry_blur"]),
        )
        # Keep \an5\pos(x,y) explicit when custom placement is active unless \move already places the line.
        pos_prefix = ""
        glow_pos_prefix = ""
        if is_custom_xy:
            if canonical_anim == "mask_slide_up":
                pos_prefix = r"\an5"
                glow_pos_prefix = rf"\an5\move({anchor_x},{anchor_y + 36},{anchor_x},{anchor_y},0,160)\fad(100,40)"
            else:
                pos_prefix = rf"\an5\pos({anchor_x},{anchor_y})"
                glow_pos_prefix = pos_prefix

        base_extra = f"{pos_prefix}{style['extra_tag']}{entry_tag}"

        def _emit_dialogue(layer: int, start_s: float, end_s: float, text_body: str) -> None:
            events.append(
                f"Dialogue: {layer},{format_ass_timestamp(start_s)},{format_ass_timestamp(end_s)},"
                f"Default,,0,0,0,,{text_body}"
            )

        if canonical_anim in word_level_anims:
            # Emit crisp word-by-word active highlight slices across the line span
            for w_idx, active_w in enumerate(line.words):
                slice_start = line.start if w_idx == 0 else max(line.start, active_w.start)
                if w_idx + 1 < len(line.words):
                    slice_end = min(line.end, max(slice_start + 0.05, line.words[w_idx + 1].start))
                else:
                    slice_end = line.end
                if slice_end <= slice_start:
                    continue

                rendered_tokens: list[str] = []
                prof_enabled = bool(getattr(subtitles_cfg, "profanity_filter_enabled", True))
                prof_mode = str(getattr(subtitles_cfg, "profanity_filter_mode", "mask"))
                custom_words = tuple(getattr(subtitles_cfg, "custom_blocked_words", ()) or ())
                for j, tok in enumerate(line.words):
                    clean_tok = sanitize_word_token(
                        tok.text,
                        enabled=prof_enabled,
                        mode=prof_mode,
                        custom_blocked_words=custom_words,
                    )
                    if not clean_tok:
                        continue
                    esc = _escape_ass_text(clean_tok)
                    if j == w_idx:
                        if canonical_anim == "active_word_pop":
                            rendered_tokens.append(
                                rf"{{\c{highlight_ass}&\fscx120\fscy120\t(0,110,\fscx105\fscy105)}}{esc}"
                                rf"{{\c{style['primary']}&\fscx100\fscy100}}"
                            )
                        else:
                            rendered_tokens.append(
                                rf"{{\c{highlight_ass}&}}{esc}{{\c{style['primary']}&}}"
                            )
                    else:
                        rendered_tokens.append(esc)

                if not rendered_tokens:
                    continue
                line_body = " ".join(rendered_tokens)
                prefix = f"{{{base_extra}}}" if base_extra else ""
                if style["glow_layer"]:
                    safe_glow_line = sanitize_text(
                        line.text,
                        enabled=prof_enabled,
                        mode=prof_mode,
                        custom_blocked_words=custom_words,
                    )
                    glow_text = _escape_ass_text(safe_glow_line)
                    _emit_dialogue(
                        0,
                        slice_start,
                        slice_end,
                        rf"{{{glow_pos_prefix}\blur{style['glow_blur']}\bord{style['outline'] + 4}"
                        rf"\3c{style['glow_color']}&\alpha&H{style['glow_alpha']}&}}{glow_text}",
                    )
                _emit_dialogue(1, slice_start, slice_end, f"{prefix}{line_body}")
        else:
            prof_enabled = bool(getattr(subtitles_cfg, "profanity_filter_enabled", True))
            prof_mode = str(getattr(subtitles_cfg, "profanity_filter_mode", "mask"))
            custom_words = tuple(getattr(subtitles_cfg, "custom_blocked_words", ()) or ())
            safe_line_text = sanitize_text(
                line.text,
                enabled=prof_enabled,
                mode=prof_mode,
                custom_blocked_words=custom_words,
            )
            if not safe_line_text:
                continue
            esc_line = _escape_ass_text(safe_line_text)
            prefix = f"{{{base_extra}}}" if base_extra else ""

            if canonical_anim == "glitch_rgb_split" or style["rgb_split"]:
                glitch_end = min(line.end, line.start + 0.16)
                an_prefix = r"\an5" if is_custom_xy else ""
                _emit_dialogue(
                    0,
                    line.start,
                    glitch_end,
                    rf"{{{an_prefix}\pos({anchor_x - 5},{anchor_y})\c&H00FFFF00&\bord2\shad0}}{esc_line}",
                )
                _emit_dialogue(
                    0,
                    line.start,
                    glitch_end,
                    rf"{{{an_prefix}\pos({anchor_x + 5},{anchor_y})\c&H00FF00FF&\bord2\shad0}}{esc_line}",
                )

            if style["glow_layer"]:
                _emit_dialogue(
                    0,
                    line.start,
                    line.end,
                    rf"{{{glow_pos_prefix}\blur{style['glow_blur']}\bord{style['outline'] + 4}"
                    rf"\3c{style['glow_color']}&\alpha&H{style['glow_alpha']}&}}{esc_line}",
                )

            _emit_dialogue(1, line.start, line.end, f"{prefix}{esc_line}")

    out_ass_path.parent.mkdir(parents=True, exist_ok=True)
    out_ass_path.write_text(header + "\n" + "\n".join(events) + "\n", encoding="utf-8")
    return out_ass_path, bool(style["needs_vignette"])


def prepare_subtitles_for_clip(
    clip_path: Path,
    subtitles_cfg: SubtitlesConfig,
    work_dir: Path,
    existing_words: Sequence[Any] | None = None,
    clip_duration: float | None = None,
    canvas_w: int = 1080,
    canvas_h: int = 1920,
    whisper_model: Any | None = None,
    allow_font_download: bool = True,
    trim_lead_seconds: float = 0.0,
) -> tuple[Path | None, ResolvedFont | None, Path | None, list[SubtitleWord]]:
    """Extract/normalize words, resolve font, and build .ass + optional vignette PNG."""
    if not subtitles_cfg.enabled:
        return None, None, None, []

    words = extract_word_timestamps_for_clip(
        clip_path=clip_path,
        subtitles_cfg=subtitles_cfg,
        existing_words=existing_words,
        clip_duration=clip_duration,
        whisper_model=whisper_model,
        trim_lead_seconds=trim_lead_seconds,
    )
    if not words:
        return None, None, None, []

    resolved_font = resolve_font(
        font_name=subtitles_cfg.font,
        weight=subtitles_cfg.weight,
        fonts_dir=subtitles_cfg.fonts_dir,
        allow_download=allow_font_download,
    )
    lines = group_words_into_lines(
        words,
        max_words_per_line=subtitles_cfg.max_words_per_line,
    )
    ass_path, needs_vignette = generate_ass_subtitles(
        lines=lines,
        out_ass_path=work_dir / "subtitles.ass",
        subtitles_cfg=subtitles_cfg,
        resolved_font=resolved_font,
        canvas_w=canvas_w,
        canvas_h=canvas_h,
    )
    vignette_path: Path | None = None
    if needs_vignette:
        vignette_path = create_bottom_vignette_png(
            width=canvas_w,
            height=canvas_h,
            out_path=work_dir / "bottom_vignette.png",
        )
    return ass_path, resolved_font, vignette_path, words
