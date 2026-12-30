"""Cross-platform launcher for ClipForge Web Studio (Vite) + Local Analytics API (:8765)."""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

DEFAULT_REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_API_HOST = "127.0.0.1"
DEFAULT_API_PORT = 8765
DEFAULT_WEB_HOST = "127.0.0.1"
DEFAULT_WEB_PORT = 5173


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def _http_ready(url: str) -> bool:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            return 200 <= resp.status < 500
    except urllib.error.HTTPError as exc:
        return 200 <= exc.code < 500
    except Exception:
        return False


def _tail_lines(path: Path, count: int = 25) -> str:
    if not path.is_file():
        return ""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-count:])
    except OSError:
        return ""


def _terminate_proc(proc: subprocess.Popen[bytes] | subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
                check=False,
            )
            return
        except Exception:
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            proc.wait(timeout=5)
            return
        except Exception:
            pass
    try:
        proc.terminate()
        proc.wait(timeout=3)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _spawn_process(
    cmd: list[str],
    *,
    cwd: Path,
    log_path: Path,
) -> subprocess.Popen[bytes]:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_fh = log_path.open("wb")
    kwargs: dict[str, object] = {
        "cwd": str(cwd),
        "stdout": log_fh,
        "stderr": subprocess.STDOUT,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(cmd, **kwargs)  # type: ignore[arg-type]
    finally:
        # Parent no longer needs its duplicate file descriptor once Popen inherits it.
        log_fh.close()
    return proc


def launch_studio(
    repo_root: Path,
    *,
    api_host: str = DEFAULT_API_HOST,
    api_port: int = DEFAULT_API_PORT,
    web_host: str = DEFAULT_WEB_HOST,
    web_port: int = DEFAULT_WEB_PORT,
    open_browser: bool = True,
    startup_timeout: int = 45,
) -> int:
    """Start local Analytics API + Vite Web Studio, wait until ready, open browser, and clean up on exit."""
    web_dir = repo_root / "web"
    if not (web_dir / "node_modules").is_dir():
        print("ERROR: web/node_modules not found. Run install.bat / ./install.sh first.", file=sys.stderr)
        return 1

    npm_bin = shutil.which("npm")
    if not npm_bin:
        print("ERROR: npm not found in PATH. Install Node.js LTS first.", file=sys.stderr)
        return 1

    logs_dir = repo_root / "temp" / "logs"
    api_log = logs_dir / "studio_api.log"
    web_log = logs_dir / "studio_web.log"

    api_health_url = f"http://{api_host}:{api_port}/api/health"
    web_url = f"http://{web_host}:{web_port}"

    managed: list[tuple[str, subprocess.Popen[bytes], Path]] = []

    def _cleanup() -> None:
        for label, proc, _ in reversed(managed):
            if proc.poll() is None:
                print(f"Stopping {label}...")
                _terminate_proc(proc)

    def _signal_handler(_signum: int, _frame: object) -> None:
        raise KeyboardInterrupt

    prev_sigint = signal.getsignal(signal.SIGINT)
    prev_sigterm = signal.getsignal(signal.SIGTERM) if hasattr(signal, "SIGTERM") else None
    signal.signal(signal.SIGINT, _signal_handler)
    if prev_sigterm is not None:
        signal.signal(signal.SIGTERM, _signal_handler)

    try:
        # 1. Start Local Analytics & Campaigns API (:8765)
        if _http_ready(api_health_url):
            print(f"[API] Reusing running ClipForge Local API at http://{api_host}:{api_port}")
        elif _is_port_open(api_host, api_port):
            print(
                f"WARNING: Port {api_port} is already in use by another process; "
                "continuing with Web Studio only.",
                file=sys.stderr,
            )
        else:
            print(f"[API] Starting ClipForge Local API on http://{api_host}:{api_port} ...")
            api_proc = _spawn_process(
                [
                    sys.executable,
                    "-m",
                    "clipforge.cli",
                    "analytics-serve",
                    "--host",
                    api_host,
                    "--port",
                    str(api_port),
                ],
                cwd=repo_root,
                log_path=api_log,
            )
            managed.append(("ClipForge Local API", api_proc, api_log))

        # 2. Start Web Studio (Vite :5173)
        if _http_ready(web_url):
            print(f"[Web] Reusing running ClipForge Web Studio at {web_url}")
        elif _is_port_open(web_host, web_port):
            print(
                f"ERROR: Port {web_port} is already in use by another application.",
                file=sys.stderr,
            )
            return 1
        else:
            print(f"[Web] Starting ClipForge Web Studio on {web_url} ...")
            web_proc = _spawn_process(
                [
                    npm_bin,
                    "run",
                    "dev",
                    "--",
                    "--host",
                    web_host,
                    "--port",
                    str(web_port),
                    "--strictPort",
                ],
                cwd=web_dir,
                log_path=web_log,
            )
            managed.append(("ClipForge Web Studio", web_proc, web_log))

        # 3. Wait until services respond
        deadline = time.monotonic() + max(5, startup_timeout)
        api_ready = _http_ready(api_health_url) or not any(
            name == "ClipForge Local API" for name, _, _ in managed
        )
        web_ready = _http_ready(web_url)

        while time.monotonic() < deadline and not (api_ready and web_ready):
            for label, proc, log_path in managed:
                rc = proc.poll()
                if rc is not None:
                    print(f"\nERROR: {label} exited unexpectedly (code {rc}).", file=sys.stderr)
                    tail = _tail_lines(log_path)
                    if tail:
                        print(f"--- Last lines from {log_path} ---\n{tail}", file=sys.stderr)
                    return 1
            if not api_ready:
                api_ready = _http_ready(api_health_url)
            if not web_ready:
                web_ready = _http_ready(web_url)
            if api_ready and web_ready:
                break
            time.sleep(0.4)

        if not web_ready:
            print(f"\nERROR: Timed out waiting for Web Studio at {web_url}.", file=sys.stderr)
            tail = _tail_lines(web_log)
            if tail:
                print(f"--- Last lines from {web_log} ---\n{tail}", file=sys.stderr)
            return 1

        print("")
        print("=" * 64)
        print(f"  ClipForge Web Studio : {web_url}")
        print(f"  Local API Bridge     : http://{api_host}:{api_port}")
        print("  Logs                 : temp/logs/studio_web.log, studio_api.log")
        print("  Press Ctrl+C to stop both services cleanly.")
        print("=" * 64)

        if open_browser:
            try:
                webbrowser.open(web_url)
            except Exception:
                pass

        if not managed:
            return 0

        # Monitor running child processes until user exits or one crashes
        while True:
            for label, proc, log_path in managed:
                rc = proc.poll()
                if rc is not None:
                    print(f"\n{label} stopped (exit code {rc}).", file=sys.stderr)
                    tail = _tail_lines(log_path)
                    if rc != 0 and tail:
                        print(f"--- Last lines from {log_path} ---\n{tail}", file=sys.stderr)
                    return rc
            time.sleep(0.5)

    except KeyboardInterrupt:
        print("\nShutting down ClipForge Studio...")
        return 0
    finally:
        _cleanup()
        signal.signal(signal.SIGINT, prev_sigint)
        if prev_sigterm is not None:
            signal.signal(signal.SIGTERM, prev_sigterm)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch ClipForge Web Studio and Local API")
    parser.add_argument("--root", type=Path, default=DEFAULT_REPO_ROOT)
    parser.add_argument("--api-host", type=str, default=DEFAULT_API_HOST)
    parser.add_argument("--api-port", type=int, default=DEFAULT_API_PORT)
    parser.add_argument("--web-host", type=str, default=DEFAULT_WEB_HOST)
    parser.add_argument("--web-port", type=int, default=DEFAULT_WEB_PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--timeout", type=int, default=45)
    args = parser.parse_args(argv)

    return launch_studio(
        repo_root=args.root.resolve(),
        api_host=args.api_host,
        api_port=args.api_port,
        web_host=args.web_host,
        web_port=args.web_port,
        open_browser=not args.no_browser,
        startup_timeout=args.timeout,
    )


if __name__ == "__main__":
    raise SystemExit(main())
