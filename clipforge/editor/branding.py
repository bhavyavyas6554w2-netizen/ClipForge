"""Phase 3 Step 9: ClipForge watermark badge and end-card branding overlays."""

from __future__ import annotations

import base64
import binascii
import io
import logging
import math
import re
import unicodedata
import zlib
from pathlib import Path
from typing import Any, Mapping

from fontTools.ttLib import TTFont
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from clipforge.config import BrandingConfig, PROJECT_ROOT, SUPPORTED_LOGO_SHAPES

logger = logging.getLogger(__name__)

_LOGO_DATA_URL_RE = re.compile(
    r"^data:image/(png|jpeg|jpg|webp);base64,([A-Za-z0-9+/=\s]+)$",
    re.IGNORECASE,
)
MAX_LOGO_DATA_URL_CHARS = 3 * 1024 * 1024
MAX_LOGO_DECODED_BYTES = 2 * 1024 * 1024
MAX_LOGO_FILE_BYTES = 5 * 1024 * 1024
MAX_LOGO_SOURCE_DIMENSION = 4096
MAX_LOGO_TARGET_SIZE = 512

PLACEHOLDER_CREATOR_NAMES: frozenset[str] = frozenset(
    {
        "",
        "manual",
        "unknown",
        "na",
        "n/a",
        "none",
        "null",
        "undefined",
        "local",
        "youtube",
        "video",
        "default",
    }
)


def clean_creator_name(raw_name: Any) -> str:
    """Normalize a creator/channel name and reject placeholder strings like 'Manual' or 'Unknown'."""
    if raw_name is None:
        return ""
    cleaned = " ".join(str(raw_name).split()).strip()
    if cleaned.startswith("@"):
        cleaned_no_at = cleaned[1:].strip()
    else:
        cleaned_no_at = cleaned
    if not cleaned_no_at or cleaned_no_at.lower() in PLACEHOLDER_CREATOR_NAMES:
        return ""
    if cleaned.lower() in PLACEHOLDER_CREATOR_NAMES:
        return ""
    return cleaned_no_at if cleaned.startswith("@") else cleaned


def resolve_creator_name(
    metadata: Mapping[str, Any] | None,
    *,
    fallback: Any = "",
) -> str:
    """Resolve creator attribution via priority chain: channel -> uploader -> creator -> uploader_id."""
    if isinstance(metadata, Mapping):
        for key in ("channel", "uploader", "creator", "channel_name"):
            cand = clean_creator_name(metadata.get(key))
            if cand:
                return cand
        creators = metadata.get("creators")
        if isinstance(creators, (list, tuple)):
            for item in creators:
                cand = clean_creator_name(item)
                if cand:
                    return cand
        uploader_id = metadata.get("uploader_id")
        if uploader_id is not None:
            raw_uid = str(uploader_id).strip()
            if raw_uid.startswith("@"):
                raw_uid = raw_uid[1:].strip()
            cand = clean_creator_name(raw_uid)
            if cand and not (cand.startswith("UC") and len(cand) == 24 and cand.isalnum()):
                return cand
    return clean_creator_name(fallback)


_TRAILING_SUFFIX_SEP_RE = re.compile(
    r"[\s_\-|./]+(?:gaming|gamer|games|vlogs?|live|clips|shorts|plays|reacts|streams|official|tv|yt|hd)\s*$",
    re.IGNORECASE,
)
_TRAILING_SUFFIX_CAMEL_RE = re.compile(
    r"(?<=[a-z0-9])(?:Gaming|Gamer|Games|Vlogs|Vlog|Live|Clips|Shorts|Plays|Reacts|Streams|Official|TV|YT|HD)$"
)


def strip_creator_name_suffixes(raw_name: Any) -> str:
    """Strip leading @ and trailing generic channel suffixes while preserving a non-empty base name."""
    if raw_name is None:
        return ""
    s = " ".join(str(raw_name).split()).strip()
    s = s.lstrip("@").strip()
    if not s:
        return ""
    while True:
        prev = s
        cand = _TRAILING_SUFFIX_SEP_RE.sub("", s).strip(" -_|./")
        if cand:
            s = cand
        cand2 = _TRAILING_SUFFIX_CAMEL_RE.sub("", s).strip(" -_|./")
        if cand2:
            s = cand2
        if s == prev:
            break
    return s


