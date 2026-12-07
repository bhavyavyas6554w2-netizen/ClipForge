"""Tests for ClipForge Phase 1-2 quick fixes & Phase 3 (facecam, subtitles, branding, Cclips)."""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from clipforge.config import (
    BrandingConfig,
    DownloadConfig,
    DriveConfig,
    EditorConfig,
    FacecamConfig,
    FreeLLMConfig,
    MomentsConfig,
    SubtitlesConfig,
    load_config,
)
from clipforge.editor.facecam import (
    SUPPORTED_LAYOUTS,
    DetectedFaceBox,
    detect_facecam_region,
    normalize_facecam_layout,
)
from clipforge.editor.fonts import SUPPORTED_FONT_NAMES, resolve_font
from clipforge.editor.pipeline import edit_clip, probe_video_info, upload_edited_clip_to_cclips
from clipforge.editor.subtitles import (
    CORE_FILTERS,
    SubtitleWord,
    generate_ass_subtitles,
    group_words_into_lines,
)
from clipforge.scanner.downloader import download_video
from clipforge.scanner.moment_extractor import (
    MomentCandidate,
    score_candidates_with_freellm,
    transcribe_audio_with_words,
)
from clipforge.storage.gdrive import GoogleDriveClient


def _make_landscape_test_mp4(out_path: Path, duration_s: float = 3.0) -> Path:
    """Create a 640x360 landscape MP4 with a distinct top-right facecam box and audio tone."""
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=duration={duration_s}:size=640x360:rate=24",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={duration_s}",
            "-vf",
            "drawbox=x=460:y=20:w=160:h=120:color=blue@0.9:t=fill",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            str(out_path),
        ],
        check=True,
    )
    return out_path


class _StaticTopRightFaceDetector:
    backend_name = "mock_mediapipe"

    def detect(self, rgb_frame: np.ndarray) -> list[DetectedFaceBox]:
        return [DetectedFaceBox(x=505, y=42, width=70, height=70, confidence=0.95)]


class _NoFaceDetector:
    backend_name = "mock_empty"

    def detect(self, rgb_frame: np.ndarray) -> list[DetectedFaceBox]:
        return []


class _JumpingFaceDetector:
    backend_name = "mock_jumping"

    def __init__(self) -> None:
        self._i = 0

    def detect(self, rgb_frame: np.ndarray) -> list[DetectedFaceBox]:
        positions = [(40, 40), (500, 40), (300, 240), (80, 240), (450, 220), (200, 50)]
        x, y = positions[self._i % len(positions)]
        self._i += 1
        return [DetectedFaceBox(x=x, y=y, width=60, height=60, confidence=0.9)]


def test_quick_fixes_downloader_and_moment_extractor(tmp_path: Path) -> None:
    dl_cfg = DownloadConfig(output_dir=tmp_path / "dl", chunks_dir=tmp_path / "ch")
    out_dir = dl_cfg.output_dir / "UC1"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "vid1.mp4").write_bytes(b"data")

    captured_opts: dict = {}

    class FakeYDL:
        def __init__(self, opts: dict) -> None:
            captured_opts.update(opts)

        def __enter__(self) -> FakeYDL:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, url: str, download: bool = False) -> dict:
            return {"id": "vid1", "ext": "mp4"}

    with patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeYDL):
        download_video("https://www.youtube.com/watch?v=vid1", dl_cfg, channel_id="UC1")

    assert captured_opts.get("js_runtimes") == {"node": {}}
    assert "vcodec:h264" in captured_opts.get("format_sort", [])
    assert "lang" in captured_opts.get("format_sort", [])
    assert "avc1" in captured_opts.get("format", "")

    # FreeLLMAPI read timeout >= 90s even if config passes 30s
    cand = MomentCandidate(
        candidate_id="cand_001",
        start_seconds=0.0,
        end_seconds=20.0,
        duration_seconds=20.0,
        audio_score=0.8,
        speech_score=0.7,
        transcript="Let's go!",
    )
    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {"scores": [{"candidate_id": "cand_001", "score": 0.9, "hook_title": "Go", "reason": "Hype"}]}
                    )
                }
            }
        ]
    }
    with patch("clipforge.scanner.moment_extractor.requests.post", return_value=fake_resp) as mock_post:
        score_candidates_with_freellm(
            [cand],
            FreeLLMConfig(api_key="k", base_url="https://example.com/v1", timeout_seconds=30),
        )
    assert mock_post.call_args.kwargs["timeout"] >= 90

    # WhisperModel enforces device="cpu", compute_type="int8", cpu_threads=2
    moments_cfg = MomentsConfig(clips_dir=tmp_path / "aclips")
    with patch("clipforge.scanner.moment_extractor.WhisperModel") as mock_wm:
        mock_wm.return_value.transcribe.return_value = ([], SimpleNamespace(language="en"))
        transcribe_audio_with_words(
            wav_path=tmp_path / "unused.wav",
            moments_cfg=moments_cfg,
            audio_array=np.zeros(1600, dtype=np.float32),
        )
    mock_wm.assert_called_once_with("base", device="cpu", compute_type="int8", cpu_threads=2)


