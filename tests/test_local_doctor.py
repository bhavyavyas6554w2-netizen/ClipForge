"""Unit tests for System Doctor, secret-safe output, CLI wiring, and launcher/installer hygiene."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from clipforge.cli import main as cli_main
from clipforge.doctor import format_doctor_report, run_doctor


def _write_minimal_repo(root: Path, *, with_venv: bool = True, with_web_modules: bool = True) -> None:
    (root / "config.json").write_text(json.dumps({"brand_name": "ClipForge", "channels": []}), encoding="utf-8")
    (root / ".env.example").write_text(
        "LLM_PROVIDER=auto\nGEMINI_API_KEY=\n# OPENAI_API_KEY=\nGMAIL_APP_PASSWORD=\n",
        encoding="utf-8",
    )
    (root / "web").mkdir(parents=True, exist_ok=True)
    (root / "web" / "package.json").write_text('{"name": "clipforge-studio"}', encoding="utf-8")
    if with_web_modules:
        (root / "web" / "node_modules").mkdir(parents=True, exist_ok=True)
    if with_venv:
        if sys.platform == "win32":
            py_path = root / ".venv" / "Scripts" / "python.exe"
        else:
            py_path = root / ".venv" / "bin" / "python"
        py_path.parent.mkdir(parents=True, exist_ok=True)
        py_path.write_text("", encoding="utf-8")


def test_doctor_never_leaks_secrets_in_text_or_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_minimal_repo(tmp_path)

    secret_gemini = "AIza" + "SyFakeDoctorSecretKey9876543210abcd"
    secret_openai = "sk-" + "DoctorSecretOpenAI1234567890abcdef"
    secret_gmail = "doctor-super-secret-gmail-app-pw"
    secret_custom = "custom-token-xyz-999888777"

    (tmp_path / ".env").write_text(
        "\n".join(
            [
                "LLM_PROVIDER=auto",
                f"GEMINI_API_KEY={secret_gemini}",
                f'OPENAI_API_KEY="{secret_openai}"',
                f"GMAIL_APP_PASSWORD={secret_gmail}",
                "DEEPSEEK_API_KEY=",
                f"UNLISTED_TOKEN={secret_custom}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-" + "EnvDoctorSecret1234567890")

    def fake_which(name: str) -> str | None:
        return f"/usr/bin/{name}"

    def fake_run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        joined = " ".join(cmd)
        if "-c" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="3.12.10|\n", stderr="")
        if "-encoders" in joined:
            return subprocess.CompletedProcess(cmd, 0, stdout=" V..... h264_nvenc           NVIDIA NVENC\n", stderr="")
        if "h264_nvenc" in joined:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if "node" in cmd[0]:
            return subprocess.CompletedProcess(cmd, 0, stdout="v22.12.0\n", stderr="")
        if "npm" in cmd[0]:
            return subprocess.CompletedProcess(cmd, 0, stdout="10.9.0\n", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="ffmpeg version 7.1\n", stderr="")

    with (
        patch("clipforge.doctor.shutil.which", side_effect=fake_which),
        patch("clipforge.doctor.subprocess.run", side_effect=fake_run),
    ):
        report = run_doctor(repo_root=tmp_path, include_process_env=True)

    rendered = format_doctor_report(report, use_color=False)
    json_rendered = json.dumps(report.to_dict(), indent=2)

    for output in (rendered, json_rendered):
        assert secret_gemini not in output
        assert secret_openai not in output
        assert secret_gmail not in output
        assert secret_custom not in output
        assert "EnvDoctorSecret" not in output

    env_map = {item.name: item.status for item in report.env_vars}
    assert env_map["GEMINI_API_KEY"] == "SET"
    assert env_map["OPENAI_API_KEY"] == "SET"
    assert env_map["GMAIL_APP_PASSWORD"] == "SET"
    assert env_map["UNLISTED_TOKEN"] == "SET"
    assert env_map["DEEPSEEK_API_KEY"] == "MISSING"
    assert "h264_nvenc" in report.nvenc_encoders
    assert report.ok is True


def test_doctor_detects_missing_ffmpeg_venv_and_web_deps(tmp_path: Path) -> None:
    _write_minimal_repo(tmp_path, with_venv=False, with_web_modules=False)

    with patch("clipforge.doctor.shutil.which", return_value=None):
        report = run_doctor(repo_root=tmp_path, include_process_env=False)

    assert report.ok is False
    assert report.fail_count >= 4  # .venv, ffmpeg/ffprobe, node/npm, web/node_modules
    status_by_name = {c.name: c for c in report.checks}
    assert status_by_name["Virtual Environment (.venv)"].status == "FAIL"
    assert status_by_name["FFmpeg & ffprobe"].status == "FAIL"
    assert "winget" in status_by_name["FFmpeg & ffprobe"].fix_hint or "brew" in status_by_name["FFmpeg & ffprobe"].fix_hint or "apt" in status_by_name["FFmpeg & ffprobe"].fix_hint
    assert status_by_name["Node.js & npm"].status == "FAIL"
    assert status_by_name["Web Studio Dependencies"].status == "FAIL"
    assert status_by_name["Environment File (.env)"].status == "WARN"


def test_cli_doctor_handles_missing_config_gracefully(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Even when config.json does not exist, `clipforge doctor` must diagnose it instead of crashing.
    missing_cfg = tmp_path / "config.json"
    with patch("clipforge.doctor.shutil.which", return_value=None):
        rc = cli_main(["--config", str(missing_cfg), "doctor", "--json"])
    assert rc == 1
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["ok"] is False
    assert any(c["name"] == "Pipeline Config (config.json)" and c["status"] == "FAIL" for c in payload["checks"])


def test_installer_and_launcher_files_are_valid_and_gitignore_protected() -> None:
    root = Path(__file__).resolve().parent.parent

    required_files = [
        root / "clipforge" / "doctor.py",
        root / "scripts" / "local_doctor.py",
        root / "scripts" / "launch_studio.py",
        root / "install.bat",
        root / "install.sh",
        root / "ClipForge.bat",
        root / "start_clipforge.sh",
        root / "installer" / "ClipForgeSetup.iss",
        root / "installer" / "build_installer.bat",
        root / "docs" / "LOCAL_SETUP.md",
    ]
    for path in required_files:
        assert path.is_file(), f"Missing deliverable: {path}"

    # Shell scripts must use LF line endings for macOS/Linux compatibility
    for sh_file in (root / "install.sh", root / "start_clipforge.sh"):
        raw = sh_file.read_bytes()
        assert b"\r\n" not in raw, f"{sh_file.name} must use LF line endings"
        assert raw.startswith(b"#!/usr/bin/env bash\n")

    # .gitignore must block dist/ and *.exe installer binaries
    gitignore = (root / ".gitignore").read_text(encoding="utf-8")
    assert "dist/" in gitignore
    assert "*.exe" in gitignore

    # Inno Setup script must not bundle secrets and must reference real files
    iss_text = (root / "installer" / "ClipForgeSetup.iss").read_text(encoding="utf-8")
    assert "OutputDir=..\\dist" in iss_text
    assert "OutputBaseFilename=ClipForge-Setup" in iss_text
    assert "--studio" in iss_text
    assert "install.bat" in iss_text
    assert "uninsneveruninstall" in iss_text
