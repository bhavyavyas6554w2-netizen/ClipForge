"""Headless Proof-of-Origin (PO) Token and JS runtime management for yt-dlp."""

from __future__ import annotations

import atexit
import importlib.metadata
import importlib.util
import io
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import sysconfig
import tarfile
import threading
import time
from pathlib import Path
from typing import Any, Sequence

import requests

from clipforge.security import build_sanitized_subprocess_env, validate_http_url

logger = logging.getLogger(__name__)

DEFAULT_POT_SERVER_URL = "http://127.0.0.1:4416"
_BGUTIL_ARCHIVE_URL_TEMPLATE = (
    "https://github.com/Brainicism/bgutil-ytdlp-pot-provider/archive/refs/tags/{version}.tar.gz"
)
_FALLBACK_PATHEXT = (".COM", ".EXE", ".BAT", ".CMD") if os.name == "nt" else ("",)


def _escape_deno_perm_path(path: Path) -> str:
    """Escape commas for Deno permission flags (e.g. --allow-read/--allow-ffi)."""
    return str(path).replace(",", ",,")


def find_executable(name: str) -> str | None:
    """Locate an executable in Python's Scripts/bin dir first, then PATH."""
    exe_suffix = sysconfig.get_config_var("EXE") or (".exe" if os.name == "nt" else "")
    scripts_dir = sysconfig.get_path("scripts")
    if scripts_dir:
        candidate = Path(scripts_dir) / f"{name}{exe_suffix}"
        if candidate.is_file() and (os.name == "nt" or os.access(candidate, os.X_OK)):
            return str(candidate)

    found = shutil.which(name)
    if found:
        return found

    if os.name == "nt":
        for ext in _FALLBACK_PATHEXT:
            found_ext = shutil.which(f"{name}{ext}")
            if found_ext:
                return found_ext
    return None