def resolve_base_creator_name(
    metadata: Mapping[str, Any] | None,
    *,
    channels: Any = None,
    fallback: Any = "",
) -> str:
    """Resolve the clean base creator name (without @ or Gaming/Vlogs/Live suffixes)."""
    if isinstance(metadata, Mapping):
        meta_cid = str(metadata.get("channel_id") or "").strip().lower()
        meta_cname = clean_creator_name(metadata.get("channel_name") or metadata.get("channel"))
        if channels:
            for ch in channels:
                ch_id = str(getattr(ch, "channel_id", "") or "").strip().lower()
                ch_name = clean_creator_name(getattr(ch, "name", ""))
                ch_handle = str(getattr(ch, "handle", "") or "").strip()
                if (meta_cid and ch_id and meta_cid == ch_id) or (
                    meta_cname and ch_name and meta_cname.lower() == ch_name.lower()
                ):
                    raw_choice = ch_name or ch_handle
                    stripped = strip_creator_name_suffixes(raw_choice)
                    if stripped:
                        return stripped

        for key in ("channel_name", "channel", "uploader", "creator", "creator_handle", "channel_handle", "handle"):
            raw_val = metadata.get(key)
            if raw_val:
                cand = clean_creator_name(raw_val)
                if cand:
                    stripped = strip_creator_name_suffixes(cand)
                    if stripped:
                        return stripped

        uid = str(metadata.get("uploader_id") or "").strip()
        if uid.startswith("@"):
            cand = clean_creator_name(uid)
            if cand:
                stripped = strip_creator_name_suffixes(cand)
                if stripped:
                    return stripped

    name_cand = resolve_creator_name(metadata, fallback=fallback)
    if name_cand:
        stripped = strip_creator_name_suffixes(name_cand)
        if stripped:
            return stripped

    return "Creator"


def resolve_creator_handle(
    metadata: Mapping[str, Any] | None,
    *,
    channels: Any = None,
    fallback: Any = "",
) -> str:
    """Resolve an @handle for the clip's source creator using channels config and metadata."""
    def _format_handle(raw: str) -> str:
        clean = " ".join(str(raw).split()).strip()
        if not clean:
            return ""
        body = clean[1:].strip() if clean.startswith("@") else clean
        compact = "".join(body.split())
        return f"@{compact}" if compact else ""

    if isinstance(metadata, Mapping):
        for key in ("creator_handle", "channel_handle", "handle"):
            raw_val = metadata.get(key)
            if raw_val:
                cand = clean_creator_name(raw_val)
                if cand:
                    return _format_handle(cand)

        meta_cid = str(metadata.get("channel_id") or "").strip().lower()
        meta_cname = clean_creator_name(metadata.get("channel_name") or metadata.get("channel"))
        if channels:
            for ch in channels:
                ch_id = str(getattr(ch, "channel_id", "") or "").strip().lower()
                ch_name = clean_creator_name(getattr(ch, "name", ""))
                ch_handle = str(getattr(ch, "handle", "") or "").strip()
                if (meta_cid and ch_id and meta_cid == ch_id) or (
                    meta_cname and ch_name and meta_cname.lower() == ch_name.lower()
                ):
                    if ch_handle:
                        formatted = _format_handle(ch_handle)
                        if formatted:
                            return formatted
                    if ch_name:
                        return _format_handle(ch_name)

        uid = str(metadata.get("uploader_id") or "").strip()
        if uid.startswith("@"):
            cand = clean_creator_name(uid)
            if cand:
                return _format_handle(cand)

    name_cand = resolve_creator_name(metadata, fallback=fallback)
    if name_cand:
        return _format_handle(name_cand)

    if channels:
        for ch in channels:
            if not getattr(ch, "enabled", True):
                continue
            ch_handle = str(getattr(ch, "handle", "") or "").strip()
            if ch_handle:
                formatted = _format_handle(ch_handle)
                if formatted:
                    return formatted
            ch_name = clean_creator_name(getattr(ch, "name", ""))
            if ch_name:
                return _format_handle(ch_name)

    return "@Creator"


