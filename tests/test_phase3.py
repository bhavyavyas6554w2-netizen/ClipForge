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

from clipforge.cli import main as cli_main
from clipforge.config import (
    BrandingConfig,
    DownloadConfig,
    DriveConfig,
    EditorConfig,
    FacecamConfig,
    FreeLLMConfig,
    MomentsConfig,
    MusicConfig,
    MusicTrackConfig,
    SubtitlesConfig,
    load_config,
)
from clipforge.editor.branding import resolve_watermark_xy
from clipforge.editor.facecam import (
    SUPPORTED_LAYOUTS,
    DetectedFaceBox,
    FacecamDetectionResult,
    FacecamRegion,
    build_facecam_filter_graph,
    detect_facecam_region,
    normalize_facecam_layout,
)
from clipforge.editor.fonts import SUPPORTED_FONT_NAMES, resolve_font
from clipforge.editor.music import (
    build_music_audio_filter,
    resolve_music_file,
    select_music_track,
)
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


def test_quick_fixes_downloader_and_moment_extractor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for var in (
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "LLM_MODEL",
        "LLM_BASE_URL",
        "FREELLM_API_KEY",
        "FREELLM_BASE_URL",
        "FREELLM_MODEL",
    ):
        monkeypatch.delenv(var, raising=False)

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

    assert "deno" in captured_opts.get("js_runtimes", {})
    assert "node" in captured_opts.get("js_runtimes", {})
    assert "vcodec:h264" in captured_opts.get("format_sort", [])
    assert "lang" in captured_opts.get("format_sort", [])
    assert "avc1" in captured_opts.get("format", "")

    # FreeLLMAPI read timeout >= 45s even if config passes 30s (updated 45s timeout policy)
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
    assert mock_post.call_args.kwargs["timeout"] >= 45
    assert mock_post.call_args.kwargs["timeout"] == 45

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