def _probe_js_runtime_version(exe_path: str, pattern: str) -> tuple[int, ...] | None:
    """Return numeric version tuple for a JS runtime executable, or None if unavailable."""
    try:
        proc = subprocess.run(
            [exe_path, "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5.0,
        )
    except Exception:
        return None
    if proc.returncode != 0:
        return None
    output = (proc.stdout or proc.stderr or "").strip()
    match = re.search(pattern, output)
    if not match:
        return None
    parts: list[int] = []
    for token in match.group(1).split(".")[:3]:
        digits = re.match(r"(\d+)", token)
        parts.append(int(digits.group(1)) if digits else 0)
    return tuple(parts)


def resolve_js_runtimes(
    configured: Sequence[str] | None = None,
    ensure_deno_fallback: bool = True,
) -> dict[str, dict[str, Any]]:
    """Build yt-dlp ``js_runtimes`` dict, resolving venv-installed Deno automatically."""
    ordered = [str(rt).strip().lower() for rt in (configured or ("deno", "node")) if str(rt).strip()]
    if not ordered:
        ordered = ["deno", "node"]

    runtimes: dict[str, dict[str, Any]] = {}
    for rt in ordered:
        if rt in runtimes:
            continue
        exe = find_executable(rt)
        runtimes[rt] = {"path": exe} if exe else {}

    # Preserve compatibility for older config.json files listing only ["node"] on Node < 22 runners:
    # if pip-installed Deno >= 2.3 is present and Node is missing or < 22, add Deno automatically.
    if ensure_deno_fallback and "deno" not in runtimes:
        deno_exe = find_executable("deno")
        if deno_exe:
            node_exe = runtimes.get("node", {}).get("path") or find_executable("node")
            node_ver = _probe_js_runtime_version(node_exe, r"^v?(\S+)") if node_exe else None
            if node_ver is None or node_ver < (22, 0, 0):
                logger.info(
                    "Node.js runtime unavailable or <22 (%s); adding venv Deno (%s) for yt-dlp EJS.",
                    node_ver,
                    deno_exe,
                )
                runtimes = {"deno": {"path": deno_exe}, **runtimes}

    return runtimes


def get_bgutil_plugin_version() -> str | None:
    """Return installed bgutil-ytdlp-pot-provider plugin version, or None if not installed."""
    if importlib.util.find_spec("yt_dlp_plugins.extractor.getpot_bgutil") is None:
        return None
    try:
        mod = importlib.import_module("yt_dlp_plugins.extractor.getpot_bgutil")
        ver = getattr(mod, "__version__", None)
        if ver:
            return str(ver)
    except Exception:
        pass
    try:
        return importlib.metadata.version("bgutil-ytdlp-pot-provider")
    except Exception:
        return "2.0.2"


def _major_version(version: str | None) -> str:
    if not version:
        return ""
    return str(version).strip().lstrip("v").split(".", 1)[0]


def _default_pot_cache_root() -> Path:
    override = os.getenv("CLIPFORGE_POT_CACHE_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    xdg = os.getenv("XDG_CACHE_HOME", "").strip()
    if xdg:
        return Path(xdg).expanduser().resolve() / "clipforge" / "bgutil-pot-provider"
    return Path.home() / ".cache" / "clipforge" / "bgutil-pot-provider"


def is_bgutil_server_dir_ready(server_dir: Path, expected_version: str | None = None) -> bool:
    """Return True if ``server_dir`` contains a runnable Deno or Node bgutil provider."""
    if not server_dir.is_dir():
        return False
    has_deno_src = (server_dir / "src" / "generate_once.ts").is_file() and (
        server_dir / "src" / "main.ts"
    ).is_file()
    has_node_build = (server_dir / "build" / "generate_once.js").is_file() and (
        server_dir / "build" / "main.js"
    ).is_file()
    if not (has_deno_src or has_node_build):
        return False
    if not (server_dir / "node_modules").is_dir():
        return False
    if expected_version:
        pkg_file = server_dir / "package.json"
        if pkg_file.is_file():
            try:
                pkg = json.loads(pkg_file.read_text(encoding="utf-8"))
                if _major_version(pkg.get("version")) != _major_version(expected_version):
                    return False
            except Exception:
                return False
    return True


def _safe_extract_bgutil_server(archive_bytes: bytes, dest_root: Path) -> Path:
    """Extract only the ``server/`` directory from a bgutil GitHub tag tarball safely."""
    staging = dest_root.parent / f".{dest_root.name}.tmp"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)

    try:
        with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tf:
            selected: list[tarfile.TarInfo] = []
            for member in tf.getmembers():
                rel = Path(member.name)
                if rel.is_absolute() or ".." in rel.parts:
                    continue
                if len(rel.parts) >= 2 and rel.parts[1] == "server":
                    selected.append(member)
            if not selected:
                raise RuntimeError("bgutil source archive did not contain a server/ directory")
            tf.extractall(staging, members=selected, filter="data")

        extracted_servers = list(staging.glob("*/server"))
        if not extracted_servers:
            raise RuntimeError("bgutil server/ directory missing after extraction")
        extracted_server = extracted_servers[0]

        if dest_root.exists():
            shutil.rmtree(dest_root, ignore_errors=True)
        dest_root.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(extracted_server), str(dest_root))
        return dest_root
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _install_bgutil_server_deps(server_dir: Path) -> bool:
    """Install bgutil server dependencies via Deno (preferred) or Node >= 22."""
    deno_exe = find_executable("deno")
    if deno_exe:
        deno_ver = _probe_js_runtime_version(deno_exe, r"^deno (\S+)")
        if deno_ver is not None and deno_ver >= (2, 4, 3):
            env = build_sanitized_subprocess_env(
                {
                    "DENO_NO_PROMPT": "1",
                    "DENO_NO_UPDATE_CHECK": "1",
                    "FORCE_COLOR": "false",
                }
            )
            logger.info("Bootstrapping bgutil PO token provider via Deno (%s)...", deno_exe)
            res = subprocess.run(
                [deno_exe, "install", "--allow-scripts=npm:canvas", "--frozen"],
                cwd=server_dir,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=240,
            )
            if res.returncode == 0 and (server_dir / "node_modules").is_dir():
                _prewarm_deno_cache(deno_exe, server_dir, env)
                return True
            logger.warning(
                "Deno dependency install with canvas prebuild failed (rc=%s); retrying without build scripts: %s",
                res.returncode,
                (res.stderr or res.stdout or "")[-400:],
            )
            res_no_scripts = subprocess.run(
                [deno_exe, "install", "--frozen"],
                cwd=server_dir,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=240,
            )
            if res_no_scripts.returncode == 0 and (server_dir / "node_modules").is_dir():
                _prewarm_deno_cache(deno_exe, server_dir, env)
                return True

    node_exe = find_executable("node")
    npm_exe = find_executable("npm")
    npx_exe = find_executable("npx")
    node_ver = _probe_js_runtime_version(node_exe, r"^v?(\S+)") if node_exe else None
    if node_exe and npm_exe and npx_exe and node_ver is not None and node_ver >= (22, 0, 0):
        logger.info("Bootstrapping bgutil PO token provider via Node.js %s...", node_ver)
        clean_node_env = build_sanitized_subprocess_env()
        ci_res = subprocess.run(
            [npm_exe, "ci", "--no-audit", "--no-fund"],
            cwd=server_dir,
            env=clean_node_env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=240,
        )
        if ci_res.returncode == 0:
            tsc_res = subprocess.run(
                [npx_exe, "tsc"],
                cwd=server_dir,
                env=clean_node_env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=120,
            )
            if tsc_res.returncode == 0 and (server_dir / "build" / "generate_once.js").is_file():
                return True
            logger.warning(
                "TypeScript compile for bgutil failed (rc=%s): %s",
                tsc_res.returncode,
                (tsc_res.stderr or tsc_res.stdout or "")[-400:],
            )

    return False