def escape_ffmpeg_drawtext(text: str) -> str:
    """Escape special characters (\\\\, :, ', %, [, ], ;, ,) for FFmpeg drawtext filter."""
    clean = " ".join(str(text or "").replace("\r", " ").replace("\n", " ").split()).strip()
    clean = clean.replace("\\", r"\\")
    clean = clean.replace(":", r"\:")
    clean = clean.replace("'", r"\'")
    clean = clean.replace("%", r"\%")
    clean = clean.replace("[", r"\[")
    clean = clean.replace("]", r"\]")
    clean = clean.replace(";", r"\;")
    clean = clean.replace(",", r"\,")
    return clean


def escape_ffmpeg_drawtext_literal(text: str) -> str:
    """Escape text for FFmpeg drawtext with expansion=none inside single-quoted text='...'."""
    clean = " ".join(str(text or "").replace("\r", " ").replace("\n", " ").split()).strip()
    clean = clean.replace("\\", r"\\")
    clean = clean.replace(":", r"\:")
    clean = clean.replace("'", r"'\''")
    clean = clean.replace("[", r"\[")
    clean = clean.replace("]", r"\]")
    clean = clean.replace(";", r"\;")
    clean = clean.replace(",", r"\,")
    return clean


def _font_cmap_codepoints(font_path: Path | None) -> set[int] | None:
    if font_path is None or not font_path.is_file():
        return None
    try:
        tt = TTFont(str(font_path), fontNumber=0)
        cmap = tt.getBestCmap()
        if cmap:
            return set(cmap.keys())
    except Exception:
        return None
    return None


def sanitize_render_text(text: str, font_path: Path | None = None) -> str:
    """Strip control chars and unsupported glyph codepoints so PIL never draws empty tofu boxes."""
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKC", str(text))
    # Strip control characters and variation selectors
    filtered_chars: list[str] = []
    supported_cps = _font_cmap_codepoints(font_path)
    for ch in normalized:
        cat = unicodedata.category(ch)
        if cat.startswith("C"):
            continue
        cp = ord(ch)
        if ch.isspace():
            filtered_chars.append(" ")
            continue
        if supported_cps is not None and cp not in supported_cps:
            # Skip emoji/symbol codepoints missing from the chosen TTF cmap
            continue
        if supported_cps is None and cp > 0xFFFF:
            continue
        filtered_chars.append(ch)
    return " ".join("".join(filtered_chars).split()).strip()


