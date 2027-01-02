"""Deployment validation tests for Colab/Kaggle notebook, Docker, Compose, static Studio server, and scheduler."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

from clipforge.analytics.server import build_analytics_handler
from scripts.docker_scheduler import run_scheduler_tick


REPO_ROOT = Path(__file__).resolve().parent.parent


def test_colab_and_kaggle_notebook_streaming_and_full_gpu_config() -> None:
    nb_path = REPO_ROOT / "ClipForge_Colab.ipynb"
    assert nb_path.is_file()
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4

    code_cells = [c for c in nb["cells"] if c.get("cell_type") == "code"]
    assert len(code_cells) == 4
    c1, c2, c3, c4 = ("".join(c.get("source") or []) for c in code_cells)

    # Cell 1: Colab + Kaggle working directory detection and safe GPU/FFmpeg checks
    assert "/content" in c1
    assert "/kaggle/working" in c1
    assert 'shutil.which("nvidia-smi")' in c1
    assert "ffmpeg" in c1

    # Cell 2: Full GPU Whisper config for BOTH moments and editor.subtitles + Kaggle/Colab secrets
    assert 'cfg_data["moments"]["whisper_device"]' in c2
    assert 'cfg_data["moments"]["whisper_compute_type"]' in c2
    assert 'cfg_data["editor"]["subtitles"]["whisper_device"]' in c2
    assert 'cfg_data["editor"]["subtitles"]["whisper_compute_type"]' in c2
    assert "kaggle_secrets" in c2 and "UserSecretsClient" in c2
    assert "google.colab" in c2 and "userdata" in c2

    # Cell 3: Real-time line-by-line log streaming via subprocess.Popen
    assert "subprocess.Popen" in c3
    assert "stdout=subprocess.PIPE" in c3
    assert "stderr=subprocess.STDOUT" in c3
    assert "bufsize=1" in c3
    assert "subprocess.CalledProcessError" in c3

    # Cell 4: Preview & Kaggle/Colab export
    assert "Video(" in c4
    assert "ClipForge_Shorts" in c4
    assert "/kaggle/working" in c4


def test_dockerfile_and_dockerignore_security_and_structure() -> None:
    dockerignore_path = REPO_ROOT / ".dockerignore"
    dockerfile_path = REPO_ROOT / "Dockerfile"
    assert dockerignore_path.is_file()
    assert dockerfile_path.is_file()

    ignore_lines = {
        line.strip()
        for line in dockerignore_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    for required_ignore in (
        ".env",
        ".env.*",
        "!.env.example",
        "credentials.json",
        "token.json",
        "youtube_token.json",
        "cookies.txt",
        ".venv/",
        "temp/",
        ".git/",
    ):
        assert required_ignore in ignore_lines, f"Missing {required_ignore} in .dockerignore"

    dockerfile = dockerfile_path.read_text(encoding="utf-8")
    assert "FROM node:22-slim AS web-builder" in dockerfile
    assert "FROM python:3.12-slim AS runtime" in dockerfile
    assert "ffmpeg" in dockerfile
    assert "libgl1" in dockerfile
    assert "libglib2.0-0" in dockerfile
    assert "libsndfile1" in dockerfile
    assert "USER clipforge" in dockerfile
    assert "EXPOSE 8765" in dockerfile
    assert "COPY --from=web-builder /build/web/dist ./web/dist" in dockerfile
    assert "analytics-serve" in dockerfile


def test_docker_compose_and_gpu_override_configs() -> None:
    compose_path = REPO_ROOT / "docker-compose.yml"
    gpu_path = REPO_ROOT / "docker-compose.gpu.yml"
    guide_path = REPO_ROOT / "docs" / "VPS_DOCKER_SETUP.md"

    assert compose_path.is_file()
    assert gpu_path.is_file()
    assert guide_path.is_file()

    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    services = compose["services"]

    studio = services["clipforge-studio"]
    assert studio["restart"] == "unless-stopped"
    assert "8765:8765" in studio["ports"]
    assert ".env" in studio["env_file"]
    assert "./config.json:/app/config.json" in studio["volumes"]
    assert "./temp:/app/temp" in studio["volumes"]
    assert "./assets:/app/assets" in studio["volumes"]

    scheduler = services["clipforge-scheduler"]
    assert "scheduler" in scheduler["profiles"]
    assert scheduler["restart"] == "unless-stopped"
    assert ".env" in scheduler["env_file"]
    assert "./config.json:/app/config.json" in scheduler["volumes"]
    assert "./temp:/app/temp" in scheduler["volumes"]
    assert "./assets:/app/assets" in scheduler["volumes"]
    assert "docker_scheduler.py" in " ".join(scheduler["command"])

    gpu = yaml.safe_load(gpu_path.read_text(encoding="utf-8"))
    for svc_name in ("clipforge-studio", "clipforge-scheduler"):
        devices = gpu["services"][svc_name]["deploy"]["resources"]["reservations"]["devices"]
        assert devices[0]["driver"] == "nvidia"
        assert "gpu" in devices[0]["capabilities"]

    guide = guide_path.read_text(encoding="utf-8")
    assert "docker compose up -d" in guide
    assert "docker-compose.gpu.yml" in guide
    assert "scripts/vps_runner.sh" in guide


def test_analytics_server_serves_web_dist_and_enforces_traversal_and_csrf(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(json.dumps({"brand_name": "ClipForge", "channels": []}), encoding="utf-8")

    web_dist = tmp_path / "web" / "dist"
    (web_dist / "assets").mkdir(parents=True, exist_ok=True)
    (web_dist / "index.html").write_text("<html><body>ClipForge Studio</body></html>", encoding="utf-8")
    (web_dist / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")

    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        build_analytics_handler(cfg_file, web_dist_dir=web_dist),
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"

    try:
        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            assert resp.status == 200
            assert "text/html" in (resp.headers.get("Content-Type") or "")
            assert "ClipForge Studio" in resp.read().decode("utf-8")

        with urllib.request.urlopen(f"{base}/assets/app.js", timeout=5) as resp:
            assert resp.status == 200
            assert "javascript" in (resp.headers.get("Content-Type") or "")
            assert "console.log('ok')" in resp.read().decode("utf-8")

        with urllib.request.urlopen(f"{base}/api/health", timeout=5) as resp:
            assert resp.status == 200
            assert json.loads(resp.read().decode("utf-8"))["ok"] is True

        # Missing static asset returns 404
        with pytest.raises(urllib.error.HTTPError) as missing_exc:
            urllib.request.urlopen(f"{base}/assets/missing.js", timeout=5)
        assert missing_exc.value.code == 404

        # Cross-origin POST remains blocked with 403
        bad_post = urllib.request.Request(
            f"{base}/api/analytics/sync",
            data=b"{}",
            method="POST",
            headers={"Origin": "https://evil.example"},
        )
        with pytest.raises(urllib.error.HTTPError) as csrf_exc:
            urllib.request.urlopen(bad_post, timeout=5)
        assert csrf_exc.value.code == 403

        # Same-origin POST (matching Host header) succeeds
        same_origin_post = urllib.request.Request(
            f"{base}/api/analytics/sync",
            data=b"{}",
            method="POST",
            headers={"Origin": f"http://127.0.0.1:{server.server_port}"},
        )
        with urllib.request.urlopen(same_origin_post, timeout=5) as resp:
            assert resp.status == 200
    finally:
        server.shutdown()
        server.server_close()


def test_docker_scheduler_tick_runs_once_per_day_for_edit_and_backlog(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "schedule": {
                    "edit_start_time": "00:00",
                    "upload_start_time": "00:00",
                    "upload_interval_minutes": 10,
                    "daily_upload_cap": 6,
                    "timezone": "UTC",
                },
            }
        ),
        encoding="utf-8",
    )
    state_file = tmp_path / "docker_scheduler_state.json"

    slot_mock = MagicMock(executed=False, reason="empty", clip_id=None)
    with (
        patch("scripts.docker_scheduler.run_edit_window", return_value={"executed": True}) as m_edit,
        patch("scripts.docker_scheduler.run_next_upload_slot", return_value=slot_mock) as m_slot,
        patch("scripts.docker_scheduler.check_backlog_and_alert", return_value=([], None)) as m_backlog,
    ):
        first = run_scheduler_tick(cfg_file, state_file, dry_run=True)
        second = run_scheduler_tick(cfg_file, state_file, dry_run=True)

    assert m_edit.call_count == 1
    assert m_backlog.call_count == 1
    # Upload slot respects upload_interval_minutes and does not re-fire immediately
    assert m_slot.call_count == 1
    assert "edit_window" in first["actions"]
    assert "upload_slot" in first["actions"]
    assert "backlog_check" in first["actions"]
    assert second["actions"] == []
    saved = json.loads(state_file.read_text(encoding="utf-8"))
    assert saved["last_edit_date"] == datetime.now(timezone.utc).date().isoformat()