def _make_music_audio_file(out_path: Path, duration_s: float = 0.9, freq: int = 220) -> Path:
    """Generate a synthetic WAV or MP3 music file via FFmpeg."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency={freq}:duration={duration_s}",
        "-af",
        "volume=0.7",
    ]
    if out_path.suffix.lower() == ".mp3":
        cmd.extend(["-c:a", "libmp3lame"])
    cmd.append(str(out_path))
    subprocess.run(cmd, check=True)
    return out_path


def _make_silent_video_only_mp4(out_path: Path, duration_s: float = 1.6) -> Path:
    """Create a 640x360 landscape MP4 with NO audio stream."""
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
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            str(out_path),
        ],
        check=True,
    )
    return out_path


def test_config_loads_music_section_and_drive_music_folder_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_cfg = load_config()
    assert repo_cfg.editor is not None
    assert repo_cfg.editor.music.enabled is False
    assert len(repo_cfg.editor.music.tracks) == 6
    assert repo_cfg.editor.music.volume_mode == "auto"
    assert repo_cfg.editor.music.manual_volume == pytest.approx(0.18)

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "editor": {
                    "output_dir": "temp/cclips",
                    "music": {
                        "enabled": True,
                        "source": "drive",
                        "local_music_dir": "assets/music",
                        "drive_music_folder_name": "StudioMusic",
                        "selection_mode": "fixed",
                        "pool_strategy": "round_robin",
                        "fixed_track_id": "t2",
                        "volume_mode": "manual",
                        "manual_volume": 0.32,
                        "auto_duck_level_db": -26.0,
                        "auto_normal_level_db": -14.0,
                        "voice_volume": 1.25,
                        "fade_in_seconds": 0.5,
                        "fade_out_seconds": 1.0,
                        "loop_if_shorter": False,
                        "tracks": [
                            {
                                "id": "t1",
                                "title": "Song 1",
                                "filename": "song1.mp3",
                                "mood": "hype",
                                "energy": "high",
                                "enabled": True,
                            },
                            {
                                "id": "t2",
                                "title": "Song 2",
                                "filename": "song2.wav",
                                "mood": "chill",
                                "energy": "low",
                                "enabled": True,
                            },
                        ],
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    env_path = tmp_path / ".env"
    env_path.write_text("DRIVE_MUSIC_FOLDER_ID=drv_music_id_123\n", encoding="utf-8")
    monkeypatch.delenv("DRIVE_MUSIC_FOLDER_ID", raising=False)

    cfg = load_config(config_path=cfg_path, env_path=env_path)
    assert cfg.drive is not None
    assert cfg.drive.music_folder_id == "drv_music_id_123"
    assert cfg.drive.music_folder_name == "StudioMusic"
    assert cfg.editor is not None
    m = cfg.editor.music
    assert m.enabled is True
    assert m.source == "drive"
    assert m.selection_mode == "fixed"
    assert m.fixed_track_id == "t2"
    assert m.volume_mode == "manual"
    assert m.manual_volume == pytest.approx(0.32)
    assert m.voice_volume == pytest.approx(1.25)
    assert m.loop_if_shorter is False
    assert len(m.tracks) == 2


def test_music_pool_selection_strategies(tmp_path: Path) -> None:
    pool = [
        MusicTrackConfig(id="t1", title="Hype 1", filename="t1.mp3", mood="hype", energy="high", enabled=True),
        MusicTrackConfig(id="t2", title="Gaming 2", filename="t2.mp3", mood="gaming", energy="high", enabled=True),
        MusicTrackConfig(id="t3", title="Chill 3", filename="t3.mp3", mood="chill", energy="low", enabled=True),
        MusicTrackConfig(id="t4", title="Comedy 4", filename="t4.mp3", mood="comedy", energy="medium", enabled=True),
        MusicTrackConfig(id="t5", title="Disabled 5", filename="t5.mp3", mood="hype", energy="high", enabled=False),
        MusicTrackConfig(id="t6", title="Epic 6", filename="t6.mp3", mood="cinematic", energy="medium", enabled=True),
    ]

    # 1. Fixed mode
    fixed_cfg = MusicConfig(
        enabled=True,
        selection_mode="fixed",
        fixed_track_id="t4",
        tracks=pool,
    )
    picked_fixed = select_music_track(fixed_cfg, history_path=tmp_path / "hist_fixed.json")
    assert picked_fixed is not None
    assert picked_fixed.id == "t4"

    # 2. Round robin across 5 enabled tracks (skips disabled t5)
    rr_cfg = MusicConfig(
        enabled=True,
        selection_mode="auto_pool",
        pool_strategy="round_robin",
        tracks=pool,
    )
    rr_hist = tmp_path / "hist_rr.json"
    rr_ids = [select_music_track(rr_cfg, history_path=rr_hist).id for _ in range(6)]  # type: ignore[union-attr]
    assert rr_ids == ["t1", "t2", "t3", "t4", "t6", "t1"]

    # 3. Random no-repeat across full cycle of 5 enabled tracks + no back-to-back repeat
    rand_cfg = MusicConfig(
        enabled=True,
        selection_mode="auto_pool",
        pool_strategy="random_no_repeat",
        tracks=pool,
    )
    rand_hist = tmp_path / "hist_rand.json"
    first_cycle = [
        select_music_track(rand_cfg, history_path=rand_hist).id  # type: ignore[union-attr]
        for _ in range(5)
    ]
    assert set(first_cycle) == {"t1", "t2", "t3", "t4", "t6"}
    next_pick = select_music_track(rand_cfg, history_path=rand_hist)
    assert next_pick is not None
    assert next_pick.id != first_cycle[-1]

    # 4. Energy match (high energy rotates between t1/t2; low picks t3; comedy tag picks t4)
    em_cfg = MusicConfig(
        enabled=True,
        selection_mode="auto_pool",
        pool_strategy="energy_match",
        tracks=pool,
    )
    em_hist = tmp_path / "hist_em.json"
    high_1 = select_music_track(em_cfg, clip_score=0.92, clip_energy=0.88, history_path=em_hist)
    high_2 = select_music_track(em_cfg, clip_score=0.90, clip_energy=0.85, history_path=em_hist)
    assert high_1 is not None and high_2 is not None
    assert {high_1.id, high_2.id} == {"t1", "t2"}

    low_pick = select_music_track(em_cfg, clip_score=0.25, clip_energy=0.20, history_path=em_hist)
    assert low_pick is not None and low_pick.id == "t3"

    comedy_pick = select_music_track(
        em_cfg,
        clip_score=0.55,
        clip_energy=0.55,
        clip_tags=["funny", "comedy"],
        history_path=em_hist,
    )
    assert comedy_pick is not None and comedy_pick.id == "t4"
    assert em_hist.is_file()


def test_build_music_audio_filter_auto_and_manual() -> None:
    manual_cfg = MusicConfig(
        enabled=True,
        volume_mode="manual",
        manual_volume=0.22,
        voice_volume=1.15,
        fade_in_seconds=0.6,
        fade_out_seconds=1.0,
        loop_if_shorter=True,
    )
    manual_graph = build_music_audio_filter(
        music_input_index=2,
        clip_duration=12.0,
        music_cfg=manual_cfg,
        has_source_audio=True,
    )
    joined_manual = ";".join(manual_graph.filter_chains)
    assert manual_graph.input_flags == ["-stream_loop", "-1"]
    assert manual_graph.volume_mode == "manual"
    assert "[2:a]" in joined_manual
    assert "afade=t=in:st=0:d=0.600" in joined_manual
    assert "afade=t=out:st=11.000:d=1.000" in joined_manual
    assert "volume=0.2200" in joined_manual
    assert "volume=1.1500" in joined_manual
    assert "amix=inputs=2:duration=first:dropout_transition=2:normalize=0[a_main]" in joined_manual
    assert "sidechaincompress" not in joined_manual

    auto_cfg = MusicConfig(
        enabled=True,
        volume_mode="auto",
        auto_normal_level_db=-15.0,
        auto_duck_level_db=-24.0,
        voice_volume=1.0,
        fade_in_seconds=0.8,
        fade_out_seconds=1.2,
        loop_if_shorter=False,
    )
    auto_graph = build_music_audio_filter(
        music_input_index=1,
        clip_duration=15.0,
        music_cfg=auto_cfg,
        has_source_audio=True,
    )
    joined_auto = ";".join(auto_graph.filter_chains)
    assert auto_graph.input_flags == []
    assert auto_graph.volume_mode == "auto"
    assert "loudnorm=I=-15.0" in joined_auto
    assert "asplit=2[a_voice_src][a_sc]" in joined_auto
    assert "sidechaincompress=" in joined_auto
    assert "amix=inputs=2:duration=first:dropout_transition=2:normalize=0[a_main]" in joined_auto

    auto_no_audio_graph = build_music_audio_filter(
        music_input_index=1,
        clip_duration=8.0,
        music_cfg=auto_cfg,
        has_source_audio=False,
    )
    joined_no_audio = ";".join(auto_no_audio_graph.filter_chains)
    assert "loudnorm=I=-15.0" in joined_no_audio
    assert "sidechaincompress" not in joined_no_audio
    assert "amix=inputs=2:duration=first:dropout_transition=2:normalize=0[a_main]" in joined_no_audio


def test_drive_music_folder_and_resolve_music_file(tmp_path: Path) -> None:
    from tests.test_phase2 import _FakeDriveService, _FakeMediaDownloader

    service = _FakeDriveService()
    drive_cfg = DriveConfig(
        credentials_file=tmp_path / "creds.json",
        token_file=tmp_path / "token.json",
        music_folder_name="Music",
    )
    client = GoogleDriveClient(service=service, config=drive_cfg)
    folders = client.ensure_stage_folders(include_music=True)
    assert set(folders.keys()) == {"Aclips", "Cclips", "Pclips", "Music"}

    song_wav = _make_music_audio_file(tmp_path / "drive_src" / "arena_drive.wav", duration_s=0.8)
    client.upload_file(song_wav, folder="Music", mimetype="audio/wav")
    listed = client.list_music_files()
    assert [f.name for f in listed] == ["arena_drive.wav"]

    track = MusicTrackConfig(
        id="t_drv",
        title="Arena Drive",
        filename="arena_drive.wav",
        mood="hype",
        energy="high",
    )
    local_dir = tmp_path / "local_music"
    local_dir.mkdir(parents=True, exist_ok=True)
    work_dir = tmp_path / "work"
    work_dir.mkdir(parents=True, exist_ok=True)

    music_cfg = MusicConfig(
        enabled=True,
        source="local_or_drive",
        local_music_dir=local_dir,
        drive_music_folder_name="Music",
        tracks=[track],
    )
    with patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader):
        resolved_drive = resolve_music_file(track, music_cfg, work_dir=work_dir, drive_client=client)
    assert resolved_drive is not None
    assert resolved_drive.origin == "drive"
    assert resolved_drive.file_path.is_file()
    assert resolved_drive.file_path.stat().st_size > 0

    # Local priority over Drive when file is present locally
    local_song = _make_music_audio_file(local_dir / "arena_drive.wav", duration_s=0.8)
    resolved_local = resolve_music_file(track, music_cfg, work_dir=work_dir, drive_client=client)
    assert resolved_local is not None
    assert resolved_local.origin == "local"
    assert resolved_local.file_path == local_song

    # Missing everywhere -> returns None cleanly without raising
    missing_track = MusicTrackConfig(id="t_miss", title="Missing", filename="does_not_exist.mp3")
    assert resolve_music_file(missing_track, music_cfg, work_dir=work_dir, drive_client=client) is None


def test_edit_clip_with_music_manual_auto_missing_and_cli(tmp_path: Path) -> None:
    raw_mp4 = _make_landscape_test_mp4(tmp_path / "raw_music.mp4", duration_s=1.8)
    raw_meta = tmp_path / "raw_music.json"
    raw_meta.write_text(
        json.dumps(
            {
                "clip_id": "music_clip_01",
                "channel_name": "IShowSpeed",
                "hook_title": "Buzzer Beater",
                "composite_score": 0.91,
                "audio_score": 0.85,
                "tags": ["hype", "gaming"],
                "words": [
                    {"word": "Let's", "start": 0.1, "end": 0.5},
                    {"word": "go!", "start": 0.55, "end": 1.1},
                ],
            }
        ),
        encoding="utf-8",
    )

    music_dir = tmp_path / "assets_music"
    _make_music_audio_file(music_dir / "track_high.mp3", duration_s=0.9, freq=220)
    _make_music_audio_file(music_dir / "track_low.wav", duration_s=0.9, freq=330)

    pool = [
        MusicTrackConfig(id="m1", title="High Beat", filename="track_high.mp3", mood="hype", energy="high", enabled=True),
        MusicTrackConfig(id="m2", title="Low Beat", filename="track_low.wav", mood="chill", energy="low", enabled=True),
        MusicTrackConfig(id="m3", title="Mid Beat", filename="track_high.mp3", mood="gaming", energy="medium", enabled=True),
        MusicTrackConfig(id="m4", title="Epic Beat", filename="track_low.wav", mood="cinematic", energy="medium", enabled=True),
    ]

    # 1. Manual volume mode with shorter MP3 looped + faded + mixed
    manual_editor = EditorConfig(
        output_dir=tmp_path / "out_manual",
        target_width=540,
        target_height=960,
        fps=24,
        video_preset="ultrafast",
        facecam=FacecamConfig(enabled=False),
        subtitles=SubtitlesConfig(enabled=False, fonts_dir=tmp_path / "fonts"),
        branding=BrandingConfig(enabled=True, end_card_enabled=True, end_card_seconds=0.6),
        music=MusicConfig(
            enabled=True,
            source="local",
            local_music_dir=music_dir,
            selection_mode="auto_pool",
            pool_strategy="energy_match",
            volume_mode="manual",
            manual_volume=0.25,
            voice_volume=1.0,
            fade_in_seconds=0.3,
            fade_out_seconds=0.4,
            loop_if_shorter=True,
            tracks=pool,
            history_file=tmp_path / "music_history.json",
        ),
    )
    res_manual = edit_clip(
        clip_path=raw_mp4,
        editor_cfg=manual_editor,
        metadata_path=raw_meta,
        face_detector=_NoFaceDetector(),
        allow_font_download=False,
    )
    assert res_manual.output_path.is_file()
    w, h, dur, has_audio = probe_video_info(res_manual.output_path)
    assert (w, h) == (540, 960)
    assert dur >= 2.2
    assert has_audio is True
    assert res_manual.music_track is not None
    assert res_manual.music_track["id"] == "m1"
    assert res_manual.music_track["origin"] == "local"
    assert res_manual.music_volume_mode == "manual"
    sidecar_manual = json.loads(res_manual.metadata_path.read_text(encoding="utf-8"))
    assert sidecar_manual["music_track"]["id"] == "m1"
    assert sidecar_manual["music_volume_mode"] == "manual"

    # 2. Auto ducking mode (with source audio + on a video-only clip with no source audio)
    auto_editor = replace(
        manual_editor,
        output_dir=tmp_path / "out_auto",
        music=replace(
            manual_editor.music,
            selection_mode="fixed",
            fixed_track_id="m2",
            volume_mode="auto",
        ),
    )
    res_auto = edit_clip(
        clip_path=raw_mp4,
        editor_cfg=auto_editor,
        metadata_path=raw_meta,
        face_detector=_NoFaceDetector(),
        allow_font_download=False,
    )
    assert res_auto.output_path.is_file()
    assert probe_video_info(res_auto.output_path)[3] is True
    assert res_auto.music_track is not None and res_auto.music_track["id"] == "m2"
    assert res_auto.music_volume_mode == "auto"

    silent_mp4 = _make_silent_video_only_mp4(tmp_path / "silent_only.mp4", duration_s=1.4)
    res_silent_auto = edit_clip(
        clip_path=silent_mp4,
        editor_cfg=replace(auto_editor, output_dir=tmp_path / "out_silent_auto"),
        face_detector=_NoFaceDetector(),
        allow_font_download=False,
    )
    assert res_silent_auto.output_path.is_file()
    assert probe_video_info(res_silent_auto.output_path)[3] is True
    assert res_silent_auto.music_volume_mode == "auto"

    # 3. Graceful skip when music enabled but file missing locally
    missing_editor = replace(
        manual_editor,
        output_dir=tmp_path / "out_missing",
        music=replace(
            manual_editor.music,
            local_music_dir=tmp_path / "empty_music_dir",
        ),
    )
    res_missing = edit_clip(
        clip_path=raw_mp4,
        editor_cfg=missing_editor,
        metadata_path=raw_meta,
        face_detector=_NoFaceDetector(),
        allow_font_download=False,
    )
    assert res_missing.output_path.is_file()
    assert probe_video_info(res_missing.output_path)[3] is True
    assert res_missing.music_track is None
    assert res_missing.music_volume_mode is None

    # 4. CLI overrides (--music-mode, --music-volume-mode, --music-volume)
    cli_cfg_path = tmp_path / "cli_config.json"
    cli_cfg_path.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "editor": {
                    "output_dir": str(tmp_path / "cli_cclips"),
                    "target_width": 540,
                    "target_height": 960,
                    "fps": 24,
                    "video_preset": "ultrafast",
                    "facecam": {"enabled": False},
                    "subtitles": {"enabled": False},
                    "branding": {"enabled": False, "end_card_enabled": False},
                    "music": {
                        "enabled": False,
                        "source": "local",
                        "local_music_dir": str(music_dir),
                        "fixed_track_id": "m2",
                        "tracks": [
                            {"id": "m1", "title": "High", "filename": "track_high.mp3", "mood": "hype", "energy": "high", "enabled": True},
                            {"id": "m2", "title": "Low", "filename": "track_low.wav", "mood": "chill", "energy": "low", "enabled": True},
                        ],
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    exit_code = cli_main(
        [
            "--config",
            str(cli_cfg_path),
            "edit-clip",
            str(raw_mp4),
            "--metadata",
            str(raw_meta),
            "--music-mode",
            "fixed",
            "--music-volume-mode",
            "manual",
            "--music-volume",
            "0.35",
        ]
    )
    assert exit_code == 0
    cli_meta = json.loads((tmp_path / "cli_cclips" / "music_clip_01_edited.json").read_text(encoding="utf-8"))
    assert cli_meta["music_track"]["id"] == "m2"
    assert cli_meta["music_volume_mode"] == "manual"


def test_config_custom_subtitle_and_watermark_coordinates(tmp_path: Path) -> None:
    default_cfg_path = tmp_path / "default_cfg.json"
    default_cfg_path.write_text(json.dumps({"brand_name": "ClipForge", "channels": []}), encoding="utf-8")
    default_cfg = load_config(config_path=default_cfg_path)
    assert default_cfg.editor.subtitles.x_percent is None
    assert default_cfg.editor.subtitles.y_percent is None
    assert default_cfg.editor.branding.watermark_x_percent is None
    assert default_cfg.editor.branding.watermark_y_percent is None

    custom_cfg_path = tmp_path / "custom_xy_cfg.json"
    custom_cfg_path.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "editor": {
                    "subtitles": {
                        "position": "custom",
                        "x_percent": 140.5,
                        "y_percent": -12.0,
                    },
                    "branding": {
                        "watermark_position": "custom",
                        "watermark_x_percent": 88.25,
                        "watermark_y_percent": 14.5,
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    custom_cfg = load_config(config_path=custom_cfg_path)
    assert custom_cfg.editor.subtitles.position == "custom"
    assert custom_cfg.editor.subtitles.x_percent == 100.0
    assert custom_cfg.editor.subtitles.y_percent == 0.0
    assert custom_cfg.editor.branding.watermark_position == "custom"
    assert custom_cfg.editor.branding.watermark_x_percent == 88.25
    assert custom_cfg.editor.branding.watermark_y_percent == 14.5


def test_subtitles_custom_xy_generates_ass_pos_and_an5(tmp_path: Path) -> None:
    from clipforge.editor.fonts import ResolvedFont

    font_stub = ResolvedFont(
        preset_name="Montserrat Captions",
        ass_font_name="Montserrat",
        font_path=None,
        fonts_dir=tmp_path / "fonts",
        weight="bold",
        source="system_fallback",
    )
    lines = group_words_into_lines(
        [
            SubtitleWord("Custom", 0.1, 0.4),
            SubtitleWord("Coords", 0.45, 0.9),
        ],
        max_words_per_line=4,
    )

    ass_karaoke, _ = generate_ass_subtitles(
        lines=lines,
        out_ass_path=tmp_path / "custom_karaoke.ass",
        subtitles_cfg=SubtitlesConfig(
            position="custom",
            x_percent=25.0,
            y_percent=40.0,
            animation="karaoke_color_fill",
            filter="soft_white_glow",
            fonts_dir=tmp_path / "fonts",
        ),
        resolved_font=font_stub,
        canvas_w=1080,
        canvas_h=1920,
    )
    text_k = ass_karaoke.read_text(encoding="utf-8")
    assert ",5,60,60,0,1" in text_k
    assert text_k.count(r"\an5\pos(270,768)") >= 2

    ass_spring, _ = generate_ass_subtitles(
        lines=lines,
        out_ass_path=tmp_path / "custom_spring.ass",
        subtitles_cfg=SubtitlesConfig(
            position="custom",
            x_percent=50.0,
            y_percent=82.0,
            animation="spring_elastic_pop_in",
            filter="thick_outer_stroke",
            fonts_dir=tmp_path / "fonts",
        ),
        resolved_font=font_stub,
        canvas_w=1080,
        canvas_h=1920,
    )
    text_s = ass_spring.read_text(encoding="utf-8")
    assert r"\an5\pos(540,1574)" in text_s
    assert r"\fscx62\fscy62" in text_s

    ass_slide, _ = generate_ass_subtitles(
        lines=lines,
        out_ass_path=tmp_path / "custom_slide.ass",
        subtitles_cfg=SubtitlesConfig(
            position="custom",
            x_percent=60.0,
            y_percent=20.0,
            animation="mask_slide_up",
            filter="soft_drop_shadow",
            fonts_dir=tmp_path / "fonts",
        ),
        resolved_font=font_stub,
        canvas_w=1080,
        canvas_h=1920,
    )
    text_m = ass_slide.read_text(encoding="utf-8")
    assert r"\an5" in text_m
    assert r"\move(648,420,648,384,0,160)" in text_m

    ass_xy_override, _ = generate_ass_subtitles(
        lines=lines,
        out_ass_path=tmp_path / "xy_override.ass",
        subtitles_cfg=SubtitlesConfig(
            position="bottom",
            x_percent=75.0,
            y_percent=65.0,
            animation="drop_shadow",
            filter="thick_outer_stroke",
            fonts_dir=tmp_path / "fonts",
        ),
        resolved_font=font_stub,
        canvas_w=1080,
        canvas_h=1920,
    )
    assert r"\an5\pos(810,1248)" in ass_xy_override.read_text(encoding="utf-8")


def test_watermark_custom_xy_skips_auto_flip_and_clamps(tmp_path: Path) -> None:
    # Center placement matches web canvas translate(-50%, -50%)
    assert resolve_watermark_xy(
        1080, 1920, 220, 56, "custom", avoid_corner="top_right", x_percent=50.0, y_percent=50.0
    ) == (430, 932)

    # Skips auto-flip even when placed in the facecam corner
    custom_tr = resolve_watermark_xy(
        1080, 1920, 200, 50, "custom", avoid_corner="top_right", x_percent=85.0, y_percent=6.0
    )
    assert custom_tr is not None and custom_tr[0] > 700 and custom_tr[1] < 150

    # Clamps cleanly inside canvas edges
    assert resolve_watermark_xy(1080, 1920, 220, 56, "custom", x_percent=0.0, y_percent=0.0) == (0, 0)
    assert resolve_watermark_xy(1080, 1920, 220, 56, "custom", x_percent=100.0, y_percent=100.0) == (860, 1864)

    # Non-custom corner preset still auto-flips away from facecam corner
    assert resolve_watermark_xy(
        1080, 1920, 220, 56, "top_right", avoid_corner="top_right"
    ) == (36, 72)

    # End-to-end FFmpeg edit_clip smoke with custom X/Y subtitles & watermark
    raw_mp4 = _make_landscape_test_mp4(tmp_path / "custom_xy_raw.mp4", duration_s=1.2)
    raw_meta = tmp_path / "custom_xy_raw.json"
    raw_meta.write_text(
        json.dumps(
            {
                "clip_id": "custom_xy_clip",
                "channel_name": "ClipForgeTester",
                "words": [
                    {"word": "Hello", "start": 0.1, "end": 0.45},
                    {"word": "World", "start": 0.5, "end": 0.9},
                ],
            }
        ),
        encoding="utf-8",
    )
    res = edit_clip(
        clip_path=raw_mp4,
        editor_cfg=EditorConfig(
            output_dir=tmp_path / "custom_cclips",
            target_width=540,
            target_height=960,
            fps=24,
            video_preset="ultrafast",
            facecam=FacecamConfig(enabled=True, layout="round", position="top_right", sample_frames=4),
            subtitles=SubtitlesConfig(
                enabled=True,
                position="custom",
                x_percent=30.0,
                y_percent=70.0,
                fonts_dir=tmp_path / "fonts",
            ),
            branding=BrandingConfig(
                enabled=True,
                watermark_position="custom",
                watermark_x_percent=80.0,
                watermark_y_percent=12.0,
                end_card_enabled=False,
            ),
        ),
        metadata_path=raw_meta,
        face_detector=_StaticTopRightFaceDetector(),
        allow_font_download=False,
    )
    assert res.output_path.is_file()
    assert probe_video_info(res.output_path)[:2] == (540, 960)


def test_blazeface_offline_fallback_and_whisper_oom_recovery(tmp_path: Path) -> None:
    """BUG-02 & BUG-03 regressions: offline BlazeFace degrades safely; Whisper OOM falls back to tiny."""
    from clipforge.editor.facecam import _build_face_detector, ensure_blazeface_model

    missing_model = tmp_path / "models" / "blaze_face_short_range.tflite"
    with (
        patch("clipforge.editor.facecam.PROJECT_ROOT", tmp_path / "no_repo_assets"),
        patch("clipforge.editor.facecam.requests.get", side_effect=OSError("network down")) as mock_get,
    ):
        assert ensure_blazeface_model(missing_model) is None
        assert mock_get.call_count >= 1
        for call in mock_get.call_args_list:
            assert call.kwargs["timeout"] == (5.0, 10.0) or isinstance(call.kwargs["timeout"], tuple)

        # Even if _OpenCVHaarFaceDetector fails, _build_face_detector returns NoOp instead of crashing
        with patch("clipforge.editor.facecam._OpenCVHaarFaceDetector", side_effect=FileNotFoundError("no haar")):
            det = _build_face_detector(FacecamConfig(model_path=missing_model))
            assert det.backend_name == "center_crop_fallback"
            assert det.detect(np.zeros((64, 64, 3), dtype=np.uint8)) == []

    # BUG-03: custom Whisper config wiring + OOM base -> tiny recovery
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "moments": {
                    "clips_dir": str(tmp_path / "aclips"),
                    "whisper_model": "small",
                    "whisper_device": "cuda",
                    "whisper_compute_type": "float16",
                    "whisper_cpu_threads": 4,
                },
                "editor": {"output_dir": str(tmp_path / "cclips")},
            }
        ),
        encoding="utf-8",
    )
    loaded = load_config(config_path=cfg_path)
    assert loaded.editor is not None
    assert loaded.editor.subtitles.whisper_model == "small"
    assert loaded.editor.subtitles.whisper_device == "cuda"
    assert loaded.editor.subtitles.whisper_compute_type == "float16"
    assert loaded.editor.subtitles.whisper_cpu_threads == 4

    tiny_instance = MagicMock()
    tiny_instance.transcribe.return_value = ([], SimpleNamespace(language="en"))
    oom_first_calls: list[tuple[tuple, dict]] = []

    def _wm_side_effect(*args: object, **kwargs: object) -> MagicMock:
        oom_first_calls.append((args, dict(kwargs)))
        if args[0] == "small":
            raise RuntimeError("mkl_malloc: failed to allocate memory")
        return tiny_instance

    with patch("clipforge.scanner.moment_extractor.WhisperModel", side_effect=_wm_side_effect):
        segs, lang = transcribe_audio_with_words(
            wav_path=tmp_path / "unused.wav",
            moments_cfg=loaded.moments,  # type: ignore[arg-type]
            audio_array=np.zeros(1600, dtype=np.float32),
        )
    assert segs == []
    assert lang == "en"
    assert oom_first_calls[0][0] == ("small",)
    assert oom_first_calls[0][1] == {"device": "cuda", "compute_type": "float16", "cpu_threads": 4}
    assert oom_first_calls[1][0] == ("tiny",)
    assert oom_first_calls[1][1] == {"device": "cpu", "compute_type": "int8", "cpu_threads": 4}


def test_music_available_filter_fps_filter_order_and_talking_head_guard(tmp_path: Path) -> None:
    """BUG-07, fps-first quick win, and BUG-14 talking-head non-webcam rejection."""
    from clipforge.editor.facecam import build_facecam_filter_graph

    # BUG-07: select_music_track(..., require_available_file=True) skips missing track files before writing history
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    (music_dir / "t3.mp3").write_bytes(b"ID3dummy-mp3")
    hist_path = tmp_path / "music_history.json"
    m_cfg = MusicConfig(
        enabled=True,
        local_music_dir=music_dir,
        selection_mode="fixed",
        fixed_track_id="t1",
        tracks=[
            MusicTrackConfig(id="t1", title="Missing 1", filename="t1.mp3", mood="hype", energy="high"),
            MusicTrackConfig(id="t3", title="Existing 3", filename="t3.mp3", mood="chill", energy="low"),
        ],
    )
    picked = select_music_track(m_cfg, history_path=hist_path, require_available_file=True)
    assert picked is not None and picked.id == "t3"
    assert hist_path.is_file()

    # None available -> returns None and never records fake history
    empty_hist = tmp_path / "empty_history.json"
    assert (
        select_music_track(
            replace(m_cfg, local_music_dir=tmp_path / "empty_dir"),
            history_path=empty_hist,
            require_available_file=True,
        )
        is None
    )
    assert not empty_hist.exists()

    # BUG-14: full-frame centered talking-head vlog must NOT falsely trigger facecam mode
    class _CenteredVlogDetector:
        backend_name = "fake_vlog"

        def detect(self, rgb_frame: np.ndarray) -> list[DetectedFaceBox]:
            h, w = rgb_frame.shape[:2]
            return [
                DetectedFaceBox(
                    x=int(w * 0.40),
                    y=int(h * 0.28),
                    width=int(w * 0.20),
                    height=int(h * 0.34),
                    confidence=0.95,
                )
            ]

    vid = _make_landscape_test_mp4(tmp_path / "vlog.mp4", duration_s=1.2)
    vlog_det = detect_facecam_region(
        vid,
        FacecamConfig(enabled=True, layout="bottom_half", sample_frames=4),
        detector=_CenteredVlogDetector(),
    )
    assert vlog_det.found is False
    assert "skipping facecam crop" in vlog_det.reason

    # fps-first helper preserves source_label cleanly
    chains, _, _, layout = build_facecam_filter_graph(
        640,
        360,
        540,
        960,
        FacecamConfig(enabled=False),
        vlog_det,
        tmp_path,
        source_label="[src_v]",
    )
    assert layout == "none"
    assert chains[0].startswith("[src_v]")


def test_pip_and_fullscreen_layouts_use_full_bleed_9_16_crop_without_blur_bars(
    tmp_path: Path,
) -> None:
    """Circle, Square, Rounded, PiP, and no-facecam fullscreen must use 9:16 center-crop with zero blur bars."""
    from clipforge.editor.facecam import build_facecam_filter_graph

    det = FacecamDetectionResult(
        found=True,
        region=FacecamRegion(x=40, y=20, width=280, height=240, confidence=0.95, frame_hits=6, total_sampled=6),
        source_width=1920,
        source_height=1080,
        detector_backend="test",
        reason="ok",
    )

    for raw_layout, expected_canonical in (
        ("round", "round"),
        ("circle", "round"),
        ("square", "square"),
        ("rounded", "square"),
        ("pip", "square"),
    ):
        chains, inputs, out_lbl, applied = build_facecam_filter_graph(
            1920,
            1080,
            1080,
            1920,
            FacecamConfig(enabled=True, layout=raw_layout, position="bottom_left", size_ratio=0.28),
            det,
            tmp_path,
            source_label="[src_v]",
        )
        joined = "\n".join(chains)
        assert applied == expected_canonical
        assert out_lbl == "[v_framed]"
        assert len(inputs) == 2
        assert "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1[base_canvas]" in joined
        assert "gblur" not in joined
        assert "boxblur" not in joined
        assert "bg_blur" not in joined
        # bottom_left with cam_size=302, margin_x=36, margin_y=72 -> x=36, y=1920-302-72=1546
        assert "overlay=36:1546:" in joined

    # Custom X/Y coordinates preserved over full 9:16 canvas
    chains_custom, _, _, _ = build_facecam_filter_graph(
        1920,
        1080,
        1080,
        1920,
        FacecamConfig(enabled=True, layout="round", x_offset=120, y_offset=240),
        det,
        tmp_path,
    )
    assert "overlay=120:240:" in "\n".join(chains_custom)

    # No-facecam fullscreen (both 16:9 and ultra-wide 21:9) uses full-bleed center-crop with zero blur bars
    no_det = FacecamDetectionResult(
        found=False,
        region=None,
        source_width=2560,
        source_height=1080,
        detector_backend="test",
        reason="none",
    )
    for src_w, src_h in ((1920, 1080), (2560, 1080)):
        chains_full, inputs_full, out_full, applied_full = build_facecam_filter_graph(
            src_w,
            src_h,
            1080,
            1920,
            FacecamConfig(enabled=False, layout="round"),
            no_det,
            tmp_path,
            source_label="[src_v]",
        )
        joined_full = "\n".join(chains_full)
        assert applied_full == "none"
        assert out_full == "[v_framed]"
        assert inputs_full == []
        assert "[src_v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1[v_framed]" in joined_full
        assert "gblur" not in joined_full
        assert "boxblur" not in joined_full

    # Split-screen layouts remain split-screen without blur bars
    for split_layout, stack_op in (
        ("top_half", "vstack=inputs=2"),
        ("bottom_half", "vstack=inputs=2"),
        ("left_split", "hstack=inputs=2"),
        ("right_split", "hstack=inputs=2"),
    ):
        chains_split, inputs_split, _, applied_split = build_facecam_filter_graph(
            1920,
            1080,
            1080,
            1920,
            FacecamConfig(enabled=True, layout=split_layout, split_ratio=0.5),
            det,
            tmp_path,
        )
        joined_split = "\n".join(chains_split)
        assert applied_split == split_layout
        assert inputs_split == []
        assert stack_op in joined_split
        assert "gblur" not in joined_split
        assert "boxblur" not in joined_split


def test_creator_tag_drawtext_escaping_all_layouts_and_config_compat(tmp_path: Path) -> None:
    """Verify Base Creator Name resolution, background opacity, drawtext escaping, and coordinate parity."""
    from PIL import Image
    from clipforge.config import ChannelConfig
    from clipforge.editor.branding import (
        create_watermark_png,
        resolve_base_creator_name,
        strip_creator_name_suffixes,
    )
    from clipforge.editor.facecam import resolve_creator_tag_norm_xy

    # 1. Backward-compatible config.json load when creator_tag_* / watermark_bg_opacity are omitted
    legacy_cfg_path = tmp_path / "legacy_config.json"
    legacy_cfg_path.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [
                    {
                        "name": "MrBeast Gaming",
                        "channel_id": "UC_MBG",
                        "handle": "@MrBeastGaming",
                        "enabled": True,
                    }
                ],
                "editor": {"facecam": {"enabled": True, "layout": "round"}},
            }
        ),
        encoding="utf-8",
    )
    loaded = load_config(legacy_cfg_path)
    assert loaded.editor is not None
    assert loaded.editor.facecam.creator_tag_enabled is True
    assert loaded.editor.facecam.creator_tag_position == "below_cam"
    assert loaded.editor.facecam.creator_tag_x == pytest.approx(0.5)
    assert loaded.editor.facecam.creator_tag_y == pytest.approx(0.36)
    assert loaded.editor.facecam.creator_tag_bg_opacity == pytest.approx(0.70)
    assert loaded.editor.branding.watermark_bg_opacity == pytest.approx(0.78)

    # 2. Base creator name strips @ and trailing generic suffixes
    assert strip_creator_name_suffixes("@IShowSpeed") == "IShowSpeed"
    assert strip_creator_name_suffixes("MrBeast Gaming") == "MrBeast"
    assert strip_creator_name_suffixes("@MrBeastGaming") == "MrBeast"
    assert strip_creator_name_suffixes("KaiCenat Live HD") == "KaiCenat"
    assert strip_creator_name_suffixes("Valkyrae Official TV") == "Valkyrae"
    assert strip_creator_name_suffixes("Ninja Plays YT") == "Ninja"
    assert strip_creator_name_suffixes("CaseOh Vlogs Shorts Clips") == "CaseOh"
    assert strip_creator_name_suffixes("Gaming") == "Gaming"
    assert (
        resolve_base_creator_name(
            {"channel_id": "UC_MBG", "channel_name": "MrBeast Gaming"},
            channels=loaded.channels,
        )
        == "MrBeast"
    )
    assert resolve_base_creator_name({}, channels=[]) == "Creator"
    assert (
        resolve_base_creator_name(
            {"channel_name": "Some Creator"},
            channels=[ChannelConfig(name="Other", channel_id="UC_X", handle="@Other")],
        )
        == "Some Creator"
    )

    det = FacecamDetectionResult(
        found=True,
        region=FacecamRegion(x=40, y=20, width=280, height=240, confidence=0.95, frame_hits=6, total_sampled=6),
        source_width=1920,
        source_height=1080,
        detector_backend="test",
        reason="ok",
    )

    # 3. All 6 facecam layouts emit drawtext=expansion=none with stripped base creator name
    for layout_name in ("round", "square", "top_half", "bottom_half", "left_split", "right_split"):
        fcfg = FacecamConfig(
            enabled=True,
            layout=layout_name,
            creator_tag_enabled=True,
            creator_tag_position="below_cam",
        )
        chains, _, out_lbl, applied = build_facecam_filter_graph(
            1920,
            1080,
            1080,
            1920,
            fcfg,
            det,
            tmp_path,
            creator_handle="@IShowSpeed Live",
        )
        assert applied == layout_name
        assert out_lbl == "[v_framed]"
        joined = "\n".join(chains)
        assert "drawtext=expansion=none:" in joined
        assert "text='IShowSpeed'" in joined
        assert "box=1:boxcolor=black@0.70" in joined
        assert "gblur" not in joined

        cx_norm, cy_norm = resolve_creator_tag_norm_xy(1080, 1920, fcfg, layout_name)
        assert f",{int(round(cx_norm * 1080))}-tw/2" in joined
        assert f",{int(round(cy_norm * 1920))}-th/2" in joined

    # 3b. Creator tag background banner opacity 0% disables box (box=0) and 45% uses black@0.45
    chains_nobox, _, _, _ = build_facecam_filter_graph(
        1920,
        1080,
        1080,
        1920,
        FacecamConfig(layout="round", creator_tag_enabled=True, creator_tag_bg_opacity=0.0),
        det,
        tmp_path,
        creator_handle="MrBeast Gaming",
    )
    joined_nobox = "\n".join(chains_nobox)
    assert "text='MrBeast'" in joined_nobox
    assert "box=0:" in joined_nobox

    chains_45, _, _, _ = build_facecam_filter_graph(
        1920,
        1080,
        1080,
        1920,
        FacecamConfig(layout="round", creator_tag_enabled=True, creator_tag_bg_opacity=0.45),
        det,
        tmp_path,
        creator_handle="MrBeast Gaming",
    )
    assert "box=1:boxcolor=black@0.45" in "\n".join(chains_45)

    # 3c. Watermark background banner opacity 0% vs 100%
    wm_clear_path, _, _ = create_watermark_png(
        "ClipForge",
        tmp_path / "wm_clear.png",
        branding_cfg=BrandingConfig(enabled=True, watermark_bg_opacity=0.0),
    )
    wm_solid_path, _, _ = create_watermark_png(
        "ClipForge",
        tmp_path / "wm_solid.png",
        branding_cfg=BrandingConfig(enabled=True, watermark_bg_opacity=1.0),
    )
    with Image.open(wm_clear_path) as im_clear, Image.open(wm_solid_path) as im_solid:
        # Pill top-center border pixel (w//2, 10): transparent when bg_opacity=0.0, opaque when 1.0
        assert im_clear.getpixel((im_clear.width // 2, 10))[3] == 0
        assert im_solid.getpixel((im_solid.width // 2, 10))[3] > 180

    # 4. Split layouts never force left-only placement
    cx_top, cy_top = resolve_creator_tag_norm_xy(
        1080, 1920, FacecamConfig(layout="top_half", split_ratio=0.5), "top_half"
    )
    cx_bot, cy_bot = resolve_creator_tag_norm_xy(
        1080, 1920, FacecamConfig(layout="bottom_half", split_ratio=0.5), "bottom_half"
    )
    cx_left, _ = resolve_creator_tag_norm_xy(
        1080, 1920, FacecamConfig(layout="left_split", split_ratio=0.5), "left_split"
    )
    cx_right, _ = resolve_creator_tag_norm_xy(
        1080, 1920, FacecamConfig(layout="right_split", split_ratio=0.5), "right_split"
    )
    assert cx_top == pytest.approx(0.5) and cy_top < 0.5
    assert cx_bot == pytest.approx(0.5) and cy_bot > 0.5
    assert cx_left < 0.5 and cx_right > 0.5

    # 5. Corner presets and custom normalized coordinates
    for pos_name, exp_x, exp_y in (
        ("top_left", 0.16, 0.08),
        ("top_right", 0.84, 0.08),
        ("bottom_left", 0.16, 0.80),
        ("bottom_right", 0.84, 0.80),
    ):
        px, py = resolve_creator_tag_norm_xy(
            1080, 1920, FacecamConfig(layout="round", creator_tag_position=pos_name), "round"
        )
        assert (px, py) == pytest.approx((exp_x, exp_y))

    custom_cfg = FacecamConfig(
        layout="square",
        creator_tag_enabled=True,
        creator_tag_position="custom",
        creator_tag_x=0.33,
        creator_tag_y=0.62,
    )
    chains_custom, _, _, _ = build_facecam_filter_graph(
        1920,
        1080,
        1080,
        1920,
        custom_cfg,
        det,
        tmp_path,
        creator_handle="O'Connor: 100% [Pro]",
    )
    joined_custom = "\n".join(chains_custom)
    assert f",{int(round(0.33 * 1080))}-tw/2" in joined_custom
    assert f",{int(round(0.62 * 1920))}-th/2" in joined_custom
    assert "O'\\''Connor\\: 100% \\[Pro\\]" in joined_custom or "\\:" in joined_custom

    # Execute a real 1-frame FFmpeg filter_complex run with special-char handle to guarantee valid syntax
    vid = _make_landscape_test_mp4(tmp_path / "creator_tag_src.mp4", duration_s=0.4)
    chains_exec, inputs_exec, out_exec, _ = build_facecam_filter_graph(
        640,
        360,
        540,
        960,
        FacecamConfig(
            layout="round",
            creator_tag_enabled=True,
            creator_tag_position="custom",
            creator_tag_x=0.5,
            creator_tag_y=0.4,
            creator_tag_bg_opacity=0.0,
        ),
        FacecamDetectionResult(
            found=True,
            region=FacecamRegion(x=10, y=10, width=160, height=120, confidence=0.95, frame_hits=4, total_sampled=4),
            source_width=640,
            source_height=360,
            detector_backend="test",
            reason="ok",
        ),
        tmp_path,
        input_index_start=1,
        source_label="[0:v]",
        creator_handle="@O'Brien: 100% [Live]",
    )
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(vid)]
    for inp in inputs_exec:
        cmd.extend(["-i", str(inp)])
    cmd.extend(["-filter_complex", ";".join(chains_exec), "-map", out_exec, "-frames:v", "1", str(tmp_path / "out_tag.png")])
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "out_tag.png").is_file()

    # 6. creator_tag_enabled=False omits drawtext completely
    chains_off, _, out_off, _ = build_facecam_filter_graph(
        1920,
        1080,
        1080,
        1920,
        FacecamConfig(enabled=True, layout="round", creator_tag_enabled=False),
        det,
        tmp_path,
        creator_handle="@IShowSpeed",
    )
    assert out_off == "[v_framed]"
    assert "drawtext" not in "\n".join(chains_off)