def _load_pil_font_with_path(
    size: int,
    font_path: Path | None = None,
) -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, Path | None]:
    candidates: list[Path] = []
    if font_path is not None and font_path.is_file():
        candidates.append(font_path)
    candidates.extend(
        [
            Path(r"C:\Windows\Fonts\segoeuib.ttf"),
            Path(r"C:\Windows\Fonts\arialbd.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ]
    )
    for cand in candidates:
        if cand.is_file():
            try:
                return ImageFont.truetype(str(cand), size=size), cand
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=size), None
    except TypeError:
        return ImageFont.load_default(), None


def _load_pil_font(size: int, font_path: Path | None = None) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    font, _ = _load_pil_font_with_path(size=size, font_path=font_path)
    return font


def _apply_logo_shape(
    img: Image.Image,
    shape: str = "rounded",
    target_size: int | None = None,
) -> Image.Image:
    """Resize an RGBA logo and apply crisp anti-aliased shape masking."""
    shape_norm = str(shape or "rounded").strip().lower()
    if shape_norm not in SUPPORTED_LOGO_SHAPES:
        shape_norm = "rounded"

    if img.width <= 0 or img.height <= 0:
        return img.convert("RGBA")

    rgba = img.convert("RGBA")
    safe_target: int | None = None
    if target_size is not None:
        try:
            t_float = float(target_size)
            if math.isfinite(t_float) and t_float > 0:
                safe_target = max(1, min(MAX_LOGO_TARGET_SIZE, int(round(t_float))))
        except (TypeError, ValueError):
            safe_target = None

    if safe_target is not None:
        if shape_norm == "circle":
            rgba = ImageOps.fit(
                rgba,
                (safe_target, safe_target),
                method=Image.Resampling.LANCZOS,
            )
        else:
            aspect = rgba.width / float(max(1, rgba.height))
            if aspect > 2.2:
                new_w = max(1, int(round(safe_target * 2.2)))
                new_h = max(1, int(round(new_w / aspect)))
            else:
                new_h = safe_target
                new_w = max(1, int(round(safe_target * aspect)))
            rgba = rgba.resize((new_w, new_h), Image.Resampling.LANCZOS)
    elif shape_norm == "circle" and rgba.width != rgba.height:
        side = max(1, min(rgba.width, rgba.height))
        rgba = ImageOps.fit(rgba, (side, side), method=Image.Resampling.LANCZOS)

    if shape_norm == "original":
        return rgba

    w, h = rgba.size
    if w <= 0 or h <= 0:
        return rgba
    ss = 4 if max(w, h) <= 512 else (2 if max(w, h) <= 1024 else 1)
    mask = Image.new("L", (w * ss, h * ss), 0)
    mdraw = ImageDraw.Draw(mask)
    if shape_norm == "circle":
        mdraw.ellipse((0, 0, w * ss - 1, h * ss - 1), fill=255)
    else:
        rad = max(2, int(round(min(w, h) * 0.22 * ss)))
        mdraw.rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=rad, fill=255)

    aa_mask = mask.resize((w, h), Image.Resampling.LANCZOS) if ss > 1 else mask
    merged_alpha = ImageChops.multiply(rgba.getchannel("A"), aa_mask)
    out = rgba.copy()
    out.putalpha(merged_alpha)
    return out


def _open_safe_logo_image(source: io.BytesIO | Path) -> Image.Image:
    with Image.open(source) as opened:
        w, h = opened.size
        if w <= 0 or h <= 0:
            raise ValueError(f"Logo image has invalid dimensions: {w}x{h}")
        if w > MAX_LOGO_SOURCE_DIMENSION or h > MAX_LOGO_SOURCE_DIMENSION or (w * h) > (MAX_LOGO_SOURCE_DIMENSION ** 2):
            raise ValueError(f"Logo image dimensions {w}x{h} exceed safety limit")
        opened.load()
        return opened.convert("RGBA")


def load_brand_logo_image(
    branding_cfg: BrandingConfig | Mapping[str, Any] | None,
    *,
    size: int | None = None,
) -> Image.Image | None:
    """Safely load a brand logo from base64 data URL or local path, returning RGBA Image or None."""
    if branding_cfg is None:
        return None
    if isinstance(branding_cfg, Mapping):
        data_url = str(branding_cfg.get("logo_data_url") or "").strip()
        logo_path_raw = str(branding_cfg.get("logo_path") or "").strip()
        logo_shape = str(branding_cfg.get("logo_shape") or "rounded").strip().lower()
    else:
        data_url = str(getattr(branding_cfg, "logo_data_url", "") or "").strip()
        logo_path_raw = str(getattr(branding_cfg, "logo_path", "") or "").strip()
        logo_shape = str(getattr(branding_cfg, "logo_shape", "rounded") or "rounded").strip().lower()

    loaded: Image.Image | None = None
    if data_url:
        try:
            if len(data_url) > MAX_LOGO_DATA_URL_CHARS:
                raise ValueError("logo_data_url exceeds maximum allowed length")
            match = _LOGO_DATA_URL_RE.match(data_url)
            if not match:
                raise ValueError("logo_data_url must be a valid base64 PNG/JPEG/WebP data URL")
            b64_payload = re.sub(r"\s+", "", match.group(2))
            raw_bytes = base64.b64decode(b64_payload, validate=True)
            if not raw_bytes or len(raw_bytes) > MAX_LOGO_DECODED_BYTES:
                raise ValueError("Decoded logo image exceeds 2 MB size limit")
            loaded = _open_safe_logo_image(io.BytesIO(raw_bytes))
        except (
            ValueError,
            binascii.Error,
            OSError,
            EOFError,
            MemoryError,
            zlib.error,
            Image.DecompressionBombError,
            ArithmeticError,
        ) as exc:
            logger.warning("Ignoring invalid branding.logo_data_url (%s); falling back.", exc)
            loaded = None

    if loaded is None and logo_path_raw:
        try:
            cand = Path(logo_path_raw)
            if not cand.is_file() and not cand.is_absolute():
                alt = PROJECT_ROOT / cand
                if alt.is_file():
                    cand = alt
            if not cand.is_file():
                raise FileNotFoundError(f"Logo file not found: {logo_path_raw}")
            if cand.stat().st_size > MAX_LOGO_FILE_BYTES:
                raise ValueError(f"Logo file exceeds {MAX_LOGO_FILE_BYTES} bytes limit")
            loaded = _open_safe_logo_image(cand)
        except (
            ValueError,
            OSError,
            EOFError,
            MemoryError,
            zlib.error,
            Image.DecompressionBombError,
            ArithmeticError,
        ) as exc:
            logger.warning("Ignoring invalid branding.logo_path (%s); falling back.", exc)
            loaded = None

    if loaded is None:
        return None

    return _apply_logo_shape(loaded, shape=logo_shape, target_size=size)


