"""Phase 3 Step 9: ClipForge watermark badge and end-card branding overlays."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from clipforge.config import BrandingConfig


def _load_pil_font(size: int, font_path: Path | None = None) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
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
                return ImageFont.truetype(str(cand), size=size)
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def create_watermark_png(
    brand_text: str,
    out_path: Path,
    opacity: float = 0.78,
    font_path: Path | None = None,
) -> tuple[Path, int, int]:
    """Generate a crisp semi-transparent ClipForge watermark pill PNG."""
    label = (brand_text or "ClipForge").strip()
    font = _load_pil_font(size=32, font_path=font_path)
    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    d = ImageDraw.Draw(dummy)
    bbox = d.textbbox((0, 0), label, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    pad_x = 22
    pad_y = 14
    icon_w = 24
    gap = 12
    w = pad_x * 2 + icon_w + gap + text_w
    h = max(56, text_h + pad_y * 2)
    # Force even dimensions
    w += w % 2
    h += h % 2

    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    alpha_scale = max(0.15, min(1.0, float(opacity)))
    bg_alpha = int(round(170 * alpha_scale))
    fg_alpha = int(round(255 * alpha_scale))

    draw.rounded_rectangle(
        (0, 0, w - 1, h - 1),
        radius=h // 2,
        fill=(14, 18, 28, bg_alpha),
        outline=(255, 210, 64, int(round(210 * alpha_scale))),
        width=2,
    )

    # Forge diamond mark on the left
    cx = pad_x + icon_w // 2
    cy = h // 2
    r = 10
    draw.polygon(
        [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)],
        fill=(255, 196, 36, fg_alpha),
    )

    text_x = pad_x + icon_w + gap - bbox[0]
    text_y = (h - text_h) // 2 - bbox[1]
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

    title_font = _load_pil_font(size=92, font_path=font_path)
    sub_font = _load_pil_font(size=40, font_path=font_path)
    tag_font = _load_pil_font(size=30, font_path=font_path)

    brand = (branding_cfg.brand_text or "ClipForge").strip()
    tb = draw.textbbox((0, 0), brand, font=title_font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    draw.text((cx - tw // 2 - tb[0], cy - 45 - th // 2 - tb[1]), brand, font=title_font, fill=(255, 255, 255, 255))

    # Accent divider
    draw.rounded_rectangle((cx - 120, cy + 32, cx + 120, cy + 40), radius=4, fill=(255, 196, 36, 255))

    subtitle = (branding_cfg.end_card_subtitle or "Subscribe & Follow").strip()
    sb = draw.textbbox((0, 0), subtitle, font=sub_font)
    sw = sb[2] - sb[0]
    draw.text((cx - sw // 2 - sb[0], cy + 72 - sb[1]), subtitle, font=sub_font, fill=(220, 228, 242, 255))

    if channel_name.strip():
        credit = f"Featured Creator: {channel_name.strip()}"
        cb = draw.textbbox((0, 0), credit, font=tag_font)
        cw = cb[2] - cb[0]
        draw.text((cx - cw // 2 - cb[0], cy + 148 - cb[1]), credit, font=tag_font, fill=(160, 174, 200, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, format="PNG")
    return out_path
