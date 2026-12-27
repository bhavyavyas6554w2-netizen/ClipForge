"""Phase 3 Step 9: ClipForge watermark badge and end-card branding overlays."""

from __future__ import annotations

import logging
import unicodedata
from pathlib import Path
from typing import Any, Mapping

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from clipforge.config import BrandingConfig

logger = logging.getLogger(__name__)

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


def create_watermark_png(
    brand_text: str,
    out_path: Path,
    opacity: float = 0.78,
    font_path: Path | None = None,
) -> tuple[Path, int, int]:
    """Generate a high-contrast ClipForge watermark pill PNG with drop shadow for bright scenes."""
    font, resolved_font_path = _load_pil_font_with_path(size=32, font_path=font_path)
    raw_label = (brand_text or "ClipForge").strip() or "ClipForge"
    label = sanitize_render_text(raw_label, font_path=resolved_font_path) or "ClipForge"

    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    d = ImageDraw.Draw(dummy)
    bbox = d.textbbox((0, 0), label, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    pad_x = 22
    pad_y = 14
    icon_w = 24
    gap = 12
    shadow_pad = 6
    pill_w = pad_x * 2 + icon_w + gap + text_w
    pill_h = max(56, text_h + pad_y * 2)

    w = pill_w + shadow_pad * 2
    h = pill_h + shadow_pad * 2
    # Force even dimensions
    w += w % 2
    h += h % 2

    alpha_scale = max(0.15, min(1.0, float(opacity)))
    # Ensure reliable dark contrast backing even over bright/white gameplay frames
    bg_alpha = max(185, int(round(228 * alpha_scale))) if alpha_scale >= 0.5 else int(round(228 * alpha_scale))
    fg_alpha = max(215, int(round(255 * alpha_scale))) if alpha_scale >= 0.5 else int(round(255 * alpha_scale))
    outline_alpha = max(195, int(round(235 * alpha_scale))) if alpha_scale >= 0.5 else int(round(235 * alpha_scale))

    # Soft outer drop-shadow halo so pill separates cleanly from bright/white backgrounds
    shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    s_draw = ImageDraw.Draw(shadow_layer)
    s_draw.rounded_rectangle(
        (shadow_pad, shadow_pad + 2, shadow_pad + pill_w - 1, shadow_pad + pill_h + 1),
        radius=pill_h // 2,
        fill=(0, 0, 0, int(round(175 * alpha_scale))),
    )
    img = shadow_layer.filter(ImageFilter.GaussianBlur(radius=3.0))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle(
        (shadow_pad, shadow_pad, shadow_pad + pill_w - 1, shadow_pad + pill_h - 1),
        radius=pill_h // 2,
        fill=(10, 14, 24, bg_alpha),
        outline=(255, 210, 64, outline_alpha),
        width=2,
    )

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
        xp = max(0.0, min(100.0, float(14.0 if x_percent is None else x_percent)))
        yp = max(0.0, min(100.0, float(8.0 if y_percent is None else y_percent)))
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
    draw.rounded_rectangle(
        (cx - 340, cy - 230, cx + 340, cy + 230),
        radius=42,
        fill=(18, 24, 40, 235),
        outline=(255, 200, 48, 210),
        width=4,
    )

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
