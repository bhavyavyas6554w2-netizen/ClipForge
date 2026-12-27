"""Real FFmpeg / OpenCV / MediaPipe integration tests for production overhaul fixes."""

from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import pytest
import requests

from clipforge.ai import AIConfig, UniversalLLMClient
from clipforge.config import (
    BrandingConfig,
    DownloadConfig,
    DriveConfig,
    EditorConfig,
    FacecamConfig,
    MomentsConfig,
    ScannerConfig,
    SubtitlesConfig,
    UploaderConfig,
    load_config,
)
from clipforge.editor.branding import (
    clean_creator_name,
    create_end_card_png,
    escape_ffmpeg_drawtext,
    resolve_creator_name,
    sanitize_render_text,
)
from clipforge.editor.facecam import detect_facecam_region
from clipforge.editor.pipeline import edit_clip, probe_video_info
from clipforge.manual import run_manual_clip
from clipforge.scanner.downloader import load_video_info_sidecar
from clipforge.scanner.moment_extractor import (
    ExtractedClip,
    MomentCandidate,
    TranscriptSegment,
    TranscriptWord,
    build_moment_candidates,
    detect_audio_energy_peaks,
    score_candidates_with_freellm,
)


def _draw_synthetic_face(canvas: np.ndarray, cx: int, cy: int, fw: int, fh: int) -> None:
    """Render a high-contrast geometric human face + shoulders inside a webcam box."""
    x0, y0 = max(0, int(cx - fw * 0.72)), max(0, int(cy - fh * 0.65))
    x1, y1 = min(canvas.shape[1], int(cx + fw * 0.72)), min(canvas.shape[0], int(cy + fh * 0.85))
    cv2.rectangle(canvas, (x0, y0), (x1, y1), (42, 46, 56), -1)
    cv2.rectangle(canvas, (x0, y0), (x1, y1), (20, 22, 28), 2)
    cv2.ellipse(
        canvas,
        (cx, int(cy + fh * 0.62)),
        (max(4, int(fw * 0.58)), max(4, int(fh * 0.32))),
        0,
        180,
        360,
        (30, 30, 140),
        -1,
    )
    cv2.rectangle(
        canvas,
        (int(cx - fw * 0.16), int(cy + fh * 0.25)),
        (int(cx + fw * 0.16), int(cy + fh * 0.52)),
        (110, 145, 195),
        -1,
    )
    mask = np.zeros(canvas.shape[:2], dtype=np.uint8)
    cv2.ellipse(
        mask,
        (cx, cy),
        (max(4, int(fw * 0.42)), max(4, int(fh * 0.48))),
        0,
        0,
        360,
        255,
        -1,
    )
    ys, xs = np.where(mask > 0)
    dx = (xs - cx) / max(1.0, fw * 0.42)
    dy = (ys - cy) / max(1.0, fh * 0.48)
    shade = np.clip(1.0 - 0.35 * (dx * dx + 0.5 * dy * dy), 0.55, 1.05)
    canvas[ys, xs, 0] = np.clip(125 * shade, 0, 255).astype(np.uint8)
    canvas[ys, xs, 1] = np.clip(162 * shade, 0, 255).astype(np.uint8)
    canvas[ys, xs, 2] = np.clip(218 * shade, 0, 255).astype(np.uint8)
    cv2.ellipse(
        canvas,
        (cx, int(cy - fh * 0.30)),
        (max(4, int(fw * 0.43)), max(4, int(fh * 0.25))),
        0,
        180,
        360,
        (25, 22, 20),
        -1,
    )
    ew, eh = max(4, int(fw * 0.15)), max(2, int(fh * 0.03))
    eye_dx, eye_y = max(6, int(fw * 0.17)), int(cy - fh * 0.08)
    cv2.ellipse(canvas, (cx - eye_dx, int(eye_y - fh * 0.09)), (ew, eh), 0, 180, 360, (30, 25, 20), -1)
    cv2.ellipse(canvas, (cx + eye_dx, int(eye_y - fh * 0.09)), (ew, eh), 0, 180, 360, (30, 25, 20), -1)
    for ex in (cx - eye_dx, cx + eye_dx):
        cv2.ellipse(
            canvas,
            (ex, eye_y),
            (max(3, int(fw * 0.10)), max(2, int(fw * 0.055))),
            0,
            0,
            360,
            (235, 238, 242),
            -1,
        )
        cv2.circle(canvas, (ex, eye_y), max(2, int(fw * 0.05)), (45, 35, 25), -1)
    cv2.line(canvas, (cx, int(cy - fh * 0.04)), (cx, int(cy + fh * 0.10)), (95, 125, 175), max(2, int(fw * 0.04)))
    cv2.ellipse(
        canvas,
        (cx, int(cy + fh * 0.12)),
        (max(3, int(fw * 0.09)), max(2, int(fh * 0.04))),
        0,
        0,
        360,
        (92, 118, 165),
        -1,
    )
    cv2.ellipse(
        canvas,
        (cx, int(cy + fh * 0.26)),
        (max(5, int(fw * 0.15)), max(2, int(fh * 0.045))),
        0,
        0,
        180,
        (70, 85, 170),
        -1,
    )