def create_watermark_png(
    brand_text: str,
    out_path: Path,
    opacity: float = 0.78,
    font_path: Path | None = None,
    branding_cfg: BrandingConfig | None = None,
    logo_image: Image.Image | None = None,
    bg_opacity: float | None = None,
) -> tuple[Path, int, int]:
    """Generate a high-contrast ClipForge watermark pill PNG with drop shadow for bright scenes."""
    font, resolved_font_path = _load_pil_font_with_path(size=32, font_path=font_path)
    raw_label = (brand_text or "ClipForge").strip() or "ClipForge"
    label = sanitize_render_text(raw_label, font_path=resolved_font_path) or "ClipForge"

    resolved_logo: Image.Image | None = None
    if branding_cfg is None or getattr(branding_cfg, "show_logo_in_watermark", True):
        if logo_image is not None:
            logo_size = (
                max(14, min(96, int(getattr(branding_cfg, "logo_size", 28) or 28)))
                if branding_cfg is not None
                else max(14, min(96, logo_image.height))
            )
            shape = getattr(branding_cfg, "logo_shape", "original") if branding_cfg else "original"
            resolved_logo = _apply_logo_shape(logo_image, shape=shape, target_size=logo_size)
        elif branding_cfg is not None:
            logo_size = max(14, min(96, int(getattr(branding_cfg, "logo_size", 28) or 28)))
            resolved_logo = load_brand_logo_image(branding_cfg, size=logo_size)

    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    d = ImageDraw.Draw(dummy)
    bbox = d.textbbox((0, 0), label, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    pad_x = 22
    pad_y = 14
    icon_w = resolved_logo.width if resolved_logo is not None else 24
    icon_h = resolved_logo.height if resolved_logo is not None else 24
    gap = 12
    shadow_pad = 6
    pill_w = pad_x * 2 + icon_w + gap + text_w
    pill_h = max(56, text_h + pad_y * 2, icon_h + 16)

    w = pill_w + shadow_pad * 2
    h = pill_h + shadow_pad * 2
    # Force even dimensions
    w += w % 2
    h += h % 2

    raw_op = float(opacity) if isinstance(opacity, (int, float)) and math.isfinite(float(opacity)) else 0.78
    alpha_scale = max(0.15, min(1.0, raw_op))
    raw_bg_op = (
        bg_opacity
        if bg_opacity is not None
        else (getattr(branding_cfg, "watermark_bg_opacity", 0.78) if branding_cfg is not None else 0.78)
    )
    bg_scale = (
        max(0.0, min(1.0, float(raw_bg_op)))
        if isinstance(raw_bg_op, (int, float)) and math.isfinite(float(raw_bg_op))
        else 0.78
    )
    fg_alpha = max(215, int(round(255 * alpha_scale))) if alpha_scale >= 0.5 else int(round(255 * alpha_scale))
    pill_bg_alpha = int(round(255 * bg_scale * alpha_scale))
    outline_alpha = int(round(235 * bg_scale * alpha_scale))
    shadow_alpha = int(round(175 * bg_scale * alpha_scale))

    if bg_scale > 0.0:
        # Soft outer drop-shadow halo so pill separates cleanly from bright/white backgrounds
        shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        s_draw = ImageDraw.Draw(shadow_layer)
        s_draw.rounded_rectangle(
            (shadow_pad, shadow_pad + 2, shadow_pad + pill_w - 1, shadow_pad + pill_h + 1),
            radius=pill_h // 2,
            fill=(0, 0, 0, shadow_alpha),
        )
        img = shadow_layer.filter(ImageFilter.GaussianBlur(radius=3.0))
        draw = ImageDraw.Draw(img)

        draw.rounded_rectangle(
            (shadow_pad, shadow_pad, shadow_pad + pill_w - 1, shadow_pad + pill_h - 1),
            radius=pill_h // 2,
            fill=(10, 14, 24, pill_bg_alpha),
            outline=(255, 210, 64, outline_alpha),
            width=2,
        )
    else:
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

    if resolved_logo is not None:
        logo_layer = resolved_logo.copy()
        if fg_alpha < 255:
            alpha_ch = logo_layer.getchannel("A").point(lambda a: int(round(a * (fg_alpha / 255.0))))
            logo_layer.putalpha(alpha_ch)
        lx = shadow_pad + pad_x
        ly = shadow_pad + (pill_h - logo_layer.height) // 2
        img.alpha_composite(logo_layer, dest=(lx, ly))
    else:
        # Forge diamond mark on the left
        cx = shadow_pad + pad_x + icon_w // 2
        cy = shadow_pad + pill_h // 2
        r = 10
        draw.polygon(
            [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)],
            fill=(255, 196, 36, fg_alpha),
        )

    text_x = shadow_pad + pad_x + icon_w + gap - bbox[0]
    text_y = shadow_pad + (pill_h - text_h) // 2 - bbox[1]
    # Subtle dark text drop shadow + crisp white foreground
    draw.text((text_x + 1, text_y + 2), label, font=font, fill=(0, 0, 0, int(round(220 * alpha_scale))))
    draw.text((text_x, text_y), label, font=font, fill=(255, 255, 255, fg_alpha))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path, w, h


