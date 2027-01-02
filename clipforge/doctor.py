"""System Doctor diagnostic checks for local ClipForge installations."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

CheckStatus = Literal["PASS", "WARN", "FAIL"]
EnvState = Literal["SET", "MISSING"]

DEFAULT_REPO_ROOT = Path(__file__).resolve().parent.parent

# Fallback list used only when .env.example is absent; kept strictly to key names.
FALLBACK_ENV_KEYS: tuple[str, ...] = (
    "LLM_PROVIDER",
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "DEEPSEEK_API_KEY",
    "NVIDIA_API_KEY",
    "GROQ_API_KEY",
    "OPENROUTER_API_KEY",
    "MISTRAL_API_KEY",
    "XAI_API_KEY",
    "FREELLM_API_KEY",
    "GOOGLE_DRIVE_CREDENTIALS_FILE",
    "GOOGLE_TOKEN_FILE",
    "YOUTUBE_CLIENT_SECRETS_FILE",
    "YOUTUBE_TOKEN_FILE",
    "INSTAGRAM_ACCESS_TOKEN",
    "INSTAGRAM_IG_USER_ID",
    "FACEBOOK_ACCESS_TOKEN",
    "FACEBOOK_PAGE_ID",
    "CLIPFORGE_TIMEZONE",
    "GMAIL_ALERT_EMAIL",
    "GMAIL_APP_PASSWORD",
    "GMAIL_ALERT_TO",
)

AI_KEY_NAMES: tuple[str, ...] = (
    "LLM_API_KEY",
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "DEEPSEEK_API_KEY",
    "NVIDIA_API_KEY",
    "GROQ_API_KEY",
    "OPENROUTER_API_KEY",
    "MISTRAL_API_KEY",
    "XAI_API_KEY",
    "FREELLM_API_KEY",
)


@dataclass(frozen=True)
class DoctorCheck:
    """Single diagnostic check result (never contains secret values)."""

    name: str
    status: CheckStatus
    summary: str
    fix_hint: str = ""
    details: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class EnvVarStatus:
    """Presence status for an environment variable without exposing its value."""

    name: str
    status: EnvState


@dataclass(frozen=True)
class DoctorReport:
    """Aggregated System Doctor diagnostic report."""

    repo_root: str
    platform_name: str
    checks: list[DoctorCheck]
    env_vars: list[EnvVarStatus]
    nvenc_encoders: list[str]
    pass_count: int
    warn_count: int
    fail_count: int
    ok: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "repo_root": self.repo_root,
            "platform": self.platform_name,
            "ok": self.ok,
            "summary": {
                "pass": self.pass_count,
                "warn": self.warn_count,
                "fail": self.fail_count,
            },
            "checks": [asdict(c) for c in self.checks],
            "env_vars": [asdict(v) for v in self.env_vars],
            "nvenc_encoders": list(self.nvenc_encoders),
        }


def _parse_version_tuple(raw: str) -> tuple[int, ...] | None:
    cleaned = raw.strip().lstrip("vV")
    digits: list[int] = []
    for part in cleaned.split("."):
        num_str = ""
        for ch in part:
            if ch.isdigit():
                num_str += ch
            else:
                break
        if not num_str:
            break
        digits.append(int(num_str))
    return tuple(digits) if digits else None


def _run_probe(cmd: list[str], *, timeout: int = 8) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except Exception:
        return None


def _venv_python_path(repo_root: Path) -> Path:
    if os.name == "nt":
        win_py = repo_root / ".venv" / "Scripts" / "python.exe"
        if win_py.exists():
            return win_py
        posix_py = repo_root / ".venv" / "bin" / "python"
        if posix_py.exists():
            return posix_py
        return win_py
    posix_py = repo_root / ".venv" / "bin" / "python"
    if posix_py.exists():
        return posix_py
    return repo_root / ".venv" / "Scripts" / "python.exe"


_PLACEHOLDER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:your|paste|insert|replace|enter)[_-].*", re.IGNORECASE),
    re.compile(r"^<[^<>]+>$"),
    re.compile(r"^(?:changeme|placeholder|todo|tbd|none|null)$", re.IGNORECASE),
    re.compile(r"^[A-Za-z0-9_-]{1,12}\.\.\.$"),
    re.compile(r"^x{4,}(?:[\s_-]*x{4,})*$", re.IGNORECASE),
)


def _is_placeholder_env_value(raw_val: str) -> bool:
    val = raw_val.strip()
    if not val:
        return False
    return any(pat.match(val) for pat in _PLACEHOLDER_PATTERNS)


def _parse_env_key_states(env_path: Path) -> tuple[dict[str, bool], list[str]]:
    """Return ({KEY: has_real_value}, placeholder_keys) without storing or returning secret values."""
    presence: dict[str, bool] = {}
    placeholders: list[str] = []
    if not env_path.is_file():
        return presence, placeholders
    try:
        lines = env_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return presence, placeholders

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key_part, val_part = line.split("=", 1)
        key = key_part.strip()
        if not key or not key.replace("_", "").isalnum():
            continue
        cleaned_val = val_part.strip()
        if (
            len(cleaned_val) >= 2
            and cleaned_val[0] == cleaned_val[-1]
            and cleaned_val[0] in {'"', "'"}
        ):
            cleaned_val = cleaned_val[1:-1].strip()
        if _is_placeholder_env_value(cleaned_val):
            presence[key] = False
            if key not in placeholders:
                placeholders.append(key)
        else:
            presence[key] = bool(cleaned_val)
    return presence, placeholders


def _parse_env_key_presence(env_path: Path) -> dict[str, bool]:
    """Return {KEY: has_nonempty_value} without ever storing or returning secret values."""
    presence, _ = _parse_env_key_states(env_path)
    return presence


def _read_template_env_keys(example_path: Path) -> list[str]:
    """Extract ordered key names from .env.example (falling back to known keys)."""
    keys: list[str] = []
    if example_path.is_file():
        try:
            for raw_line in example_path.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith("#"):
                    candidate = line.lstrip("#").strip()
                    if "=" not in candidate:
                        continue
                    key_candidate = candidate.split("=", 1)[0].strip()
                    if key_candidate.isupper() and key_candidate.replace("_", "").isalnum():
                        if key_candidate not in keys:
                            keys.append(key_candidate)
                    continue
                if "=" in line:
                    key_candidate = line.split("=", 1)[0].strip()
                    if key_candidate and key_candidate.replace("_", "").isalnum():
                        if key_candidate not in keys:
                            keys.append(key_candidate)
        except OSError:
            pass
    if not keys:
        keys.extend(FALLBACK_ENV_KEYS)
    return keys


def _check_python_and_venv(repo_root: Path) -> list[DoctorCheck]:
    checks: list[DoctorCheck] = []

    py_ver = f"{sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}"
    if sys.version_info >= (3, 12):
        checks.append(
            DoctorCheck(
                name="Python Runtime",
                status="PASS",
                summary=f"Python {py_ver} active",
                details={"version": py_ver},
            )
        )
    else:
        checks.append(
            DoctorCheck(
                name="Python Runtime",
                status="FAIL",
                summary=f"Python {py_ver} detected (3.12+ required)",
                fix_hint="Install Python 3.12+ and recreate .venv.",
                details={"version": py_ver},
            )
        )

    venv_dir = repo_root / ".venv"
    venv_py = _venv_python_path(repo_root)
    if not venv_dir.is_dir() or not venv_py.is_file():
        checks.append(
            DoctorCheck(
                name="Virtual Environment (.venv)",
                status="FAIL",
                summary=".venv missing",
                fix_hint=(
                    "Run install.bat (Windows) or ./install.sh (macOS/Linux) to create .venv."
                ),
            )
        )
        return checks

    probe = _run_probe(
        [
            str(venv_py),
            "-c",
            (
                "import sys, importlib.util; "
                "mods=['clipforge','yt_dlp','dotenv','requests']; "
                "missing=[m for m in mods if importlib.util.find_spec(m) is None]; "
                "print(f'{sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}|{','.join(missing)}')"
            ),
        ],
        timeout=10,
    )
    if probe is None or probe.returncode != 0:
        checks.append(
            DoctorCheck(
                name="Virtual Environment (.venv)",
                status="FAIL",
                summary="Unable to execute .venv Python interpreter",
                fix_hint="Delete .venv and re-run install.bat / ./install.sh.",
            )
        )
        return checks

    out_line = (probe.stdout or "").strip().splitlines()[-1] if probe.stdout else ""
    venv_ver, _, missing_raw = out_line.partition("|")
    missing_mods = [m for m in missing_raw.split(",") if m]
    ver_tuple = _parse_version_tuple(venv_ver or "")
    if ver_tuple is None or ver_tuple < (3, 12):
        checks.append(
            DoctorCheck(
                name="Virtual Environment (.venv)",
                status="FAIL",
                summary=f".venv uses Python {venv_ver or 'unknown'} (3.12+ required)",
                fix_hint="Recreate .venv with Python 3.12 and re-run install.bat / ./install.sh.",
                details={"venv_version": venv_ver},
            )
        )
    elif missing_mods:
        checks.append(
            DoctorCheck(
                name="Virtual Environment (.venv)",
                status="FAIL",
                summary=f".venv Python {venv_ver} missing packages: {', '.join(missing_mods)}",
                fix_hint="Run: pip install -r requirements.txt && pip install -e .",
                details={"venv_version": venv_ver, "missing_packages": missing_mods},
            )
        )
    else:
        checks.append(
            DoctorCheck(
                name="Virtual Environment (.venv)",
                status="PASS",
                summary=f".venv ready (Python {venv_ver}, core packages installed)",
                details={"venv_version": venv_ver},
            )
        )

    return checks


def _check_ffmpeg() -> tuple[DoctorCheck, list[str]]:
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")

    if not ffmpeg_bin or not ffprobe_bin:
        missing = []
        if not ffmpeg_bin:
            missing.append("ffmpeg")
        if not ffprobe_bin:
            missing.append("ffprobe")
        if os.name == "nt":
            hint = "Install FFmpeg via: winget install -e --id Gyan.FFmpeg (then restart terminal)"
        elif sys.platform == "darwin":
            hint = "Install FFmpeg via: brew install ffmpeg"
        else:
            hint = "Install FFmpeg via your package manager (e.g. sudo apt install ffmpeg)"
        return (
            DoctorCheck(
                name="FFmpeg & ffprobe",
                status="FAIL",
                summary=f"Missing from PATH: {', '.join(missing)}",
                fix_hint=hint,
            ),
            [],
        )

    ver_res = _run_probe([ffmpeg_bin, "-version"], timeout=6)
    ver_line = ""
    if ver_res and ver_res.returncode == 0 and ver_res.stdout:
        ver_line = ver_res.stdout.splitlines()[0].strip()

    enc_res = _run_probe([ffmpeg_bin, "-hide_banner", "-encoders"], timeout=8)
    compiled_nvenc: list[str] = []
    if enc_res and enc_res.returncode == 0 and enc_res.stdout:
        for line in enc_res.stdout.splitlines():
            for enc in ("h264_nvenc", "hevc_nvenc", "av1_nvenc"):
                if f" {enc} " in line or line.strip().endswith(f" {enc}"):
                    if enc not in compiled_nvenc:
                        compiled_nvenc.append(enc)

    active_nvenc: list[str] = []
    if compiled_nvenc:
        hw_res = _run_probe(
            [
                ffmpeg_bin,
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=256x256:d=0.1",
                "-frames:v",
                "1",
                "-c:v",
                "h264_nvenc",
                "-f",
                "null",
                "-",
            ],
            timeout=6,
        )
        if hw_res and hw_res.returncode == 0:
            active_nvenc = compiled_nvenc

    if active_nvenc:
        summary = f"FFmpeg + ffprobe ready; NVIDIA NVENC hardware active ({', '.join(active_nvenc)})"
    elif compiled_nvenc:
        summary = "FFmpeg + ffprobe ready (CPU libx264; NVENC compiled but no active GPU encoder)"
    else:
        summary = "FFmpeg + ffprobe ready (CPU libx264)"

    return (
        DoctorCheck(
            name="FFmpeg & ffprobe",
            status="PASS",
            summary=summary,
            details={
                "version_line": ver_line,
                "compiled_nvenc": compiled_nvenc,
                "active_nvenc": active_nvenc,
            },
        ),
        active_nvenc,
    )


def _check_node_and_web(repo_root: Path) -> list[DoctorCheck]:
    checks: list[DoctorCheck] = []
    node_bin = shutil.which("node")
    npm_bin = shutil.which("npm")

    if not node_bin or not npm_bin:
        missing = []
        if not node_bin:
            missing.append("node")
        if not npm_bin:
            missing.append("npm")
        if os.name == "nt":
            hint = "Install Node.js LTS via: winget install -e --id OpenJS.NodeJS.LTS"
        elif sys.platform == "darwin":
            hint = "Install Node.js LTS via: brew install node"
        else:
            hint = "Install Node.js 20+ LTS via your package manager or https://nodejs.org/"
        checks.append(
            DoctorCheck(
                name="Node.js & npm",
                status="FAIL",
                summary=f"Missing from PATH: {', '.join(missing)}",
                fix_hint=hint,
            )
        )
    else:
        node_ver_res = _run_probe([node_bin, "--version"], timeout=6)
        npm_ver_res = _run_probe([npm_bin, "--version"], timeout=6)
        node_ver = (node_ver_res.stdout or "").strip() if node_ver_res else ""
        npm_ver = (npm_ver_res.stdout or "").strip() if npm_ver_res else ""
        parsed_node = _parse_version_tuple(node_ver)
        if parsed_node is not None and parsed_node[0] < 20:
            checks.append(
                DoctorCheck(
                    name="Node.js & npm",
                    status="WARN",
                    summary=f"Node {node_ver or 'unknown'} / npm {npm_ver or 'unknown'} (Node 20+ recommended)",
                    fix_hint="Upgrade to Node.js 20+ LTS for best Vite and yt-dlp compatibility.",
                    details={"node_version": node_ver, "npm_version": npm_ver},
                )
            )
        else:
            checks.append(
                DoctorCheck(
                    name="Node.js & npm",
                    status="PASS",
                    summary=f"Node {node_ver or 'ok'} / npm {npm_ver or 'ok'}",
                    details={"node_version": node_ver, "npm_version": npm_ver},
                )
            )

    web_dir = repo_root / "web"
    pkg_json = web_dir / "package.json"
    node_modules = web_dir / "node_modules"
    dist_index = web_dir / "dist" / "index.html"

    if not pkg_json.is_file():
        checks.append(
            DoctorCheck(
                name="Web Studio (web/)",
                status="FAIL",
                summary="web/package.json not found",
                fix_hint="Ensure you are running from the ClipForge repository root.",
            )
        )
        return checks

    if not node_modules.is_dir():
        checks.append(
            DoctorCheck(
                name="Web Studio Dependencies",
                status="FAIL",
                summary="web/node_modules missing",
                fix_hint="Run install.bat / ./install.sh or: cd web && npm install",
            )
        )
    else:
        checks.append(
            DoctorCheck(
                name="Web Studio Dependencies",
                status="PASS",
                summary="web/node_modules installed",
            )
        )

    if dist_index.is_file():
        checks.append(
            DoctorCheck(
                name="Web Studio Build",
                status="PASS",
                summary="web/dist production build present",
            )
        )
    else:
        checks.append(
            DoctorCheck(
                name="Web Studio Build",
                status="WARN",
                summary="web/dist not built yet (optional for local dev server)",
                fix_hint="Run 'cd web && npm run build' if you want a production static bundle.",
            )
        )

    return checks


def _resolve_repo_rel_path(repo_root: Path, raw_path: str) -> Path:
    p = Path(raw_path.strip())
    return p if p.is_absolute() else (repo_root / p)


def _check_assets(repo_root: Path, loaded_cfg: dict[str, object] | None) -> list[DoctorCheck]:
    checks: list[DoctorCheck] = []
    editor_raw = loaded_cfg.get("editor") if isinstance(loaded_cfg, dict) else {}
    editor_dict = editor_raw if isinstance(editor_raw, dict) else {}
    facecam_dict = editor_dict.get("facecam") if isinstance(editor_dict.get("facecam"), dict) else {}
    subs_dict = editor_dict.get("subtitles") if isinstance(editor_dict.get("subtitles"), dict) else {}
    music_dict = editor_dict.get("music") if isinstance(editor_dict.get("music"), dict) else {}

    # 1. BlazeFace model file
    raw_model = str(facecam_dict.get("model_path") or "").strip()
    model_path = (
        _resolve_repo_rel_path(repo_root, raw_model)
        if raw_model
        else repo_root / "assets" / "models" / "blaze_face_short_range.tflite"
    )
    if model_path.is_file() and model_path.stat().st_size > 10_000:
        checks.append(
            DoctorCheck(
                name="Assets: Facecam Model",
                status="PASS",
                summary=f"BlazeFace model ready ({model_path.name})",
                details={"model_path": str(model_path.name), "bytes": model_path.stat().st_size},
            )
        )
    else:
        checks.append(
            DoctorCheck(
                name="Assets: Facecam Model",
                status="WARN",
                summary="assets/models/blaze_face_short_range.tflite not cached locally",
                fix_hint="Auto-downloads on first facecam run (or falls back to OpenCV Haar detector).",
            )
        )

    # 2. Subtitle fonts directory
    raw_fonts_dir = str(subs_dict.get("fonts_dir") or "assets/fonts").strip() or "assets/fonts"
    fonts_dir = _resolve_repo_rel_path(repo_root, raw_fonts_dir)
    font_files: list[Path] = []
    if fonts_dir.is_dir():
        font_files = [
            p for p in fonts_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".ttf", ".otf"} and p.stat().st_size > 0
        ]
    if font_files:
        checks.append(
            DoctorCheck(
                name="Assets: Subtitle Fonts",
                status="PASS",
                summary=f"{len(font_files)} cached font file(s) in {raw_fonts_dir} (remaining Google Fonts fetch on demand)",
                details={"cached_fonts": sorted(p.name for p in font_files)},
            )
        )
    else:
        checks.append(
            DoctorCheck(
                name="Assets: Subtitle Fonts",
                status="WARN",
                summary=f"No cached .ttf/.otf fonts in {raw_fonts_dir}",
                fix_hint="Fonts auto-download from Google Fonts at runtime or fall back to system fonts.",
            )
        )

    # 3. Background music tracks
    music_enabled = bool(music_dict.get("enabled", False))
    music_source = str(music_dict.get("source") or "local_or_drive").strip().lower()
    raw_music_dir = str(music_dict.get("local_music_dir") or "assets/music").strip() or "assets/music"
    music_dir = _resolve_repo_rel_path(repo_root, raw_music_dir)
    tracks_raw = music_dict.get("tracks") if isinstance(music_dict.get("tracks"), list) else []
    enabled_track_files = [
        str(t.get("filename") or "").strip()
        for t in tracks_raw
        if isinstance(t, dict) and t.get("enabled", True) and str(t.get("filename") or "").strip()
    ]
    present_tracks = [
        fname for fname in enabled_track_files if (music_dir / Path(fname).name).is_file()
    ]
    if not music_enabled:
        checks.append(
            DoctorCheck(
                name="Assets: Background Music",
                status="PASS",
                summary=(
                    f"Music mixing disabled ({len(present_tracks)}/{len(enabled_track_files)} track(s) cached locally)"
                ),
                details={"enabled": False, "present_local": len(present_tracks)},
            )
        )
    elif present_tracks:
        checks.append(
            DoctorCheck(
                name="Assets: Background Music",
                status="PASS",
                summary=f"{len(present_tracks)}/{len(enabled_track_files)} enabled track(s) ready in {raw_music_dir}",
                details={"enabled": True, "present_local": len(present_tracks)},
            )
        )
    else:
        checks.append(
            DoctorCheck(
                name="Assets: Background Music",
                status="WARN",
                summary=f"Music enabled (source={music_source}) but 0/{len(enabled_track_files)} track(s) found in {raw_music_dir}",
                fix_hint=(
                    f"Place royalty-free .mp3 files in {raw_music_dir}/ or upload them to Google Drive Music/."
                ),
                details={"enabled": True, "present_local": 0},
            )
        )

    return checks


def _inspect_oauth_token_file(token_path: Path) -> tuple[bool, bool, bool]:
    """Safely inspect OAuth token JSON structure: (exists, has_refresh_token, is_expired). Never returns values."""
    if not token_path.is_file():
        return False, False, False
    try:
        doc = json.loads(token_path.read_text(encoding="utf-8", errors="replace"))
        if not isinstance(doc, dict):
            return True, False, False
        has_refresh = bool(str(doc.get("refresh_token") or "").strip())
        expiry_raw = str(doc.get("expiry") or "").strip()
        is_expired = False
        if expiry_raw:
            try:
                norm = expiry_raw[:-1] + "+00:00" if expiry_raw.endswith("Z") else expiry_raw
                dt = datetime.fromisoformat(norm)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                is_expired = dt <= datetime.now(timezone.utc)
            except ValueError:
                is_expired = False
        return True, has_refresh, is_expired
    except Exception:
        return True, False, False


def _check_config_and_env(
    repo_root: Path,
    *,
    include_process_env: bool = True,
) -> tuple[list[DoctorCheck], list[EnvVarStatus]]:
    checks: list[DoctorCheck] = []
    cfg_path = repo_root / "config.json"
    loaded_cfg: dict[str, object] | None = None

    if not cfg_path.is_file():
        checks.append(
            DoctorCheck(
                name="Pipeline Config (config.json)",
                status="FAIL",
                summary="config.json missing",
                fix_hint="Restore config.json from the repository.",
            )
        )
    else:
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("Root must be a JSON object")
            loaded_cfg = loaded
            checks.append(
                DoctorCheck(
                    name="Pipeline Config (config.json)",
                    status="PASS",
                    summary="config.json valid",
                )
            )
        except Exception as exc:
            checks.append(
                DoctorCheck(
                    name="Pipeline Config (config.json)",
                    status="FAIL",
                    summary=f"config.json invalid JSON ({type(exc).__name__})",
                    fix_hint="Fix JSON syntax in config.json (or validate in Web Studio).",
                )
            )

    checks.extend(_check_assets(repo_root, loaded_cfg))

    env_path = repo_root / ".env"
    example_path = repo_root / ".env.example"
    template_keys = _read_template_env_keys(example_path)
    file_presence, placeholder_keys = _parse_env_key_states(env_path)

    raw_file_values: dict[str, str] = {}
    if env_path.is_file():
        try:
            for raw_line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                k, v = line.split("=", 1)
                raw_file_values[k.strip()] = v.strip().strip('"').strip("'")
        except OSError:
            pass

    all_keys: list[str] = list(template_keys)
    for k in file_presence:
        if k not in all_keys:
            all_keys.append(k)

    env_statuses: list[EnvVarStatus] = []
    set_keys: set[str] = set()
    for key in all_keys:
        is_set = bool(file_presence.get(key))
        if not is_set and include_process_env:
            env_val = str(os.environ.get(key, "")).strip()
            if _is_placeholder_env_value(env_val):
                if key not in placeholder_keys:
                    placeholder_keys.append(key)
            else:
                is_set = bool(env_val)
        state: EnvState = "SET" if is_set else "MISSING"
        env_statuses.append(EnvVarStatus(name=key, status=state))
        if is_set:
            set_keys.add(key)

    if not env_path.is_file():
        checks.append(
            DoctorCheck(
                name="Environment File (.env)",
                status="WARN",
                summary=".env missing (using defaults / process env only)",
                fix_hint="Copy .env.example to .env (or run install.bat / ./install.sh) and set your keys.",
            )
        )
    else:
        ai_count = sum(1 for k in AI_KEY_NAMES if k in set_keys)
        checks.append(
            DoctorCheck(
                name="Environment File (.env)",
                status="PASS",
                summary=f".env present ({len(set_keys)}/{len(env_statuses)} keys SET, {ai_count} AI key(s) SET)",
                details={"set_count": len(set_keys), "total_keys": len(env_statuses)},
            )
        )

    if placeholder_keys:
        checks.append(
            DoctorCheck(
                name="Env Placeholder Hygiene",
                status="WARN",
                summary=f"Placeholder value(s) detected for: {', '.join(placeholder_keys)}",
                fix_hint="Replace template placeholders with real credentials or leave unused keys blank.",
                details={"placeholder_keys": list(placeholder_keys)},
            )
        )
    else:
        checks.append(
            DoctorCheck(
                name="Env Placeholder Hygiene",
                status="PASS",
                summary="No placeholder values detected in env keys",
            )
        )

    # Accounts, OAuth Token Expiry & Quota Hygiene
    drive_creds_name = raw_file_values.get("GOOGLE_DRIVE_CREDENTIALS_FILE") or os.environ.get("GOOGLE_DRIVE_CREDENTIALS_FILE", "credentials.json")
    drive_tok_name = raw_file_values.get("GOOGLE_TOKEN_FILE") or os.environ.get("GOOGLE_TOKEN_FILE", "token.json")
    yt_tok_name = raw_file_values.get("YOUTUBE_TOKEN_FILE") or os.environ.get("YOUTUBE_TOKEN_FILE", "token.json")

    drive_creds_exists = _resolve_repo_rel_path(repo_root, drive_creds_name or "credentials.json").is_file()
    tok_exists, tok_has_refresh, tok_expired = _inspect_oauth_token_file(
        _resolve_repo_rel_path(repo_root, drive_tok_name or "token.json")
    )
    yt_exists, yt_has_refresh, yt_expired = _inspect_oauth_token_file(
        _resolve_repo_rel_path(repo_root, yt_tok_name or "token.json")
    )
    meta_ready = ("INSTAGRAM_ACCESS_TOKEN" in set_keys) or ("FACEBOOK_ACCESS_TOKEN" in set_keys)
    gmail_ready = ("GMAIL_ALERT_EMAIL" in set_keys) and ("GMAIL_APP_PASSWORD" in set_keys)

    oauth_warnings: list[str] = []
    if tok_exists and not tok_has_refresh:
        oauth_warnings.append("Google Drive token lacks refresh_token (re-auth will be required when access_token expires)")
    if tok_exists and tok_expired and not tok_has_refresh:
        oauth_warnings.append("Google Drive token is expired")
    if yt_exists and yt_tok_name != drive_tok_name and not yt_has_refresh:
        oauth_warnings.append("YouTube token lacks refresh_token")
    if yt_exists and yt_tok_name != drive_tok_name and yt_expired and not yt_has_refresh:
        oauth_warnings.append("YouTube token is expired")

    if oauth_warnings:
        checks.append(
            DoctorCheck(
                name="Accounts & OAuth Hygiene",
                status="WARN",
                summary="; ".join(oauth_warnings),
                fix_hint=(
                    "Re-authorize OAuth with offline access (publish Google OAuth app or re-run every 7d in Testing mode). "
                    "YouTube quota = 10,000 units/day (~1,600/upload); Meta tokens refresh every 60d."
                ),
            )
        )
    elif not drive_creds_exists and not tok_exists and not meta_ready:
        checks.append(
            DoctorCheck(
                name="Accounts & OAuth Hygiene",
                status="WARN",
                summary="No Drive/YouTube/Meta OAuth credentials cached locally (OK for offline/dry-run)",
                fix_hint=(
                    "Add credentials.json / token.json (or GitHub Secrets) for Drive & YouTube (~1,600 quota units/upload), "
                    "and Meta tokens (60-day refresh) + Gmail App Password if uploading/alerting."
                ),
            )
        )
    else:
        parts: list[str] = []
        if tok_exists:
            parts.append("Drive OAuth ready")
        if yt_exists:
            parts.append("YouTube OAuth ready")
        if meta_ready:
            parts.append("Meta token SET")
        if gmail_ready:
            parts.append("Gmail alerts SET")
        checks.append(
            DoctorCheck(
                name="Accounts & OAuth Hygiene",
                status="PASS",
                summary=", ".join(parts) if parts else "OAuth client credentials present",
                details={
                    "drive_creds": drive_creds_exists,
                    "drive_token": tok_exists,
                    "youtube_token": yt_exists,
                    "meta_token_set": meta_ready,
                    "gmail_set": gmail_ready,
                },
            )
        )

    return checks, env_statuses


def run_doctor(
    repo_root: Path | str | None = None,
    *,
    include_process_env: bool = True,
) -> DoctorReport:
    """Run all System Doctor checks and return a structured, secret-safe report."""
    root = Path(repo_root).resolve() if repo_root else DEFAULT_REPO_ROOT
    checks: list[DoctorCheck] = []

    checks.extend(_check_python_and_venv(root))
    ffmpeg_check, nvenc_encoders = _check_ffmpeg()
    checks.append(ffmpeg_check)
    checks.extend(_check_node_and_web(root))
    cfg_env_checks, env_statuses = _check_config_and_env(
        root,
        include_process_env=include_process_env,
    )
    checks.extend(cfg_env_checks)

    pass_count = sum(1 for c in checks if c.status == "PASS")
    warn_count = sum(1 for c in checks if c.status == "WARN")
    fail_count = sum(1 for c in checks if c.status == "FAIL")

    return DoctorReport(
        repo_root=str(root),
        platform_name=platform.system(),
        checks=checks,
        env_vars=env_statuses,
        nvenc_encoders=nvenc_encoders,
        pass_count=pass_count,
        warn_count=warn_count,
        fail_count=fail_count,
        ok=(fail_count == 0),
    )


def format_doctor_report(report: DoctorReport, *, use_color: bool = False) -> str:
    """Render a human-readable System Doctor summary (strictly SET/MISSING for .env)."""
    if use_color:
        colors = {
            "PASS": "\033[92m",
            "WARN": "\033[93m",
            "FAIL": "\033[91m",
            "BOLD": "\033[1m",
            "DIM": "\033[2m",
            "RESET": "\033[0m",
        }
    else:
        colors = {k: "" for k in ("PASS", "WARN", "FAIL", "BOLD", "DIM", "RESET")}

    lines: list[str] = []
    lines.append(f"{colors['BOLD']}ClipForge System Doctor{colors['RESET']}")
    lines.append(f"{colors['DIM']}Platform: {report.platform_name}{colors['RESET']}")
    lines.append("-" * 64)

    for chk in report.checks:
        c = colors[chk.status]
        lines.append(f"[{c}{chk.status:<4}{colors['RESET']}] {chk.name}: {chk.summary}")
        if chk.fix_hint and chk.status != "PASS":
            lines.append(f"       Fix: {chk.fix_hint}")

    lines.append("")
    lines.append(f"{colors['BOLD']}.env Key Status (values hidden):{colors['RESET']}")
    for var in report.env_vars:
        tag_color = colors["PASS"] if var.status == "SET" else colors["DIM"]
        lines.append(f"  {var.name:<32} {tag_color}{var.status}{colors['RESET']}")

    lines.append("-" * 64)
    overall = "READY" if report.ok else "ACTION REQUIRED"
    overall_color = colors["PASS"] if report.ok else colors["FAIL"]
    lines.append(
        f"Result: {overall_color}{overall}{colors['RESET']} "
        f"({report.pass_count} passed, {report.warn_count} warnings, {report.fail_count} failed)"
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `clipforge doctor` and `scripts/local_doctor.py`."""
    parser = argparse.ArgumentParser(
        prog="clipforge doctor",
        description="Check local Python, .venv, FFmpeg/NVENC, Node/npm, web/, and .env health.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=DEFAULT_REPO_ROOT,
        help="ClipForge repository root (default: auto-detected)",
    )
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return non-zero exit code on WARN as well as FAIL",
    )
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI terminal colors")
    args = parser.parse_args(argv)

    report = run_doctor(repo_root=args.root)
    if args.json:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    else:
        use_color = (not args.no_color) and sys.stdout.isatty()
        print(format_doctor_report(report, use_color=use_color))

    if report.fail_count > 0:
        return 1
    if args.strict and report.warn_count > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
