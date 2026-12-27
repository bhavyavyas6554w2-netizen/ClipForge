"""Unit tests for Manual Single-Video Clipping Mode (CLI, URL validation, overrides, workflow)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from clipforge.cli import main as cli_main
from clipforge.config import load_config
from clipforge.editor.pipeline import EditedClipResult
from clipforge.manual import (
    extract_video_id_from_url,
    merge_manual_style_overrides,
    run_manual_clip,
    validate_manual_video_url,
)
from clipforge.scanner.chunker import ChunkResult
from clipforge.scanner.moment_extractor import ExtractedClip
from clipforge.uploader.models import PlatformUploadResult


def _write_test_config(tmp_path: Path, music_enabled: bool = True) -> Path:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [
                    {
                        "name": "IShowSpeed",
                        "channel_id": "UCWsDFcIhY2DBi3GB5uykGXA",
                        "handle": "@IShowSpeed",
                        "enabled": True,
                    }
                ],
                "download": {
                    "output_dir": str(tmp_path / "downloads"),
                    "chunks_dir": str(tmp_path / "chunks"),
                },
                "moments": {
                    "clips_dir": str(tmp_path / "aclips"),
                    "min_clip_seconds": 20.0,
                    "max_clip_seconds": 60.0,
                    "target_clip_seconds": 45.0,
                    "clip_history_file": str(tmp_path / "clip_history.json"),
                },
                "editor": {
                    "output_dir": str(tmp_path / "cclips"),
                    "facecam": {
                        "enabled": True,
                        "layout": "round",
                        "position": "top_right",
                        "x_offset": 120,
                        "y_offset": 90,
                    },
                    "subtitles": {
                        "enabled": True,
                        "font": "Montserrat Captions",
                        "position": "custom",
                        "x_percent": 30,
                        "y_percent": 75,
                    },
                    "branding": {
                        "enabled": True,
                        "brand_text": "ClipForge",
                        "watermark_position": "custom",
                        "watermark_x_percent": 20,
                        "watermark_y_percent": 15,
                    },
                    "music": {
                        "enabled": music_enabled,
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    return cfg_path


def _make_extracted_clip(tmp_path: Path, clip_id: str, score: float) -> ExtractedClip:
    mp4 = tmp_path / f"{clip_id}.mp4"
    meta = tmp_path / f"{clip_id}.json"
    mp4.write_bytes(b"raw-mp4")
    meta.write_text(json.dumps({"clip_id": clip_id, "hook_title": f"Hook {clip_id}"}), encoding="utf-8")
    return ExtractedClip(
        clip_id=clip_id,
        clip_path=mp4,
        metadata_path=meta,
        channel_name="Manual",
        channel_id="manual",
        video_id="dQw4w9WgXcQ",
        video_title="Sample",
        source_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        chunk_filename="dQw4w9WgXcQ.mp4",
        start_seconds=5.0,
        end_seconds=35.0,
        duration_seconds=30.0,
        audio_score=0.8,
        speech_score=0.7,
        llm_score=score,
        composite_score=score,
        scoring_mode="hybrid_llm",
        hook_title=f"Hook {clip_id}",
        reason="Peak reaction",
        tags=["gaming"],
        language="en",
        transcript="Wait what just happened",
        words=[],
        created_at="2026-12-20T00:00:00+00:00",
    )


def test_manual_url_validation_and_injection_blocking() -> None:
    for ok_url in [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
        "https://youtu.be/dQw4w9WgXcQ?si=AbCd_12",
        "https://www.youtube.com/shorts/dQw4w9WgXcQ",
        "https://www.twitch.tv/videos/123456789",
        "http://example.com/media/video.mp4",
    ]:
        assert validate_manual_video_url(ok_url) == ok_url

    for bad_url in [
        "",
        "   ",
        "-v",
        "--exec=calc",
        "file:///etc/passwd",
        "ftp://example.com/video.mp4",
        "javascript:alert(1)",
        "https://user:pass@youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com/watch?v=abc;rm -rf /",
        "https://youtube.com/watch?v=abc|id",
        "https://youtube.com/watch?v=$(whoami)",
        "https://youtube.com/watch?v=`id`",
        "https://youtube.com/watch?v=abc&&whoami",
        "https://youtube.com/watch?v=abc\nX-Injected: 1",
        "https://youtube.com/watch?v=abc 'quoted'",
        "http://127.0.0.1:8080/vid.mp4",
        "http://localhost/vid.mp4",
        "http://169.254.169.254/latest/meta-data",
    ]:
        with pytest.raises(ValueError):
            validate_manual_video_url(bad_url)


def test_extract_video_id_from_url() -> None:
    assert extract_video_id_from_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10s") == "dQw4w9WgXcQ"
    assert extract_video_id_from_url("https://youtu.be/AbCdEf12345?si=test") == "AbCdEf12345"
    assert extract_video_id_from_url("https://www.youtube.com/shorts/XyZ_9876543") == "XyZ_9876543"
    assert extract_video_id_from_url("https://www.youtube.com/live/LiveId12345") == "LiveId12345"
    assert extract_video_id_from_url("https://www.twitch.tv/videos/123456") is None


def test_merge_manual_style_overrides_string_file_and_whitelist(tmp_path: Path) -> None:
    cfg = load_config(_write_test_config(tmp_path, music_enabled=True))
    assert cfg.editor is not None

    override_payload = {
        "brand_name": "ManualBrand",
        "channels": [],
        "schedule": {"daily_upload_cap": 99},
        "editor": {
            "output_dir": str(tmp_path / "hijack_dir"),
            "fps": 60,
            "music": {"enabled": True},
            "facecam": {
                "layout": "top_half",
                "split_ratio": 0.4,
                "position": "bottom_left",
            },
            "subtitles": {
                "font": "Cinzel",
                "size": 72,
                "position": "top",
                "animation": "active_word_pop",
                "filter": "soft_white_glow",
                "primary_color": "#f8fafc",
                "fonts_dir": str(tmp_path / "hijack_fonts"),
            },
            "branding": {
                "watermark_position": "bottom_right",
                "end_card_enabled": False,
            },
        },
    }

    merged_from_str = merge_manual_style_overrides(cfg, json.dumps(override_payload))
    assert merged_from_str.brand_name == "ManualBrand"
    assert len(merged_from_str.channels) == 1
    assert merged_from_str.editor is not None
    assert merged_from_str.editor.output_dir == cfg.editor.output_dir
    assert merged_from_str.editor.fps == 60
    assert merged_from_str.editor.facecam.layout == "top_half"
    assert merged_from_str.editor.facecam.split_ratio == 0.4
    assert merged_from_str.editor.facecam.position == "bottom_left"
    assert merged_from_str.editor.facecam.x_offset is None
    assert merged_from_str.editor.subtitles.font == "Cinzel"
    assert merged_from_str.editor.subtitles.size == 72
    assert merged_from_str.editor.subtitles.position == "top"
    assert merged_from_str.editor.subtitles.x_percent is None
    assert merged_from_str.editor.subtitles.y_percent is None
    assert merged_from_str.editor.subtitles.primary_color == "#F8FAFC"
    assert merged_from_str.editor.subtitles.fonts_dir == cfg.editor.subtitles.fonts_dir
    assert merged_from_str.editor.branding.brand_text == "ManualBrand"
    assert merged_from_str.editor.branding.watermark_position == "bottom_right"
    assert merged_from_str.editor.branding.watermark_x_percent is None
    assert merged_from_str.editor.branding.end_card_enabled is False

    override_file = tmp_path / "override.json"
    override_file.write_text(
        json.dumps({"subtitles": {"font": "Anton"}, "facecam": {"layout": "square"}}),
        encoding="utf-8",
    )
    merged_from_file = merge_manual_style_overrides(cfg, str(override_file))
    assert merged_from_file.editor is not None
    assert merged_from_file.editor.subtitles.font == "Anton"
    assert merged_from_file.editor.facecam.layout == "square"

    with pytest.raises(FileNotFoundError):
        merge_manual_style_overrides(cfg, str(tmp_path / "missing_override.json"))


def test_manual_cli_parsing_no_music_and_bypass_channels_schedule(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg_path = _write_test_config(tmp_path, music_enabled=True)
    out_dir = tmp_path / "manual_out"
    downloaded_mp4 = tmp_path / "downloads" / "manual" / "dQw4w9WgXcQ.mp4"
    downloaded_mp4.parent.mkdir(parents=True, exist_ok=True)
    downloaded_mp4.write_bytes(b"source")

    c1 = _make_extracted_clip(tmp_path, "clip_low", 0.55)
    c2 = _make_extracted_clip(tmp_path, "clip_best", 0.92)
    c3 = _make_extracted_clip(tmp_path, "clip_mid", 0.78)

    captured_editor_cfgs: list[object] = []
    captured_moments_cfgs: list[object] = []

    def _fake_extract(*args: object, **kwargs: object) -> list[ExtractedClip]:
        captured_moments_cfgs.append(kwargs["moments_cfg"])
        return [c1, c2, c3]

    def _fake_edit(
        clip_path: Path,
        editor_cfg: object,
        metadata_path: Path | None = None,
        output_dir: Path | None = None,
        **kwargs: object,
    ) -> EditedClipResult:
        captured_editor_cfgs.append((editor_cfg, kwargs.get("upload_to_drive")))
        dest = Path(output_dir or tmp_path)
        dest.mkdir(parents=True, exist_ok=True)
        out_mp4 = dest / f"{clip_path.stem}_edited.mp4"
        out_meta = dest / f"{clip_path.stem}_edited.json"
        out_mp4.write_bytes(b"edited")
        out_meta.write_text("{}", encoding="utf-8")
        return EditedClipResult(
            clip_id=clip_path.stem,
            source_clip_path=clip_path,
            output_path=out_mp4,
            metadata_path=out_meta,
            channel_name="Manual",
            hook_title="Test",
            width=1080,
            height=1920,
            duration_seconds=30.0,
            facecam_detected=True,
            facecam_layout=editor_cfg.facecam.layout,  # type: ignore[attr-defined]
            subtitle_font=editor_cfg.subtitles.font,  # type: ignore[attr-defined]
            subtitle_animation=editor_cfg.subtitles.animation,  # type: ignore[attr-defined]
            subtitle_filter=editor_cfg.subtitles.filter,  # type: ignore[attr-defined]
            word_count=12,
            end_card_applied=True,
            drive_video_file_id=None,
        )

    override_json = json.dumps(
        {
            "subtitles": {"font": "Cinzel", "size": 64},
            "facecam": {"layout": "square"},
            "editor": {"music": {"enabled": True}},
        }
    )

    with (
        patch("clipforge.manual.download_video", return_value=downloaded_mp4) as mock_dl,
        patch(
            "clipforge.manual.split_into_chunks",
            return_value=ChunkResult(
                source_path=downloaded_mp4,
                duration_seconds=120.0,
                chunks=[downloaded_mp4],
                was_split=False,
            ),
        ),
        patch("clipforge.manual.extract_best_moments", side_effect=_fake_extract),
        patch("clipforge.manual.edit_clip", side_effect=_fake_edit),
        patch("clipforge.manual.upload_to_youtube_shorts") as mock_yt,
    ):
        rc = cli_main(
            [
                "--config",
                str(cfg_path),
                "manual",
                "--url",
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "--max-clips",
                "2",
                "--min-duration",
                "25",
                "--max-duration",
                "55",
                "--config-override",
                override_json,
                "--no-music",
                "--skip-dedup",
                "--output-dir",
                str(out_dir),
            ]
        )

    assert rc == 0
    mock_dl.assert_called_once()
    mock_yt.assert_not_called()

    report = json.loads(capsys.readouterr().out)
    assert report["video_id"] == "dQw4w9WgXcQ"
    assert report["no_music"] is True
    assert report["skip_dedup"] is True
    assert report["auto_upload"] is False
    assert report["candidates_extracted"] == 3
    assert len(report["edited_clips"]) == 2
    assert [c["clip_id"] for c in report["edited_clips"]] == ["clip_best", "clip_mid"]

    assert len(captured_moments_cfgs) == 1
    m_cfg = captured_moments_cfgs[0]
    assert m_cfg.min_clip_seconds == 25.0  # type: ignore[attr-defined]
    assert m_cfg.max_clip_seconds == 55.0  # type: ignore[attr-defined]
    assert m_cfg.deduplicate_clips is False  # type: ignore[attr-defined]

    assert len(captured_editor_cfgs) == 2
    for ed_cfg, up_flag in captured_editor_cfgs:
        assert ed_cfg.music.enabled is False  # type: ignore[attr-defined]
        assert ed_cfg.subtitles.font == "Cinzel"  # type: ignore[attr-defined]
        assert ed_cfg.facecam.layout == "square"  # type: ignore[attr-defined]
        assert up_flag is False


def test_manual_drive_missing_credentials_graceful_and_auto_upload(tmp_path: Path) -> None:
    cfg = load_config(_write_test_config(tmp_path, music_enabled=True))
    downloaded_mp4 = tmp_path / "downloads" / "manual" / "AbCdEf12345.mp4"
    downloaded_mp4.parent.mkdir(parents=True, exist_ok=True)
    downloaded_mp4.write_bytes(b"source")
    raw_clip = _make_extracted_clip(tmp_path, "clip_01", 0.88)

    def _fake_edit(
        clip_path: Path,
        editor_cfg: object,
        output_dir: Path | None = None,
        upload_to_drive: bool = False,
        **kwargs: object,
    ) -> EditedClipResult:
        dest = Path(output_dir or tmp_path)
        dest.mkdir(parents=True, exist_ok=True)
        out_mp4 = dest / f"{clip_path.stem}_edited.mp4"
        out_meta = dest / f"{clip_path.stem}_edited.json"
        out_mp4.write_bytes(b"edited")
        out_meta.write_text(json.dumps({"clip_id": clip_path.stem, "hook_title": "Clutch"}), encoding="utf-8")
        return EditedClipResult(
            clip_id=clip_path.stem,
            source_clip_path=clip_path,
            output_path=out_mp4,
            metadata_path=out_meta,
            channel_name="Manual",
            hook_title="Clutch",
            width=1080,
            height=1920,
            duration_seconds=30.0,
            facecam_detected=False,
            facecam_layout="none",
            subtitle_font="Montserrat Captions",
            subtitle_animation="karaoke_color_fill",
            subtitle_filter="thick_outer_stroke",
            word_count=8,
            end_card_applied=True,
            drive_video_file_id="drive_vid_1" if upload_to_drive else None,
        )

    with (
        patch("clipforge.manual.download_video", return_value=downloaded_mp4),
        patch(
            "clipforge.manual.split_into_chunks",
            return_value=ChunkResult(
                source_path=downloaded_mp4,
                duration_seconds=45.0,
                chunks=[downloaded_mp4],
                was_split=False,
            ),
        ),
        patch("clipforge.manual.extract_best_moments", return_value=[raw_clip]),
        patch("clipforge.manual.edit_clip", side_effect=_fake_edit),
        patch(
            "clipforge.manual.GoogleDriveClient.from_config",
            side_effect=FileNotFoundError("credentials.json missing"),
        ),
    ):
        report_no_creds = run_manual_clip(
            cfg,
            "https://youtu.be/AbCdEf12345",
            upload_drive=True,
            auto_upload=False,
            output_dir=tmp_path / "manual_local",
        )

    assert report_no_creds.drive_requested is True
    assert report_no_creds.drive_status == "skipped_no_credentials"
    assert report_no_creds.drive_uploaded_count == 0
    assert len(report_no_creds.edited_clips) == 1
    assert Path(report_no_creds.edited_clips[0]["output_path"]).is_file()

    fake_drive = MagicMock()
    yt_result = PlatformUploadResult(
        platform="youtube",
        clip_id="clip_01",
        success=True,
        dry_run=False,
        remote_id="yt_123",
        remote_url="https://youtube.com/shorts/yt_123",
        status="uploaded",
    )
    with (
        patch("clipforge.manual.download_video", return_value=downloaded_mp4),
        patch(
            "clipforge.manual.split_into_chunks",
            return_value=ChunkResult(
                source_path=downloaded_mp4,
                duration_seconds=45.0,
                chunks=[downloaded_mp4],
                was_split=False,
            ),
        ),
        patch("clipforge.manual.extract_best_moments", return_value=[raw_clip]),
        patch("clipforge.manual.edit_clip", side_effect=_fake_edit),
        patch("clipforge.manual.upload_to_youtube_shorts", return_value=yt_result) as mock_yt,
    ):
        report_with_drive = run_manual_clip(
            cfg,
            "https://youtu.be/AbCdEf12345",
            upload_drive=True,
            auto_upload=True,
            drive_client=fake_drive,
            output_dir=tmp_path / "manual_drive",
        )

    assert report_with_drive.drive_status == "uploaded"
    assert report_with_drive.drive_uploaded_count == 1
    mock_yt.assert_called_once()
    assert len(report_with_drive.youtube_uploads) == 1
    assert report_with_drive.youtube_uploads[0]["remote_id"] == "yt_123"


def test_manual_cli_blocks_unsafe_url_and_python_m_entrypoint(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg_path = _write_test_config(tmp_path)
    with patch("clipforge.manual.download_video") as mock_dl:
        rc = cli_main(
            [
                "--config",
                str(cfg_path),
                "manual",
                "--url",
                "https://youtube.com/watch?v=abc;rm -rf /",
            ]
        )
    assert rc == 1
    mock_dl.assert_not_called()
    assert "Manual clip error:" in capsys.readouterr().err

    proc = subprocess.run(
        [sys.executable, "-m", "clipforge", "manual", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "--no-music" in proc.stdout
    assert "--config-override" in proc.stdout


def test_manual_clip_workflow_yaml_and_security() -> None:
    wf_path = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "manual-clip.yml"
    assert wf_path.is_file()
    raw = wf_path.read_text(encoding="utf-8")

    # Confirm YAML syntax if PyYAML is installed, plus structural assertions
    try:
        import yaml  # type: ignore[import-untyped]

        parsed = yaml.safe_load(raw)
        assert isinstance(parsed, dict)
        # PyYAML 1.1 parses bare `on` as boolean True
        on_section = parsed.get("on") if "on" in parsed else parsed.get(True)
        assert isinstance(on_section, dict)
        assert set(on_section.keys()) == {"workflow_dispatch"}
        inputs = on_section["workflow_dispatch"]["inputs"]
        for req_input in (
            "video_url",
            "max_clips",
            "min_duration",
            "max_duration",
            "style_overrides_json",
            "upload_to_drive",
            "auto_upload_youtube",
        ):
            assert req_input in inputs
        assert parsed.get("permissions") == {"contents": "read"}

        jobs = parsed["jobs"]
        for job in jobs.values():
            for step in job.get("steps", []):
                run_script = step.get("run", "")
                if run_script:
                    assert "${{" not in run_script, f"Expression injection risk in run block: {run_script}"
    except ImportError:
        assert "workflow_dispatch:" in raw
        assert "permissions:\n  contents: read" in raw

    # Always verify no ${{ inputs.* }} or ${{ secrets.* }} appear on non-env lines
    for line in raw.splitlines():
        if re.search(r"\$\{\{\s*(?:inputs|secrets)\.", line):
            assert ":" in line and not line.strip().startswith(("run:", "- run:", "echo ", "python "))
    assert "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2" in raw
    assert "if-no-files-found: ignore" in raw
    assert "retention-days: 3" in raw
    assert "if: always()" in raw


def test_manual_cli_music_whisper_privacy_flags_and_lazy_cli_startup(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """BUG-08 & BUG-04 regressions: --music/--no-no-music/--whisper-model/--privacy-status & lightweight CLI import."""
    cfg_path = _write_test_config(tmp_path, music_enabled=True)
    raw_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    raw_cfg["moments"]["whisper_language"] = "en"
    cfg_path.write_text(json.dumps(raw_cfg), encoding="utf-8")

    # Override supports uploader.youtube_privacy_status
    loaded = load_config(config_path=cfg_path)
    merged = merge_manual_style_overrides(
        loaded,
        json.dumps({"uploader": {"youtube_privacy_status": "private"}}),
    )
    assert merged.uploader is not None
    assert merged.uploader.youtube_privacy_status == "private"

    vod = tmp_path / "downloads" / "sample.mp4"
    vod.parent.mkdir(parents=True, exist_ok=True)
    vod.write_bytes(b"vod")
    chunk = tmp_path / "chunks" / "manual" / "sample_part000.mp4"
    chunk.parent.mkdir(parents=True, exist_ok=True)
    chunk.write_bytes(b"chunk")
    raw_clip = tmp_path / "raw_1.mp4"
    raw_meta = tmp_path / "raw_1.json"
    raw_clip.write_bytes(b"raw")
    raw_meta.write_text("{}", encoding="utf-8")
    edited_out = tmp_path / "manual_out" / "m1_edited.mp4"
    edited_meta = tmp_path / "manual_out" / "m1_edited.json"
    edited_out.parent.mkdir(parents=True, exist_ok=True)
    edited_out.write_bytes(b"edited")
    edited_meta.write_text("{}", encoding="utf-8")

    seen: dict[str, object] = {}

    def _fake_extract(chunk_path: Path, moments_cfg: object, **_kwargs: object) -> list[ExtractedClip]:
        seen["whisper_model"] = getattr(moments_cfg, "whisper_model", None)
        return [_make_extracted_clip(tmp_path, "m1", 0.9)]

    def _fake_edit(*, editor_cfg: object, clip_path: Path, **_kwargs: object) -> EditedClipResult:
        seen["music_enabled"] = getattr(getattr(editor_cfg, "music", None), "enabled", None)
        return EditedClipResult(
            clip_id="m1",
            source_clip_path=clip_path,
            output_path=edited_out,
            metadata_path=edited_meta,
            channel_name="Manual",
            hook_title="Test",
            width=1080,
            height=1920,
            duration_seconds=25.0,
            facecam_detected=False,
            facecam_layout="none",
            subtitle_font="Montserrat Captions",
            subtitle_animation="karaoke_color_fill",
            subtitle_filter="thick_outer_stroke",
            word_count=5,
            end_card_applied=False,
        )

    def _fake_yt_upload(*, uploader_cfg: object, **_kwargs: object) -> PlatformUploadResult:
        seen["privacy_status"] = getattr(uploader_cfg, "youtube_privacy_status", None)
        return PlatformUploadResult(
            platform="youtube",
            clip_id="m1",
            success=True,
            dry_run=False,
            remote_id="yt1",
            remote_url="https://youtube.com/shorts/yt1",
            status="uploaded",
        )

    with (
        patch("clipforge.manual.download_video", return_value=vod),
        patch(
            "clipforge.manual.split_into_chunks",
            return_value=ChunkResult(source_path=vod, duration_seconds=25.0, chunks=[chunk], was_split=False),
        ),
        patch("clipforge.manual.get_video_duration", return_value=25.0),
        patch("clipforge.manual.extract_best_moments", side_effect=_fake_extract),
        patch("clipforge.manual.edit_clip", side_effect=_fake_edit),
        patch("clipforge.manual.upload_to_youtube_shorts", side_effect=_fake_yt_upload),
    ):
        rc = cli_main(
            [
                "--config",
                str(cfg_path),
                "manual",
                "--url",
                "https://youtu.be/dQw4w9WgXcQ",
                "--no-no-music",
                "--whisper-model",
                "tiny",
                "--privacy-status",
                "private",
                "--auto-upload",
                "--output-dir",
                str(tmp_path / "manual_out"),
            ]
        )

    assert rc == 0
    report = json.loads(capsys.readouterr().out)
    assert report["no_music"] is False
    assert seen["music_enabled"] is True
    assert seen["whisper_model"] == "tiny"
    assert seen["privacy_status"] == "private"

    # BUG-04: importing clipforge.cli in a clean Python process does NOT eagerly import cv2 or mediapipe
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, clipforge.cli; assert 'cv2' not in sys.modules and 'mediapipe' not in sys.modules",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