def resolve_watermark_xy(
    canvas_w: int,
    canvas_h: int,
    badge_w: int,
    badge_h: int,
    position: str,
    avoid_corner: str | None = None,
    margin_x: int = 36,
    margin_y: int = 72,
    x_percent: float | None = None,
    y_percent: float | None = None,
) -> tuple[int, int] | None:
    """Resolve watermark (x, y) placement, avoiding collision with a PiP facecam corner."""
    pos = position.strip().lower().replace("-", "_")
    if pos in {"none", "off", "disabled"}:
        return None

    if pos == "custom":
        # Center badge on user-chosen (x_percent, y_percent) matching web preview translate(-50%, -50%)
        raw_xp = 14.0 if x_percent is None else float(x_percent)
        raw_yp = 8.0 if y_percent is None else float(y_percent)
        xp = max(0.0, min(100.0, raw_xp if math.isfinite(raw_xp) else 14.0))
        yp = max(0.0, min(100.0, raw_yp if math.isfinite(raw_yp) else 8.0))
        cx = (xp / 100.0) * canvas_w
        cy = (yp / 100.0) * canvas_h
        max_x = max(0, canvas_w - badge_w)
        max_y = max(0, canvas_h - badge_h)
        x = max(0, min(max_x, int(round(cx - badge_w / 2.0))))
        y = max(0, min(max_y, int(round(cy - badge_h / 2.0))))
        return x, y

    if avoid_corner and pos == avoid_corner:
        flip = {
            "top_right": "top_left",
            "top_left": "top_right",
            "bottom_right": "bottom_left",
            "bottom_left": "bottom_right",
        }
        pos = flip.get(pos, pos)

    if pos == "top_right":
        return max(0, canvas_w - badge_w - margin_x), margin_y
    if pos == "bottom_left":
        return margin_x, max(0, canvas_h - badge_h - margin_y)
    if pos == "bottom_right":
        return max(0, canvas_w - badge_w - margin_x), max(0, canvas_h - badge_h - margin_y)
    return margin_x, margin_y