def test_config_loads_phase3_editor_section(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "editor": {
                    "output_dir": "temp/cclips",
                    "facecam": {"layout": "left_split", "radius": 16, "size_ratio": 0.3, "position": "bottom_left"},
                    "subtitles": {"font": "Cinzel", "animation": "active_word_pop", "filter": "deep_glow"},
                    "branding": {"end_card_enabled": False},
                },
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(config_path=cfg_path)
    assert cfg.editor is not None
    assert cfg.editor.facecam.layout == "left_split"
    assert cfg.editor.facecam.radius == 16
    assert cfg.editor.subtitles.font == "Cinzel"
    assert cfg.editor.subtitles.animation == "active_word_pop"
    assert cfg.editor.subtitles.filter == "deep_glow"
    assert cfg.editor.branding.end_card_enabled is False


def test_facecam_detection_static_vs_none_vs_moving(tmp_path: Path) -> None:
    vid = _make_landscape_test_mp4(tmp_path / "cam.mp4", duration_s=1.5)
    f_cfg = FacecamConfig(sample_frames=6)

    found = detect_facecam_region(vid, f_cfg, detector=_StaticTopRightFaceDetector())
    assert found.found is True
    assert found.region is not None
    assert found.region.x >= 380
    assert found.region.y <= 80
    assert found.region.width % 2 == 0 and found.region.height % 2 == 0

    none_res = detect_facecam_region(vid, f_cfg, detector=_NoFaceDetector())
    assert none_res.found is False
    assert none_res.region is None

    jump_res = detect_facecam_region(vid, f_cfg, detector=_JumpingFaceDetector())
    assert jump_res.found is False


def test_20_fonts_registry_and_ass_animations_filters(tmp_path: Path) -> None:
    assert len(SUPPORTED_FONT_NAMES) == 20
    assert "Cinzel" in SUPPORTED_FONT_NAMES

    # Mock Google Fonts CSS2 + TTF download for Cinzel
    fake_ttf = b"\x00\x01\x00\x00" + b"\x00" * 2048
    css_resp = MagicMock(status_code=200, text="src: url(https://fonts.gstatic.com/s/cinzel/test.ttf);")
    ttf_resp = MagicMock(status_code=200, content=fake_ttf)
    ttf_resp.raise_for_status.return_value = None

    with patch("clipforge.editor.fonts.requests.get", side_effect=[css_resp, ttf_resp]):
        resolved = resolve_font("Cinzel", weight="bold", fonts_dir=tmp_path / "fonts", allow_download=True)
    assert resolved.preset_name == "Cinzel"
    assert resolved.font_path is not None and resolved.font_path.is_file()
    assert resolved.source == "google_fonts"

    words = [
        SubtitleWord("Wait", 0.1, 0.5),
        SubtitleWord("what", 0.55, 0.9),
        SubtitleWord("just", 0.95, 1.3),
        SubtitleWord("happened?!", 1.35, 1.9),
    ]
    lines = group_words_into_lines(words, max_words_per_line=4)
    assert len(lines) == 1

    animations = [
        "karaoke_color_fill",
        "moving_background_box",
        "active_word_pop",
        "spring_elastic_pop_in",
        "blur_in",
        "mask_slide_up",
        "drop_shadow",
        "thick_outer_stroke",
        "glitch_rgb_split",
        "tracking_expand",
    ]
    for anim in animations:
        for filt in CORE_FILTERS:
            ass_path, needs_vig = generate_ass_subtitles(
                lines=lines,
                out_ass_path=tmp_path / f"{anim}_{filt}.ass",
                subtitles_cfg=SubtitlesConfig(
                    font="Cinzel",
                    animation=anim,
                    filter=filt,
                    fonts_dir=tmp_path / "fonts",
                ),
                resolved_font=resolved,
            )
            content = ass_path.read_text(encoding="utf-8")
            assert "Dialogue:" in content
            assert needs_vig is (filt in {"dark_bottom_vignette", "gradient_overlay"})


def test_edit_clip_all_6_layouts_real_ffmpeg(tmp_path: Path) -> None:
    raw_mp4 = _make_landscape_test_mp4(tmp_path / "raw_clip.mp4", duration_s=1.8)
    raw_meta = tmp_path / "raw_clip.json"
    raw_meta.write_text(
        json.dumps(
            {
                "clip_id": "test_clip_01",
                "channel_name": "IShowSpeed",
                "hook_title": "Crazy reaction",
                "words": [
                    {"word": "Oh", "start": 0.1, "end": 0.4},
                    {"word": "my", "start": 0.42, "end": 0.7},
                    {"word": "god!", "start": 0.72, "end": 1.3},
                ],
            }
        ),
        encoding="utf-8",
    )

    fonts_dir = tmp_path / "fonts"
    fonts_dir.mkdir(parents=True, exist_ok=True)
    base_cfg = EditorConfig(
        output_dir=tmp_path / "cclips",
        target_width=540,
        target_height=960,
        fps=24,
        video_preset="ultrafast",
        facecam=FacecamConfig(enabled=True, layout="round", sample_frames=4),
        subtitles=SubtitlesConfig(
            enabled=True,
            font="Impact",
            size=34,
            animation="karaoke_color_fill",
            filter="dark_bottom_vignette",
            fonts_dir=fonts_dir,
        ),
        branding=BrandingConfig(enabled=True, end_card_enabled=True, end_card_seconds=0.8),
    )

    for layout in SUPPORTED_LAYOUTS:
        assert normalize_facecam_layout(layout) == layout
        cfg_layout = replace(
            base_cfg,
            output_dir=tmp_path / "cclips" / layout,
            facecam=replace(base_cfg.facecam, layout=layout),
        )
        res = edit_clip(
            clip_path=raw_mp4,
            editor_cfg=cfg_layout,
            metadata_path=raw_meta,
            face_detector=_StaticTopRightFaceDetector(),
            allow_font_download=False,
        )
        assert res.output_path.is_file()
        assert res.metadata_path.is_file()
        assert res.facecam_detected is True
        assert res.facecam_layout == layout
        assert res.end_card_applied is True
        w, h, dur, has_audio = probe_video_info(res.output_path)
        assert (w, h) == (540, 960)
        assert dur >= 2.3  # 1.8s clip + 0.8s end card
        assert has_audio is True


def test_edit_clip_no_facecam_and_upload_to_cclips(tmp_path: Path) -> None:
    from tests.test_phase2 import _FakeDriveService

    raw_mp4 = _make_landscape_test_mp4(tmp_path / "nocam.mp4", duration_s=1.5)
    editor_cfg = EditorConfig(
        output_dir=tmp_path / "cclips",
        target_width=540,
        target_height=960,
        fps=24,
        video_preset="ultrafast",
        facecam=FacecamConfig(enabled=True, layout="round", sample_frames=4),
        subtitles=SubtitlesConfig(enabled=False, fonts_dir=tmp_path / "fonts"),
        branding=BrandingConfig(enabled=True, end_card_enabled=False),
    )
    fake_drive = GoogleDriveClient(
        service=_FakeDriveService(),
        config=DriveConfig(credentials_file=tmp_path / "c.json", token_file=tmp_path / "t.json"),
    )

    res = edit_clip(
        clip_path=raw_mp4,
        editor_cfg=editor_cfg,
        face_detector=_NoFaceDetector(),
        drive_client=fake_drive,
        upload_to_drive=True,
    )
    assert res.facecam_detected is False
    assert res.facecam_layout.startswith("none")
    assert res.drive_video_file_id is not None
    assert res.drive_metadata_file_id is not None

    cclips_files = fake_drive.list_files("Cclips")
    names = {f.name for f in cclips_files}
    assert res.output_path.name in names
    assert res.metadata_path.name in names

    # Re-upload helper idempotency
    res2 = upload_edited_clip_to_cclips(res, fake_drive)
    assert res2.drive_video_file_id == res.drive_video_file_id