def _mux_silent_audio(raw_avi_or_mp4: Path, out_mp4: Path, duration_s: float = 1.6) -> Path:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(raw_avi_or_mp4),
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=44100",
        "-t",
        f"{duration_s:.2f}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-shortest",
        str(out_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    return out_mp4


def _make_gameplay_video_with_facecam(
    out_mp4: Path,
    *,
    face_center: tuple[int, int] | None,
    face_size: tuple[int, int] = (100, 120),
    moving_character: bool = False,
    fps: float = 12.0,
    num_frames: int = 18,
) -> Path:
    raw_tmp = out_mp4.with_suffix(".raw.mp4")
    vw = cv2.VideoWriter(str(raw_tmp), cv2.VideoWriter_fourcc(*"mp4v"), fps, (1280, 720))
    for idx in range(num_frames):
        # Rich textured full-frame gameplay backdrop so non-bar fill is easy to verify.
        frame = np.full((720, 1280, 3), (38, 72, 48), dtype=np.uint8)
        for gx in range(80, 1280, 120):
            cv2.line(frame, (gx, 0), (gx, 720), (55, 110, 82), 2)
        for gy in range(60, 720, 90):
            cv2.line(frame, (0, gy), (1280, gy), (48, 95, 130), 2)
        cv2.circle(frame, (520 + idx * 14, 360), 42, (200, 195, 90), -1)
        cv2.putText(frame, "GAMEPLAY HUD", (470, 220), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (235, 240, 245), 3)
        cv2.putText(frame, "SCORE 9999", (490, 560), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (240, 190, 70), 2)

        if moving_character:
            char_cx = 420 + idx * 28
            _draw_synthetic_face(frame, char_cx, 350, 72, 86)

        if face_center is not None:
            _draw_synthetic_face(frame, face_center[0], face_center[1], face_size[0], face_size[1])

        vw.write(frame)
    vw.release()
    _mux_silent_audio(raw_tmp, out_mp4, duration_s=num_frames / fps)
    raw_tmp.unlink(missing_ok=True)
    return out_mp4


def _read_frame_at(video_path: Path, timestamp_sec: float) -> np.ndarray:
    cap = cv2.VideoCapture(str(video_path))
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, timestamp_sec * 1000.0)
        ok, frame = cap.read()
        assert ok and frame is not None, f"Failed reading frame at {timestamp_sec}s from {video_path}"
        return frame
    finally:
        cap.release()


