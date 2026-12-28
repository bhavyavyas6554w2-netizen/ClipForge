"""Phase 3 Step 8: 20-font preset registry and safe Google Fonts / system font resolver."""

from __future__ import annotations

import logging
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from urllib.parse import urlsplit

import requests

from clipforge.security import validate_http_url
from fontTools.ttLib import TTFont

logger = logging.getLogger(__name__)

VALID_TTF_MAGICS = (b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf")

WEIGHT_TO_NUMERIC: dict[str, int] = {
    "regular": 400,
    "normal": 400,
    "400": 400,
    "medium": 500,
    "500": 500,
    "bold": 700,
    "semibold": 700,
    "extrabold": 800,
    "700": 700,
}


@dataclass(frozen=True)
class FontSpec:
    """Definition for one of ClipForge's 20 subtitle font presets."""

    preset_name: str
    slug: str
    google_family: str | None
    fallback_google_family: str
    supported_weights: tuple[int, ...] = (400, 500, 700)
    system_filenames: tuple[str, ...] = ()
    default_ass_name: str = "Arial"


FONT_PRESETS: tuple[FontSpec, ...] = (
    FontSpec(
        preset_name="Montserrat Captions",
        slug="montserrat",
        google_family="Montserrat",
        fallback_google_family="Montserrat",
        supported_weights=(400, 500, 700, 800),
        default_ass_name="Montserrat",
    ),
    FontSpec(
        preset_name="The Bold Font Captions",
        slug="the_bold_font",
        google_family=None,
        fallback_google_family="Archivo Black",
        supported_weights=(400,),
        system_filenames=("THEBOLDFONT.ttf", "TheBoldFont.ttf", "The Bold Font.ttf"),
        default_ass_name="Archivo Black",
    ),
    FontSpec(
        preset_name="Komika Axis",
        slug="komika_axis",
        google_family=None,
        fallback_google_family="Bangers",
        supported_weights=(400,),
        system_filenames=("KOMIKAX_.ttf", "KomikaAxis.ttf", "Komika Axis.ttf"),
        default_ass_name="Bangers",
    ),
    FontSpec(
        preset_name="Anton",
        slug="anton",
        google_family="Anton",
        fallback_google_family="Anton",
        supported_weights=(400,),
        default_ass_name="Anton",
    ),
    FontSpec(
        preset_name="Bebas Neue",
        slug="bebas_neue",
        google_family="Bebas Neue",
        fallback_google_family="Bebas Neue",
        supported_weights=(400,),
        default_ass_name="Bebas Neue",
    ),
    FontSpec(
        preset_name="Oswald",
        slug="oswald",
        google_family="Oswald",
        fallback_google_family="Oswald",
        supported_weights=(400, 500, 700),
        default_ass_name="Oswald",
    ),
    FontSpec(
        preset_name="Barlow Condensed",
        slug="barlow_condensed",
        google_family="Barlow Condensed",
        fallback_google_family="Barlow Condensed",
        supported_weights=(400, 500, 700),
        default_ass_name="Barlow Condensed",
    ),
    FontSpec(
        preset_name="Inter",
        slug="inter",
        google_family="Inter",
        fallback_google_family="Inter",
        supported_weights=(400, 500, 700),
        default_ass_name="Inter",
    ),
    FontSpec(
        preset_name="Poppins",
        slug="poppins",
        google_family="Poppins",
        fallback_google_family="Poppins",
        supported_weights=(400, 500, 700),
        default_ass_name="Poppins",
    ),
    FontSpec(
        preset_name="Roboto",
        slug="roboto",
        google_family="Roboto",
        fallback_google_family="Roboto",
        supported_weights=(400, 500, 700),
        default_ass_name="Roboto",
    ),
    FontSpec(
        preset_name="Plus Jakarta Sans",
        slug="plus_jakarta_sans",
        google_family="Plus Jakarta Sans",
        fallback_google_family="Plus Jakarta Sans",
        supported_weights=(400, 500, 700),
        default_ass_name="Plus Jakarta Sans",
    ),
    FontSpec(
        preset_name="DM Sans",
        slug="dm_sans",
        google_family="DM Sans",
        fallback_google_family="DM Sans",
        supported_weights=(400, 500, 700),
        default_ass_name="DM Sans",
    ),
    FontSpec(
        preset_name="Helvetica Neue",
        slug="helvetica_neue",
        google_family=None,
        fallback_google_family="Inter",
        supported_weights=(400, 500, 700),
        system_filenames=("HelveticaNeue.ttf", "HelveticaNeue.ttc", "arialbd.ttf", "arial.ttf"),
        default_ass_name="Arial",
    ),
    FontSpec(
        preset_name="Rubik",
        slug="rubik",
        google_family="Rubik",
        fallback_google_family="Rubik",
        supported_weights=(400, 500, 700),
        default_ass_name="Rubik",
    ),
    FontSpec(
        preset_name="Bangers",
        slug="bangers",
        google_family="Bangers",
        fallback_google_family="Bangers",
        supported_weights=(400,),
        default_ass_name="Bangers",
    ),
    FontSpec(
        preset_name="Impact",
        slug="impact",
        google_family=None,
        fallback_google_family="Anton",
        supported_weights=(400,),
        system_filenames=("impact.ttf", "Impact.ttf"),
        default_ass_name="Impact",
    ),
    FontSpec(
        preset_name="Fredoka",
        slug="fredoka",
        google_family="Fredoka",
        fallback_google_family="Fredoka",
        supported_weights=(400, 500, 700),
        default_ass_name="Fredoka",
    ),
    FontSpec(
        preset_name="Playfair Display",
        slug="playfair_display",
        google_family="Playfair Display",
        fallback_google_family="Playfair Display",
        supported_weights=(400, 500, 700),
        default_ass_name="Playfair Display",
    ),
    FontSpec(
        preset_name="Courier Prime",
        slug="courier_prime",
        google_family="Courier Prime",
        fallback_google_family="Courier Prime",
        supported_weights=(400, 700),
        default_ass_name="Courier Prime",
    ),
    FontSpec(
        preset_name="Cinzel",
        slug="cinzel",
        google_family="Cinzel",
        fallback_google_family="Cinzel",
        supported_weights=(400, 500, 700),
        default_ass_name="Cinzel",
    ),
)

FONT_PRESET_MAP: dict[str, FontSpec] = {spec.preset_name.lower(): spec for spec in FONT_PRESETS}
SUPPORTED_FONT_NAMES: tuple[str, ...] = tuple(spec.preset_name for spec in FONT_PRESETS)


@dataclass(frozen=True)
class ResolvedFont:
    """Resolved font asset ready for libass / FFmpeg subtitles."""

    preset_name: str
    ass_font_name: str
    font_path: Path | None
    fonts_dir: Path
    weight: str
    source: str  # "cached" | "system" | "google_fonts" | "fallback"


def get_font_spec(font_name: str) -> FontSpec:
    """Look up a FontSpec by preset name (case-insensitive) or slug."""
    needle = font_name.strip().lower()
    if needle in FONT_PRESET_MAP:
        return FONT_PRESET_MAP[needle]
    slug_needle = re.sub(r"[^a-z0-9]+", "_", needle).strip("_")
    for spec in FONT_PRESETS:
        if spec.slug == slug_needle or spec.default_ass_name.lower() == needle:
            return spec
    raise ValueError(
        f"Unknown subtitle font '{font_name}'. Choose from: {', '.join(SUPPORTED_FONT_NAMES)}"
    )


def normalize_weight(weight: str) -> tuple[str, int]:
    """Normalize weight name ('bold', 'medium', 'regular') to (label, numeric_weight)."""
    key = weight.strip().lower()
    if key not in WEIGHT_TO_NUMERIC:
        raise ValueError(f"Unsupported font weight '{weight}'. Expected regular, medium, or bold.")
    num = WEIGHT_TO_NUMERIC[key]
    label = "bold" if num >= 700 else "medium" if num >= 500 else "regular"
    return label, num


def is_valid_font_bytes(data: bytes) -> bool:
    """Verify bytes begin with a valid TTF/OTF/TTC header."""
    return len(data) > 1024 and data[:4] in VALID_TTF_MAGICS


def read_ttf_family_name(font_path: Path) -> str | None:
    """Extract the OpenType/TrueType family name that libass uses for font matching."""
    try:
        tt = TTFont(str(font_path), fontNumber=0)
        name_table = tt["name"]
        for name_id in (16, 1):
            for plat_id in (3, 1, 0):
                rec = name_table.getName(name_id, plat_id, 1 if plat_id == 3 else 0)
                if rec is None:
                    for nr in name_table.names:
                        if nr.nameID == name_id and nr.platformID == plat_id:
                            rec = nr
                            break
                if rec is not None:
                    decoded = rec.toUnicode().strip()
                    if decoded:
                        return decoded
    except Exception:
        return None
    return None


def _system_font_dirs() -> list[Path]:
    dirs: list[Path] = []
    if sys.platform.startswith("win"):
        win_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        local_fonts = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"
        dirs.extend([win_dir, local_fonts])
    elif sys.platform == "darwin":
        dirs.extend([Path("/Library/Fonts"), Path("/System/Library/Fonts"), Path.home() / "Library/Fonts"])
    else:
        dirs.extend([Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts"])
    return [d for d in dirs if d.is_dir()]


def _find_system_font(filenames: Iterable[str]) -> Path | None:
    names = list(filenames)
    if not names:
        return None
    lower_names = {n.lower(): n for n in names}
    for font_dir in _system_font_dirs():
        for candidate in names:
            direct = font_dir / candidate
            if direct.is_file():
                return direct
        for p in font_dir.rglob("*"):
            if p.is_file() and p.name.lower() in lower_names:
                return p
    return None


def _download_google_font_ttf(family: str, weight: int, dest_path: Path) -> Path | None:
    """Download a static TTF file from Google Fonts CSS2 API safely."""
    family_param = family.strip().replace(" ", "+")
    urls_to_try = [
        f"https://fonts.googleapis.com/css2?family={family_param}:wght@{weight}",
        f"https://fonts.googleapis.com/css2?family={family_param}",
    ]
    headers = {"User-Agent": "Wget/1.21.4"}

    for css_url in urls_to_try:
        try:
            css_resp = requests.get(css_url, headers=headers, timeout=15)
            if css_resp.status_code != 200:
                continue
            ttf_urls = re.findall(r"https://[^\s'\")]+\.(?:ttf|otf)", css_resp.text)
            if not ttf_urls:
                continue
            font_url = validate_http_url(
                ttf_urls[0],
                allow_localhost=False,
                allow_private_ips=False,
                require_https=True,
            )
            host = (urlsplit(font_url).hostname or "").lower()
            if host != "fonts.gstatic.com" and not host.endswith(".gstatic.com"):
                continue
            font_resp = requests.get(font_url, timeout=20)
            font_resp.raise_for_status()
            if not is_valid_font_bytes(font_resp.content):
                continue
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest_path.with_suffix(".ttf.tmp")
            tmp.write_bytes(font_resp.content)
            tmp.replace(dest_path)
            return dest_path
        except Exception as exc:
            logger.warning("Google Fonts fetch failed for %s (%s): %s", family, css_url, exc)
    return None


def resolve_font(
    font_name: str,
    weight: str = "bold",
    fonts_dir: Path | None = None,
    allow_download: bool = True,
) -> ResolvedFont:
    """Resolve one of the 20 subtitle fonts to a cached TTF/OTF and libass family name."""
    spec = get_font_spec(font_name)
    weight_label, requested_num = normalize_weight(weight)
    target_dir = Path(fonts_dir or Path("assets/fonts")).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    closest_num = min(spec.supported_weights, key=lambda w: abs(w - requested_num))

    # 1. Check user-supplied or previously cached font inside fonts_dir
    for custom_name in spec.system_filenames:
        local_custom = target_dir / custom_name
        if local_custom.is_file() and is_valid_font_bytes(local_custom.read_bytes()):
            fam = read_ttf_family_name(local_custom) or spec.default_ass_name
            return ResolvedFont(
                preset_name=spec.preset_name,
                ass_font_name=fam,
                font_path=local_custom,
                fonts_dir=target_dir,
                weight=weight_label,
                source="cached",
            )

    cached_path = target_dir / f"{spec.slug}-{closest_num}.ttf"
    if cached_path.is_file() and is_valid_font_bytes(cached_path.read_bytes()):
        fam = read_ttf_family_name(cached_path) or spec.default_ass_name
        return ResolvedFont(
            preset_name=spec.preset_name,
            ass_font_name=fam,
            font_path=cached_path,
            fonts_dir=target_dir,
            weight=weight_label,
            source="cached",
        )

    # 2. Check OS system fonts (e.g. Impact, Helvetica Neue / Arial)
    sys_match = _find_system_font(spec.system_filenames)
    if sys_match is not None:
        copied = target_dir / f"{spec.slug}-{closest_num}{sys_match.suffix.lower()}"
        try:
            shutil.copy2(sys_match, copied)
            fam = read_ttf_family_name(copied) or spec.default_ass_name
            return ResolvedFont(
                preset_name=spec.preset_name,
                ass_font_name=fam,
                font_path=copied,
                fonts_dir=target_dir,
                weight=weight_label,
                source="system",
            )
        except Exception:
            fam = read_ttf_family_name(sys_match) or spec.default_ass_name
            return ResolvedFont(
                preset_name=spec.preset_name,
                ass_font_name=fam,
                font_path=sys_match,
                fonts_dir=target_dir,
                weight=weight_label,
                source="system",
            )

    # 3. Download free Google Font (primary or safe Google Font equivalent)
    if allow_download:
        family_to_fetch = spec.google_family or spec.fallback_google_family
        downloaded = _download_google_font_ttf(family_to_fetch, closest_num, cached_path)
        if downloaded is not None:
            fam = read_ttf_family_name(downloaded) or family_to_fetch
            return ResolvedFont(
                preset_name=spec.preset_name,
                ass_font_name=fam,
                font_path=downloaded,
                fonts_dir=target_dir,
                weight=weight_label,
                source="google_fonts",
            )

    # 4. Offline safety fallback to system Arial / DejaVu Sans
    fallback_sys = _find_system_font(("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf"))
    fallback_name = "Arial"
    if fallback_sys is not None:
        fallback_name = read_ttf_family_name(fallback_sys) or "Arial"
    logger.warning(
        "Font '%s' could not be cached/downloaded; using fallback '%s'.",
        spec.preset_name,
        fallback_name,
    )
    return ResolvedFont(
        preset_name=spec.preset_name,
        ass_font_name=fallback_name,
        font_path=fallback_sys,
        fonts_dir=target_dir,
        weight=weight_label,
        source="fallback",
    )