def _prewarm_deno_cache(
    deno_exe: str,
    server_dir: Path,
    env: dict[str, str],
) -> None:
    """Pre-compile bgutil src/main.ts into Deno's cache so cold server startup is fast."""
    main_ts = server_dir / "src" / "main.ts"
    if not main_ts.is_file():
        return
    try:
        cache_res = subprocess.run(
            [deno_exe, "cache", str(main_ts)],
            cwd=server_dir,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if cache_res.returncode != 0:
            logger.warning(
                "Deno cache pre-warm for bgutil failed (rc=%s): %s",
                cache_res.returncode,
                (cache_res.stderr or cache_res.stdout or "")[-300:],
            )
    except Exception as exc:
        logger.warning("Deno cache pre-warm for bgutil skipped: %s", exc)


def ensure_bgutil_server_dir(
    plugin_version: str | None = None,
    allow_bootstrap: bool | None = None,
) -> Path | None:
    """Locate or bootstrap a matching ``bgutil-ytdlp-pot-provider/server`` directory."""
    version = plugin_version or get_bgutil_plugin_version()
    if not version:
        return None

    env_server_home = os.getenv("YT_POT_SERVER_HOME", "").strip()
    candidates: list[Path] = []
    if env_server_home:
        candidates.append(Path(env_server_home).expanduser().resolve())
    candidates.append(Path.home() / "bgutil-ytdlp-pot-provider" / "server")

    cache_server = _default_pot_cache_root() / f"v{version}" / "server"
    candidates.append(cache_server)

    for cand in candidates:
        if is_bgutil_server_dir_ready(cand, expected_version=version):
            return cand

    should_bootstrap = (
        (not bool(os.getenv("PYTEST_CURRENT_TEST")))
        if allow_bootstrap is None
        else allow_bootstrap
    )
    if not should_bootstrap:
        return None

    archive_url = _BGUTIL_ARCHIVE_URL_TEMPLATE.format(version=version)
    try:
        logger.info("Downloading bgutil-ytdlp-pot-provider v%s server scripts...", version)
        resp = requests.get(archive_url, timeout=45)
        resp.raise_for_status()
        extracted_dir = _safe_extract_bgutil_server(resp.content, cache_server)
        if _install_bgutil_server_deps(extracted_dir) and is_bgutil_server_dir_ready(
            extracted_dir, expected_version=version
        ):
            logger.info("bgutil PO token server ready at %s", extracted_dir)
            return extracted_dir
        logger.warning("bgutil PO token server dependency setup did not complete cleanly.")
    except Exception as exc:
        logger.warning("Could not bootstrap bgutil PO token server v%s: %s", version, exc)
    return None


def _ping_bgutil_http_server(base_url: str, expected_major: str | None = None) -> bool:
    """Return True if a bgutil HTTP server responds cleanly on ``/ping``."""
    try:
        resp = requests.get(f"{base_url.rstrip('/')}/ping", timeout=1.5)
        if resp.status_code != 200:
            return False
        payload = resp.json()
        if not isinstance(payload, dict):
            return False
        if expected_major and _major_version(payload.get("version")) != expected_major:
            return False
        return True
    except Exception:
        return False


def _pick_free_localhost_port(preferred: int = 4416) -> int:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", preferred))
            return preferred
    except OSError:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])