def test_facecam_mid_left_mid_right_corner_and_round_9x16_framing(tmp_path: Path) -> None:
    """Real MediaPipe + Haar multi-zone scan detects mid-left/mid-right/corner PiP & fills 9:16 cleanly."""
    mid_left_mp4 = _make_gameplay_video_with_facecam(
        tmp_path / "mid_left.mp4",
        face_center=(130, 360),
        face_size=(100, 120),
        moving_character=True,
    )
    mid_right_mp4 = _make_gameplay_video_with_facecam(
        tmp_path / "mid_right.mp4",
        face_center=(1150, 360),
        face_size=(100, 120),
    )
    corner_small_mp4 = _make_gameplay_video_with_facecam(
        tmp_path / "corner_small.mp4",
        face_center=(1160, 600),
        face_size=(78, 92),
    )

    cfg_round = FacecamConfig(enabled=True, layout="round", sample_frames=8)

    res_ml = detect_facecam_region(mid_left_mp4, cfg_round)
    assert res_ml.found is True
    assert res_ml.region is not None
    assert res_ml.facecam_zone == "mid_left"
    assert res_ml.cluster_stability >= 0.90
    assert res_ml.detections_found >= 4
    # Must lock stationary mid-left webcam rather than the moving center character (x >= 420)
    assert res_ml.region.x + res_ml.region.width // 2 < 320
    assert 200 <= res_ml.region.y + res_ml.region.height // 2 <= 520

    res_mr = detect_facecam_region(mid_right_mp4, cfg_round)
    assert res_mr.found is True
    assert res_mr.region is not None
    assert res_mr.facecam_zone == "mid_right"
    assert res_mr.region.x + res_mr.region.width // 2 > 900

    res_br = detect_facecam_region(corner_small_mp4, cfg_round)
    assert res_br.found is True
    assert res_br.region is not None
    assert res_br.facecam_zone == "bottom_right"
    assert res_br.region.y + res_br.region.height // 2 > 450

    # Render real 9:16 vertical round layout clip with NO blur bars
    editor_cfg = EditorConfig(
        output_dir=tmp_path / "cclips",
        target_width=540,
        target_height=960,
        fps=24,
        video_preset="ultrafast",
        facecam=replace_facecam_round(position="top_right"),
        subtitles=SubtitlesConfig(enabled=False, fonts_dir=tmp_path / "fonts"),
        branding=BrandingConfig(enabled=True, brand_text="ClipForge", end_card_enabled=False),
    )
    edited = edit_clip(
        clip_path=mid_left_mp4,
        editor_cfg=editor_cfg,
        allow_font_download=False,
    )
    assert edited.facecam_detected is True
    assert edited.facecam_layout == "round"
    w, h, _dur, _has_audio = probe_video_info(edited.output_path)
    assert (w, h) == (540, 960)

    mid_frame = _read_frame_at(edited.output_path, 0.5)
    assert mid_frame.shape == (960, 540, 3)
    # Full-bleed gameplay fills top & bottom regions cleanly (sharp grid variation, not flat solid bars)
    top_strip = mid_frame[30:110, 40:260]
    bottom_strip = mid_frame[820:900, 40:500]
    assert float(np.std(top_strip)) >= 5.0
    assert float(np.std(bottom_strip)) >= 5.0


def replace_facecam_round(*, position: str = "top_right") -> FacecamConfig:
    return FacecamConfig(
        enabled=True,
        layout="round",
        position=position,
        sample_frames=8,
        size_ratio=0.28,
        margin_x=24,
        margin_y=40,
    )


def _make_solid_clip(out_mp4: Path, *, color_hex: str, duration_s: float = 1.6) -> Path:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color_hex}:s=1280x720:r=24:d={duration_s:.2f}",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=520:sample_rate=44100",
        "-t",
        f"{duration_s:.2f}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        str(out_mp4),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    return out_mp4


