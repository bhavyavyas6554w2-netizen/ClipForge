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


def test_doctor_asset_parity_placeholder_detection_and_oauth_hygiene(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_minimal_repo(tmp_path)
    for k in (
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "INSTAGRAM_ACCESS_TOKEN",
        "FACEBOOK_ACCESS_TOKEN",
        "GMAIL_ALERT_EMAIL",
        "GMAIL_APP_PASSWORD",
    ):
        monkeypatch.delenv(k, raising=False)

    # Enable background music in config.json with 1 missing track
    (tmp_path / "config.json").write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "editor": {
                    "subtitles": {"fonts_dir": "assets/fonts"},
                    "music": {
                        "enabled": True,
                        "source": "local_or_drive",
                        "local_music_dir": "assets/music",
                        "tracks": [{"id": "t1", "filename": "missing_track.mp3", "enabled": True}],
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    # Provide a valid model & cached font, omit music file, put placeholder in .env, and expired token without refresh
    model_file = tmp_path / "assets" / "models" / "blaze_face_short_range.tflite"
    model_file.parent.mkdir(parents=True, exist_ok=True)
    model_file.write_bytes(b"\x00" * 12_000)

    font_file = tmp_path / "assets" / "fonts" / "montserrat-700.ttf"
    font_file.parent.mkdir(parents=True, exist_ok=True)
    font_file.write_bytes(b"\x00\x01\x00\x00" + b"\x00" * 64)

    placeholder_val = "your_gemini_key_here"
    (tmp_path / ".env").write_text(
        f"GEMINI_API_KEY={placeholder_val}\nOPENAI_API_KEY=changeme\n",
        encoding="utf-8",
    )

    secret_access = "ya29." + "VerySecretExpiredAccessToken99999"
    (tmp_path / "token.json").write_text(
        json.dumps({"token": secret_access, "expiry": "2020-01-01T00:00:00Z"}),
        encoding="utf-8",
    )

    with patch("clipforge.doctor.shutil.which", return_value=None):
        report = run_doctor(repo_root=tmp_path, include_process_env=False)

    rendered = format_doctor_report(report, use_color=False)
    assert placeholder_val not in rendered
    assert secret_access not in rendered

    by_name = {c.name: c for c in report.checks}
    assert by_name["Assets: Facecam Model"].status == "PASS"
    assert by_name["Assets: Subtitle Fonts"].status == "PASS"
    assert by_name["Assets: Background Music"].status == "WARN"
    assert by_name["Env Placeholder Hygiene"].status == "WARN"
    assert "GEMINI_API_KEY" in by_name["Env Placeholder Hygiene"].summary
    assert "OPENAI_API_KEY" in by_name["Env Placeholder Hygiene"].summary
    assert by_name["Accounts & OAuth Hygiene"].status == "WARN"
    assert "refresh_token" in by_name["Accounts & OAuth Hygiene"].summary

    env_map = {item.name: item.status for item in report.env_vars}
    assert env_map["GEMINI_API_KEY"] == "MISSING"
    assert env_map["OPENAI_API_KEY"] == "MISSING"

    # Now add a refresh_token to token.json and a local music file -> Asset & OAuth checks turn PASS
    music_file = tmp_path / "assets" / "music" / "missing_track.mp3"
    music_file.parent.mkdir(parents=True, exist_ok=True)
    music_file.write_bytes(b"ID3" + b"\x00" * 32)
    (tmp_path / "token.json").write_text(
        json.dumps({"token": secret_access, "refresh_token": "1//refresh_secret_abc", "expiry": "2020-01-01T00:00:00Z"}),
        encoding="utf-8",
    )
    with patch("clipforge.doctor.shutil.which", return_value=None):
        report_ok = run_doctor(repo_root=tmp_path, include_process_env=False)
    by_name_ok = {c.name: c for c in report_ok.checks}
    assert by_name_ok["Assets: Background Music"].status == "PASS"
    assert by_name_ok["Accounts & OAuth Hygiene"].status == "PASS"
    assert "refresh_secret_abc" not in format_doctor_report(report_ok, use_color=False)