class PoTokenRuntimeManager:
    """Manages external/local bgutil PO Token HTTP server or Deno/Node script fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[bytes] | None = None
        self._stderr_file: Any | None = None
        self._managed_url: str | None = None
        self._server_dir: Path | None = None
        self._warned_missing_plugin = False
        self._last_start_failure_at: float | None = None
        self._start_failure_cooldown_seconds: float = 120.0

    def shutdown(self) -> None:
        """Terminate any managed bgutil HTTP server subprocess started by this process."""
        with self._lock:
            self._terminate_proc_locked()

    def _terminate_proc_locked(self) -> None:
        proc = self._proc
        stderr_fh = self._stderr_file
        self._proc = None
        self._stderr_file = None
        self._managed_url = None
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if stderr_fh is not None:
            try:
                stderr_fh.close()
            except Exception:
                pass

    def _read_stderr_tail_locked(self, max_bytes: int = 1200) -> str:
        stderr_fh = self._stderr_file
        if stderr_fh is None:
            return ""
        try:
            stderr_fh.flush()
            stderr_fh.seek(0)
            raw = stderr_fh.read()
            if isinstance(raw, bytes):
                return raw[-max_bytes:].decode("utf-8", errors="replace").strip()
            return str(raw)[-max_bytes:].strip()
        except Exception:
            return ""

    def _start_managed_server_locked(self, server_dir: Path, expected_major: str) -> str | None:
        if self._proc is not None and self._proc.poll() is None and self._managed_url:
            if _ping_bgutil_http_server(self._managed_url, expected_major=expected_major):
                return self._managed_url
            self._terminate_proc_locked()

        if (
            self._last_start_failure_at is not None
            and (time.monotonic() - self._last_start_failure_at) < self._start_failure_cooldown_seconds
        ):
            logger.debug("Skipping managed bgutil server launch during failure cooldown.")
            return None

        port = _pick_free_localhost_port(4416)
        deno_exe = find_executable("deno")
        node_exe = find_executable("node")
        deno_ver = _probe_js_runtime_version(deno_exe, r"^deno (\S+)") if deno_exe else None
        node_ver = _probe_js_runtime_version(node_exe, r"^v?(\S+)") if node_exe else None

        cmd: list[str] | None = None
        cwd = server_dir
        env = build_sanitized_subprocess_env()

        if deno_exe and deno_ver is not None and deno_ver >= (2, 4, 3) and (server_dir / "src" / "main.ts").is_file():
            node_mods = server_dir / "node_modules"
            cmd = [
                deno_exe,
                "run",
                "--allow-env",
                "--allow-net",
                f"--allow-ffi={_escape_deno_perm_path(node_mods)}",
                f"--allow-read={_escape_deno_perm_path(server_dir)}",
                str(server_dir / "src" / "main.ts"),
                "-H",
                "127.0.0.1",
                "-p",
                str(port),
            ]
            cwd = node_mods if node_mods.is_dir() else server_dir
            env["DENO_NO_PROMPT"] = "1"
            env["DENO_NO_UPDATE_CHECK"] = "1"
            env["FORCE_COLOR"] = "false"
        elif node_exe and node_ver is not None and node_ver >= (22, 0, 0) and (server_dir / "build" / "main.js").is_file():
            cmd = [node_exe, str(server_dir / "build" / "main.js"), "-H", "127.0.0.1", "-p", str(port)]

        if not cmd:
            return None

        stderr_fh: Any | None = None
        try:
            import tempfile

            stderr_fh = tempfile.SpooledTemporaryFile(max_size=65536, mode="w+b")
            proc = subprocess.Popen(
                cmd,
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=stderr_fh,
            )
        except Exception as exc:
            self._last_start_failure_at = time.monotonic()
            if stderr_fh is not None:
                try:
                    stderr_fh.close()
                except Exception:
                    pass
            logger.warning("Failed starting managed bgutil HTTP server: %s", exc)
            return None

        self._proc = proc
        self._stderr_file = stderr_fh
        base_url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 35.0
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            if _ping_bgutil_http_server(base_url, expected_major=expected_major):
                self._managed_url = base_url
                self._last_start_failure_at = None
                logger.info("Started managed bgutil PO token HTTP server at %s", base_url)
                return base_url
            time.sleep(0.25)

        stderr_tail = self._read_stderr_tail_locked()
        rc = proc.poll()
        self._last_start_failure_at = time.monotonic()
        logger.warning(
            "Managed bgutil PO token HTTP server did not become ready in time (rc=%s)%s; falling back.",
            rc,
            f": {stderr_tail}" if stderr_tail else "",
        )
        self._terminate_proc_locked()
        return None

    def prepare_extractor_args(
        self,
        use_po_token: bool = True,
        mode: str = "auto",
        server_url: str = DEFAULT_POT_SERVER_URL,
        allow_bootstrap: bool | None = None,
    ) -> dict[str, dict[str, list[str]]]:
        """Return yt-dlp ``extractor_args`` entries for bgutil PO token provisioning."""
        clean_mode = (mode or "auto").strip().lower()
        if not use_po_token or clean_mode == "off":
            return {}

        plugin_version = get_bgutil_plugin_version()
        if not plugin_version:
            if not self._warned_missing_plugin:
                logger.warning(
                    "bgutil-ytdlp-pot-provider plugin is not installed; skipping PO token setup."
                )
                self._warned_missing_plugin = True
            return {}

        expected_major = _major_version(plugin_version)
        clean_url = (server_url or DEFAULT_POT_SERVER_URL).strip().rstrip("/") or DEFAULT_POT_SERVER_URL
        try:
            clean_url = validate_http_url(clean_url).rstrip("/")
        except ValueError as exc:
            logger.warning("Ignoring invalid PO token server_url '%s': %s", clean_url, exc)
            return {}

        with self._lock:
            # 1. Reuse already-running external server (e.g. Docker sidecar or VPS service)
            if clean_mode in {"auto", "server"} and _ping_bgutil_http_server(
                clean_url, expected_major=expected_major
            ):
                return {"youtubepot-bgutilhttp": {"base_url": [clean_url]}}

            # 2. Reuse existing managed server if still healthy
            if clean_mode in {"auto", "server"} and self._managed_url and _ping_bgutil_http_server(
                self._managed_url, expected_major=expected_major
            ):
                args: dict[str, dict[str, list[str]]] = {
                    "youtubepot-bgutilhttp": {"base_url": [self._managed_url]}
                }
                if self._server_dir is not None:
                    args["youtubepot-bgutilscript"] = {"server_home": [str(self._server_dir)]}
                return args

            # 3. Locate or bootstrap local bgutil server/script assets
            server_dir = ensure_bgutil_server_dir(
                plugin_version=plugin_version,
                allow_bootstrap=allow_bootstrap,
            )
            self._server_dir = server_dir
            if server_dir is None:
                return {}

            # 4. In auto/server mode, prefer managed HTTP server (in-memory MinterCache) + script fallback
            if clean_mode in {"auto", "server"}:
                allow_spawn = (
                    (not bool(os.getenv("PYTEST_CURRENT_TEST")))
                    if allow_bootstrap is None
                    else allow_bootstrap
                )
                if allow_spawn:
                    managed = self._start_managed_server_locked(server_dir, expected_major)
                    if managed:
                        return {
                            "youtubepot-bgutilhttp": {"base_url": [managed]},
                            "youtubepot-bgutilscript": {"server_home": [str(server_dir)]},
                        }
                if clean_mode == "server":
                    return {}

            return {"youtubepot-bgutilscript": {"server_home": [str(server_dir)]}}


_POT_MANAGER = PoTokenRuntimeManager()
atexit.register(_POT_MANAGER.shutdown)


def prepare_pot_extractor_args(
    use_po_token: bool = True,
    mode: str = "auto",
    server_url: str = DEFAULT_POT_SERVER_URL,
    allow_bootstrap: bool | None = None,
) -> dict[str, dict[str, list[str]]]:
    """Prepare yt-dlp extractor_args for PO token generation using the shared runtime manager."""
    return _POT_MANAGER.prepare_extractor_args(
        use_po_token=use_po_token,
        mode=mode,
        server_url=server_url,
        allow_bootstrap=allow_bootstrap,
    )


def shutdown_managed_pot_server() -> None:
    """Stop any managed local PO token HTTP server subprocess."""
    _POT_MANAGER.shutdown()