def test_batch_watermark_100_percent_and_white_background_contrast(tmp_path: Path) -> None:
    """All 3 clips in a batch (including trimmed-lead & pure #FFFFFF white clip + End Card) render watermark cleanly."""
    clip_paths: list[tuple[str, Path, float]] = [
        ("m21", _make_solid_clip(tmp_path / "clip1_dark.mp4", color_hex="0x12263A", duration_s=1.5), 0.0),
        ("m36", _make_solid_clip(tmp_path / "clip2_teal.mp4", color_hex="0x1D7874", duration_s=1.8), 0.35),
        ("m09", _make_solid_clip(tmp_path / "clip3_white.mp4", color_hex="0xFFFFFF", duration_s=1.5), 0.0),
    ]

    wm_editor_cfg = EditorConfig(
        output_dir=tmp_path / "cclips",
        target_width=540,
        target_height=960,
        fps=24,
        video_preset="ultrafast",
        facecam=FacecamConfig(enabled=False, layout="none"),
        subtitles=SubtitlesConfig(enabled=False, fonts_dir=tmp_path / "fonts"),
        branding=BrandingConfig(
            enabled=True,
            brand_text="ClipForge",
            watermark_position="top_left",
            end_card_enabled=True,
            end_card_seconds=0.8,
        ),
    )
    nowm_editor_cfg = EditorConfig(
        output_dir=tmp_path / "cclips_ref",
        target_width=540,
        target_height=960,
        fps=24,
        video_preset="ultrafast",
        facecam=FacecamConfig(enabled=False, layout="none"),
        subtitles=SubtitlesConfig(enabled=False, fonts_dir=tmp_path / "fonts"),
        branding=BrandingConfig(
            enabled=False,
            end_card_enabled=True,
            end_card_seconds=0.8,
        ),
    )

    for idx, (tag, clip_mp4, trim_lead) in enumerate(clip_paths, start=1):
        meta_path = clip_mp4.with_suffix(".json")
        meta_path.write_text(
            json.dumps(
                {
                    "clip_id": f"manual_kr8bhkvagby_{tag}",
                    "channel_name": "IShowSpeed",
                    "hook_title": f"Clip {idx}",
                    "trim_lead_seconds": trim_lead,
                }
            ),
            encoding="utf-8",
        )
        edited = edit_clip(
            clip_path=clip_mp4,
            editor_cfg=wm_editor_cfg,
            metadata_path=meta_path,
            allow_font_download=False,
        )
        ref = edit_clip(
            clip_path=clip_mp4,
            editor_cfg=nowm_editor_cfg,
            metadata_path=meta_path,
            allow_font_download=False,
        )
        assert edited.end_card_applied is True
        _, _, out_dur, _ = probe_video_info(edited.output_path)
        main_dur = max(0.9, out_dur - 0.8)

        # Sample start, middle, and right before End Card across ALL 3 clips
        for frac in (0.20, 0.50, 0.82):
            ts = min(main_dur - 0.12, max(0.12, main_dur * frac))
            wm_frame = _read_frame_at(edited.output_path, ts)
            ref_frame = _read_frame_at(ref.output_path, ts)
            roi_wm = wm_frame[10:150, 10:280].astype(np.float32)
            roi_ref = ref_frame[10:150, 10:280].astype(np.float32)
            diff = float(np.mean(np.abs(roi_wm - roi_ref)))
            assert diff >= 6.0, f"Watermark missing on clip {tag} at {ts:.2f}s (diff={diff:.2f})"

        # White clip must show high-contrast dark pill/shadow pixels against #FFFFFF backdrop
        if tag == "m09":
            white_frame = _read_frame_at(edited.output_path, 0.45)
            roi_white = white_frame[10:150, 10:280]
            luma = cv2.cvtColor(roi_white, cv2.COLOR_BGR2GRAY)
            dark_pixels_frac = float(np.mean(luma < 140))
            assert dark_pixels_frac >= 0.08, (
                f"White background watermark lacked dark contrast backing (dark_frac={dark_pixels_frac:.3f})"
            )