def create_end_card_png(
    branding_cfg: BrandingConfig,
    out_path: Path,
    width: int = 1080,
    height: int = 1920,
    channel_name: str = "",
    font_path: Path | None = None,
) -> Path:
    """Create a sleek 9:16 ClipForge end highlight card PNG."""
    img = Image.new("RGBA", (width, height), (10, 14, 24, 255))
    draw = ImageDraw.Draw(img)

    # Subtle vertical gradient
    for y in range(0, height, 4):
        t = y / float(max(1, height))
        r = int(10 + 14 * t)
        g = int(14 + 18 * t)
        b = int(24 + 30 * t)
        draw.rectangle((0, y, width, min(height, y + 4)), fill=(r, g, b, 255))

    # Central accent glow band
    cx, cy = width // 2, height // 2
    end_logo: Image.Image | None = None
    if getattr(branding_cfg, "show_logo_in_end_card", True):
        base_logo_size = max(14, min(96, int(getattr(branding_cfg, "logo_size", 28) or 28)))
        scale_h = max(0.3, height / 1920.0)
        card_logo_size = max(48, min(200, int(round(base_logo_size * 4.2 * scale_h))))
        end_logo = load_brand_logo_image(branding_cfg, size=card_logo_size)

    card_half_w = min(340, max(160, int(width * 0.34)))
    card_top_pad = 290 if end_logo is not None else 230
    draw.rounded_rectangle(
        (cx - card_half_w, cy - card_top_pad, cx + card_half_w, cy + 230),
        radius=42,
        fill=(18, 24, 40, 235),
        outline=(255, 200, 48, 210),
        width=4,
    )

    if end_logo is not None:
        lx = cx - end_logo.width // 2
        ly = (cy - 165) - end_logo.height // 2
        img.alpha_composite(end_logo, dest=(lx, max(16, ly)))
    else:
        # Forge diamond emblem above title
        dr = 28
        dy = cy - 120
        draw.polygon(
            [(cx, dy - dr), (cx + dr, dy), (cx, dy + dr), (cx - dr, dy)],
            fill=(255, 196, 36, 255),
        )

    title_font, title_font_path = _load_pil_font_with_path(size=92, font_path=font_path)
    sub_font, sub_font_path = _load_pil_font_with_path(size=40, font_path=font_path)
    tag_font, tag_font_path = _load_pil_font_with_path(size=30, font_path=font_path)

    brand_raw = (branding_cfg.brand_text or "ClipForge").strip() or "ClipForge"
    brand = sanitize_render_text(brand_raw, font_path=title_font_path) or "ClipForge"
    tb = draw.textbbox((0, 0), brand, font=title_font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    draw.text((cx - tw // 2 - tb[0], cy - 45 - th // 2 - tb[1]), brand, font=title_font, fill=(255, 255, 255, 255))

    # Accent divider
    draw.rounded_rectangle((cx - 120, cy + 32, cx + 120, cy + 40), radius=4, fill=(255, 196, 36, 255))

    sub_raw = (branding_cfg.end_card_subtitle or "Subscribe & Follow").strip() or "Subscribe & Follow"
    subtitle = sanitize_render_text(sub_raw, font_path=sub_font_path) or "Subscribe & Follow"
    sb = draw.textbbox((0, 0), subtitle, font=sub_font)
    sw = sb[2] - sb[0]
    draw.text((cx - sw // 2 - sb[0], cy + 72 - sb[1]), subtitle, font=sub_font, fill=(220, 228, 242, 255))

    clean_creator = clean_creator_name(channel_name)
    if clean_creator:
        safe_creator = sanitize_render_text(clean_creator, font_path=tag_font_path)
        if safe_creator:
            credit = f"Featured Creator: {safe_creator}"
            cb = draw.textbbox((0, 0), credit, font=tag_font)
            cw = cb[2] - cb[0]
            draw.text((cx - cw // 2 - cb[0], cy + 148 - cb[1]), credit, font=tag_font, fill=(160, 174, 200, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, format="PNG")
    return out_path