def test_manual_creator_attribution_and_end_card_hardening(tmp_path: Path) -> None:
    """Creator resolution, placeholder rejection, safe special chars, End Card rendering, and Drive links."""
    # Placeholder filtering & priority chain
    assert clean_creator_name("Manual") == ""
    assert clean_creator_name("unknown") == ""
    assert clean_creator_name("N/A") == ""
    assert clean_creator_name("@IShowSpeed") == "IShowSpeed"
    assert resolve_creator_name({"channel": "Manual", "uploader": "IShowSpeed"}) == "IShowSpeed"
    assert resolve_creator_name({"uploader_id": "@kai_cenat"}) == "kai_cenat"

    # FFmpeg drawtext / PIL escaping
    escaped = escape_ffmpeg_drawtext("Speed:100% O'Connor\\Test")
    assert "\\:" in escaped and "\\\\%" in escaped or "\\%" in escaped
    sanitized = sanitize_render_text("Test:Creator's \\100% \U0001f525")
    assert "Test:Creator's" in sanitized

    # End Card omits Featured Creator line when placeholder/empty vs renders real creator
    bcfg = BrandingConfig(enabled=True, end_card_enabled=True, end_card_seconds=1.6)
    card_empty = create_end_card_png(bcfg, tmp_path / "ec_empty.png", width=540, height=960, channel_name="")
    card_manual = create_end_card_png(bcfg, tmp_path / "ec_manual.png", width=540, height=960, channel_name="Manual")
    card_speed = create_end_card_png(bcfg, tmp_path / "ec_speed.png", width=540, height=960, channel_name="IShowSpeed")
    arr_empty = cv2.imread(str(card_empty))
    arr_manual = cv2.imread(str(card_manual))
    arr_speed = cv2.imread(str(card_speed))
    assert np.array_equal(arr_empty, arr_manual)
    assert float(np.mean(np.abs(arr_speed.astype(np.float32) - arr_empty.astype(np.float32)))) > 0.5

    # End-to-end End Card render with tricky special characters + emoji
    special_clip = _make_solid_clip(tmp_path / "special.mp4", color_hex="0x203040", duration_s=1.2)
    special_meta = special_clip.with_suffix(".json")
    special_meta.write_text(
        json.dumps({"clip_id": "sp1", "channel_name": "Test:Creator's \\100% \U0001f525", "hook_title": "Wow"}),
        encoding="utf-8",
    )
    sp_edited = edit_clip(
        clip_path=special_clip,
        editor_cfg=EditorConfig(
            output_dir=tmp_path / "cclips_sp",
            target_width=540,
            target_height=960,
            fps=24,
            video_preset="ultrafast",
            facecam=FacecamConfig(enabled=False, layout="none"),
            subtitles=SubtitlesConfig(enabled=False, fonts_dir=tmp_path / "fonts"),
            branding=BrandingConfig(enabled=True, end_card_enabled=True, end_card_seconds=0.8),
        ),
        metadata_path=special_meta,
        allow_font_download=False,
    )
    assert sp_edited.end_card_applied is True
    assert sp_edited.channel_name == "Test:Creator's \\100% \U0001f525"

    # Full run_manual_clip creator attribution + Drive links (even when probe_info is partial)
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "download": {"output_dir": str(tmp_path / "dl"), "chunks_dir": str(tmp_path / "ch")},
                "moments": {"clips_dir": str(tmp_path / "aclips"), "min_clip_seconds": 15, "max_clip_seconds": 45},
                "editor": {
                    "output_dir": str(tmp_path / "cclips_out"),
                    "facecam": {"enabled": False, "layout": "none"},
                    "subtitles": {"enabled": False},
                    "branding": {"enabled": True, "end_card_enabled": True, "end_card_seconds": 1.0},
                    "music": {"enabled": False},
                },
                "drive": {"cclips_folder_name": "Cclips"},
                "uploader": {},
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)

    vod_path = tmp_path / "dl" / "speed_vod.mp4"
    vod_path.parent.mkdir(parents=True, exist_ok=True)
    vod_path.write_bytes(b"fake_vod")
    sidecar_info = {
        "id": "kr8bhkvagby",
        "title": "CRAZY STREAM MOMENT!!",
        "channel": "IShowSpeed",
        "uploader": "@IShowSpeed",
        "webpage_url": "https://www.youtube.com/watch?v=kr8bhkvagby",
        "duration": 180.0,
    }
    vod_path.with_suffix(".info.json").write_text(json.dumps(sidecar_info), encoding="utf-8")
    assert load_video_info_sidecar(vod_path)["channel"] == "IShowSpeed"

    seen_extract: dict[str, str] = {}

    def _fake_extract(chunk_path: Path, moments_cfg: MomentsConfig, **kwargs: object) -> list[ExtractedClip]:
        seen_extract["channel_name"] = str(kwargs.get("channel_name", ""))
        seen_extract["video_title"] = str(kwargs.get("video_title", ""))
        c_mp4 = moments_cfg.clips_dir / "speed_m01.mp4"
        c_json = moments_cfg.clips_dir / "speed_m01.json"
        c_mp4.parent.mkdir(parents=True, exist_ok=True)
        c_mp4.write_bytes(b"clip_bytes")
        c_json.write_text(json.dumps({"channel_name": seen_extract["channel_name"]}), encoding="utf-8")
        return [
            ExtractedClip(
                clip_id="speed_m01",
                clip_path=c_mp4,
                metadata_path=c_json,
                channel_name=seen_extract["channel_name"],
                channel_id="UC_speed",
                video_id="kr8bhkvagby",
                video_title=seen_extract["video_title"],
                source_url="https://www.youtube.com/watch?v=kr8bhkvagby",
                chunk_filename=chunk_path.name,
                start_seconds=10.0,
                end_seconds=35.0,
                duration_seconds=25.0,
                audio_score=0.9,
                speech_score=0.85,
                llm_score=0.9,
                composite_score=0.89,
                scoring_mode="hybrid_llm",
                hook_title="Crazy Moment",
                reason="Peak reaction",
                tags=["gaming"],
                language="en",
                transcript="NO WAY!",
                words=[{"word": "NO", "start": 0.1, "end": 0.4}, {"word": "WAY!", "start": 0.5, "end": 0.9}],
                created_at="2026-12-27T00:00:00+00:00",
            )
        ]

    fake_out_mp4 = tmp_path / "manual_cclips" / "speed_m01_edited.mp4"
    fake_out_meta = tmp_path / "manual_cclips" / "speed_m01_edited.json"
    fake_out_mp4.parent.mkdir(parents=True, exist_ok=True)
    fake_out_mp4.write_bytes(b"edited_bytes")
    fake_out_meta.write_text("{}", encoding="utf-8")

    fake_drive = MagicMock()
    fake_drive.resolve_folder_id.return_value = "folder_cclips_123"
    fake_drive.upload_file_resumable.side_effect = [
        SimpleNamespace(file_id="drv_vid_001"),
        SimpleNamespace(file_id="drv_meta_001"),
    ]

    with (
        patch("clipforge.manual.extract_youtube_metadata_resilient", return_value={"id": "kr8bhkvagby", "duration": 180.0}),
        patch("clipforge.manual.download_video", return_value=vod_path),
        patch(
            "clipforge.manual.split_into_chunks",
            return_value=SimpleNamespace(chunks=[vod_path], was_split=False, duration_seconds=180.0),
        ),
        patch("clipforge.manual.extract_best_moments", side_effect=_fake_extract),
        patch(
            "clipforge.editor.pipeline.edit_clip",
            return_value=SimpleNamespace(
                clip_id="speed_m01",
                source_clip_path=tmp_path / "x.mp4",
                output_path=fake_out_mp4,
                metadata_path=fake_out_meta,
                channel_name="IShowSpeed",
                hook_title="Crazy Moment",
                width=1080,
                height=1920,
                duration_seconds=26.0,
                facecam_detected=False,
                facecam_layout="none",
                subtitle_font="Montserrat Captions",
                subtitle_animation="karaoke_color_fill",
                subtitle_filter="thick_outer_stroke",
                word_count=2,
                end_card_applied=True,
                music_track=None,
                drive_video_file_id="drv_vid_001",
                drive_metadata_file_id="drv_meta_001",
            ),
        ),
        patch(
            "clipforge.editor.pipeline.upload_edited_clip_to_cclips",
            return_value=("drv_vid_001", "drv_meta_001"),
        ),
    ):
        # Also exercise clipforge.manual.edit_clip path directly
        with patch("clipforge.manual.edit_clip", side_effect=lambda *a, **kw: (
            SimpleNamespace(
                clip_id="speed_m01",
                source_clip_path=a[0] if a else kw["clip_path"],
                output_path=fake_out_mp4,
                metadata_path=fake_out_meta,
                channel_name=json.loads((kw["metadata_path"]).read_text(encoding="utf-8"))["channel_name"],
                hook_title="Crazy Moment",
                width=1080,
                height=1920,
                duration_seconds=26.0,
                facecam_detected=False,
                facecam_layout="none",
                subtitle_font="Montserrat Captions",
                subtitle_animation="karaoke_color_fill",
                subtitle_filter="thick_outer_stroke",
                word_count=2,
                end_card_applied=True,
                music_track=None,
                drive_video_file_id="drv_vid_001",
                drive_metadata_file_id="drv_meta_001",
            )
        )):
            report = run_manual_clip(
                cfg,
                url="https://www.youtube.com/watch?v=kr8bhkvagby",
                max_clips=1,
                upload_drive=True,
                output_dir=tmp_path / "manual_cclips",
                drive_client=fake_drive,
            )

    assert seen_extract["channel_name"] == "IShowSpeed"
    assert seen_extract["video_title"] == "CRAZY STREAM MOMENT!!"
    assert report.creator_name == "IShowSpeed"
    assert report.video_title == "CRAZY STREAM MOMENT!!"
    assert report.drive_folder_name == "Cclips"
    assert report.drive_folder_id == "folder_cclips_123"
    assert report.drive_folder_url == "https://drive.google.com/drive/folders/folder_cclips_123"
    assert report.edited_clips[0]["creator_name"] == "IShowSpeed"
    assert report.edited_clips[0]["drive_view_url"] == "https://drive.google.com/file/d/drv_vid_001/view"


def _clear_ai_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "LLM_MODEL",
        "LLM_BASE_URL",
        "FREELLM_API_KEY",
        "FREELLM_BASE_URL",
        "FREELLM_MODEL",
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "NVIDIA_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "DEEPSEEK_API_KEY",
        "MISTRAL_API_KEY",
        "XAI_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)


def _mock_json_resp(payload: dict, *, status_code: int = 200, text: str = "") -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text or json.dumps(payload)
    resp.json.return_value = payload
    resp.raise_for_status.return_value = None
    return resp


def test_ai_503_failover_chain_and_upgraded_heuristic_scoring(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """503/timeout on Gemini fails over fast (<=45s) across Flash models + other env providers before heuristic."""
    cand_cutscene = MomentCandidate(
        candidate_id="cand_cutscene",
        start_seconds=0.0,
        end_seconds=22.0,
        duration_seconds=22.0,
        audio_score=0.58,
        speech_score=0.55,
        transcript="Please proceed toward the northern objective marker now.",
    )
    cand_reaction = MomentCandidate(
        candidate_id="cand_reaction",
        start_seconds=30.0,
        end_seconds=52.0,
        duration_seconds=22.0,
        audio_score=0.88,
        speech_score=0.84,
        transcript="OH MY GOD NO WAY! WHAT JUST HAPPENED?! BRO THAT CLUTCH WAS INSANE!",
        peak_time=41.0,
    )

    # Case 1: Primary Gemini 503 -> immediate failover to backup Gemini Flash model with timeout <= 45s
    _clear_ai_keys(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "AIza" + "SyGemini503PrimaryKey12345")
    seen_calls: list[tuple[str, float]] = []

    def post_model_failover(url: str, **kwargs: object) -> MagicMock:
        seen_calls.append((url, float(kwargs.get("timeout", 0))))
        if "gemini-3.8-flash" in url:
            return _mock_json_resp({}, status_code=503, text="model experiencing high demand")
        return _mock_json_resp(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "scores": [
                                                {
                                                    "candidate_id": "cand_reaction",
                                                    "score": 0.96,
                                                    "hook_title": "Insane Clutch!",
                                                    "reason": "Peak streamer hype",
                                                }
                                            ]
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            }
        )

    client_1 = UniversalLLMClient(
        AIConfig(provider="auto", timeout_seconds=90),
        max_retries=2,
        retry_backoff_seconds=5.0,
        http_post=post_model_failover,
        sleep_fn=lambda _s: pytest.fail("Should fail over immediately on Gemini 503 without sleeping"),
    )
    resp_1 = client_1.chat_json(system_prompt="score", user_prompt="cands")
    assert len(seen_calls) == 2
    assert seen_calls[0][1] <= 45
    assert "gemini-flash-latest" in seen_calls[1][0]
    assert resp_1.provider == "gemini"
    assert resp_1.model == "gemini-flash-latest"

    # Case 2: All Gemini models return 503 -> fails over automatically to GROQ_API_KEY inside score_candidates_with_freellm
    _clear_ai_keys(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "AIza" + "SyGeminiAll503Key123456")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "FailoverGroqKey123456789")
    provider_calls: list[tuple[str, float]] = []

    def post_to_groq(url: str, **kwargs: object) -> MagicMock:
        provider_calls.append((url, float(kwargs.get("timeout", 0))))
        if "generativelanguage.googleapis.com" in url:
            return _mock_json_resp({}, status_code=503, text="overloaded")
        return _mock_json_resp(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "scores": [
                                        {
                                            "candidate_id": "cand_reaction",
                                            "score": 0.95,
                                            "hook_title": "No Way!",
                                            "reason": "Groq scored reaction",
                                        }
                                    ]
                                }
                            )
                        }
                    }
                ]
            }
        )

    with patch("clipforge.scanner.moment_extractor.requests.post", side_effect=post_to_groq):
        scored_groq = score_candidates_with_freellm(
            [cand_reaction],
            ai_cfg=AIConfig(provider="auto", timeout_seconds=90),
        )
    assert scored_groq[0].scoring_mode == "hybrid_llm"
    assert "Groq" in scored_groq[0].reason
    assert any("api.groq.com" in u for u, _t in provider_calls)
    assert all(t <= 45 for _u, t in provider_calls)

    # Case 3: Gemini read timeout -> fails over automatically to FREELLM_API_KEY (custom provider)
    _clear_ai_keys(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "AIza" + "SyGeminiTimeoutKey12345")
    monkeypatch.setenv("FREELLM_API_KEY", "freellm-fallback-secret-999")
    monkeypatch.setenv("FREELLM_BASE_URL", "https://free.example.com/v1")

    def post_timeout_then_freellm(url: str, **kwargs: object) -> MagicMock:
        if "generativelanguage.googleapis.com" in url:
            raise requests.ReadTimeout("timed out after 45s")
        return _mock_json_resp(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "scores": [
                                        {
                                            "candidate_id": "cand_reaction",
                                            "score": 0.91,
                                            "hook_title": "Timeout Saved",
                                            "reason": "Recovered via FreeLLM",
                                        }
                                    ]
                                }
                            )
                        }
                    }
                ]
            }
        )

    with patch("clipforge.scanner.moment_extractor.requests.post", side_effect=post_timeout_then_freellm):
        scored_free = score_candidates_with_freellm(
            [cand_reaction],
            ai_cfg=AIConfig(provider="auto", timeout_seconds=90),
        )
    assert scored_free[0].scoring_mode == "hybrid_llm"
    assert "FreeLLM" in scored_free[0].reason

    # Case 4: Real waveform heuristic upgrade ranks reaction energy spike + hooks above flat monotone cutscene
    sr = 16000
    dur = 52.0
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
    # 0..24s: flat, steady monotone drone (amplitude ~0.18 constant)
    wave_arr = np.where(t < 24.0, 0.18 * np.sin(2.0 * np.pi * 210.0 * t), 0.04 * np.sin(2.0 * np.pi * 180.0 * t))
    # 35..41s: sharp streamer shout / laughter energy burst (amplitude ~0.85)
    burst_mask = (t >= 35.0) & (t <= 41.0)
    wave_arr = np.where(burst_mask, 0.85 * np.sin(2.0 * np.pi * 520.0 * t), wave_arr)

    wav_path = tmp_path / "hybrid_energy.wav"
    pcm = np.clip(wave_arr * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

    mcfg = MomentsConfig(
        clips_dir=tmp_path / "aclips_h",
        min_clip_seconds=12.0,
        target_clip_seconds=18.0,
        max_clip_seconds=26.0,
        energy_threshold_z=0.8,
        min_score_threshold=0.1,
    )
    peaks, times, combined_z = detect_audio_energy_peaks(wav_path, dur, mcfg)
    segments = [
        TranscriptSegment(
            start=2.0,
            end=18.0,
            text="Proceed to the northern gate carefully and inspect the perimeter.",
            words=[
                TranscriptWord(w, 2.0 + i * 1.4, 2.5 + i * 1.4, 0.95)
                for i, w in enumerate("Proceed to the northern gate carefully and inspect the perimeter.".split())
            ],
        ),
        TranscriptSegment(
            start=33.0,
            end=46.0,
            text="OH MY GOD NO WAY! WHAT JUST HAPPENED?! BRO THAT WAS INSANE!",
            words=[
                TranscriptWord(w, 34.5 + i * 0.35, 34.8 + i * 0.35, 0.98)
                for i, w in enumerate("OH MY GOD NO WAY! WHAT JUST HAPPENED?! BRO THAT WAS INSANE!".split())
            ],
        ),
    ]
    cands = build_moment_candidates(peaks, segments, times, combined_z, dur, mcfg)
    assert len(cands) >= 2
    flat_c = min(cands, key=lambda c: c.start_seconds)
    react_c = max(cands, key=lambda c: float(c.energy_spike_score or 0.0))
    assert float(react_c.energy_spike_score or 0.0) > float(flat_c.energy_spike_score or 0.0)
    assert float(flat_c.monotone_ratio or 0.0) > float(react_c.monotone_ratio or 0.0)

    # All providers fail with 503 -> drops cleanly to upgraded heuristic scorer
    def always_503(*_args: object, **_kwargs: object) -> MagicMock:
        return _mock_json_resp({}, status_code=503, text="all providers unavailable")

    with patch("clipforge.scanner.moment_extractor.requests.post", side_effect=always_503):
        heur_scored = score_candidates_with_freellm([flat_c, react_c], ai_cfg=AIConfig(provider="auto"))
    by_id = {s.candidate.candidate_id: s for s in heur_scored}
    assert by_id[react_c.candidate_id].scoring_mode == "heuristic_fallback"
    assert by_id[react_c.candidate_id].composite_score > by_id[flat_c.candidate_id].composite_score
