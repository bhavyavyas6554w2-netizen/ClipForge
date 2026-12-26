"""Tests for Stage 1 upgrades: section download planning, Groq MP3 chunking, keyframe copy, fast dedup, ingestion_state."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from clipforge.config import DownloadConfig, DriveConfig, MomentsConfig
from clipforge.scanner.dedup import load_entries_from_drive
from clipforge.scanner.downloader import (
    build_format_selector,
    download_video_section,
    plan_video_download_strategy,
)
from clipforge.scanner.ingestion import IngestionStateStore
from clipforge.scanner.moment_extractor import (
    EnergyPeak,
    ExtractedClip,
    build_candidate_transcription_windows,
    cut_clip_with_sync,
    extract_best_moments,
    transcribe_slice_with_groq,
    transcribe_windows_with_words,
)
from clipforge.storage.gdrive import GoogleDriveClient
from tests.test_phase2 import _FakeDriveService


def _make_gop_video(out_path: Path, duration_s: int = 16, gop: int = 120) -> Path:
    """Create a 320x240 H.264/AAC test video with 5s GOP keyframes (120 frames at 24fps)."""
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
            f"testsrc=duration={duration_s}:size=320x240:rate=24",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={duration_s}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-g",
            str(gop),
            "-keyint_min",
            str(gop),
            "-sc_threshold",
            "0",
            "-c:a",
            "aac",
            str(out_path),
        ],
        check=True,
    )
    return out_path


def test_download_strategy_sections_height_cap_and_disk_check(tmp_path: Path) -> None:
    dl_cfg = DownloadConfig(
        output_dir=tmp_path / "dl",
        chunks_dir=tmp_path / "ch",
        section_duration_seconds=5400,
        long_video_threshold_seconds=7200,
        full_download_max_hours=6.0,
        long_video_max_height=720,
        disk_safety_ratio=0.50,
    )
    fake_usage = SimpleNamespace(total=30 * 1024**3, used=10 * 1024**3, free=20 * 1024**3)

    with patch("clipforge.scanner.downloader.shutil.disk_usage", return_value=fake_usage):
        # 1. Short 45m video in high_capacity -> full download, no 720p cap
        short_info = {"duration": 2700, "filesize_approx": 1_500_000_000}
        plan_short = plan_video_download_strategy(short_info, dl_cfg, storage_mode="high_capacity")
        assert plan_short.use_sections is False
        assert plan_short.max_height is None

        # 2. Same 45m video in lite_15gb -> full download, capped at 720p
        plan_short_lite = plan_video_download_strategy(short_info, dl_cfg, storage_mode="lite_15gb")
        assert plan_short_lite.use_sections is False
        assert plan_short_lite.max_height == 720

        # 3. 10-hour VOD -> sectioned 5400s parts at <=720p
        long_info = {
            "duration": 36000,
            "formats": [
                {"vcodec": "avc1", "acodec": "none", "height": 1080, "filesize": 25_000_000_000},
                {"vcodec": "avc1", "acodec": "none", "height": 720, "filesize": 12_000_000_000},
                {"vcodec": "none", "acodec": "mp4a", "filesize": 500_000_000},
            ],
        }
        plan_long = plan_video_download_strategy(long_info, dl_cfg, storage_mode="high_capacity")
        assert plan_long.use_sections is True
        assert plan_long.max_height == 720
        assert plan_long.section_duration_seconds == 5400

        # 4. Short 1.5h video whose size exceeds 50% of free disk -> sectioned
        huge_info = {"duration": 5400, "filesize_approx": 15 * 1024**3}
        plan_huge = plan_video_download_strategy(huge_info, dl_cfg, storage_mode="high_capacity")
        assert plan_huge.use_sections is True
        assert plan_huge.max_height == 720

    sel_720 = build_format_selector(dl_cfg, max_height=720)
    assert "bestvideo[height<=720]" in sel_720


def test_download_video_section_ranges_and_ignored_sections_detection(tmp_path: Path) -> None:
    dl_cfg = DownloadConfig(output_dir=tmp_path / "dl", chunks_dir=tmp_path / "ch")
    captured_opts: dict = {}
    part_file = dl_cfg.output_dir / "UC1" / "vid24_part001.mp4"
    part_file.parent.mkdir(parents=True, exist_ok=True)
    part_file.write_bytes(b"fake-section-mp4")

    class FakeYDL:
        def __init__(self, opts: dict) -> None:
            captured_opts.update(opts)

        def __enter__(self) -> FakeYDL:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, url: str, download: bool = False) -> dict:
            return {"id": "vid24", "ext": "mp4"}

    # 1. Normal section download
    with (
        patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeYDL),
        patch("clipforge.scanner.downloader.get_video_duration", return_value=5400.0),
    ):
        res = download_video_section(
            "https://www.youtube.com/watch?v=vid24",
            dl_cfg,
            start_seconds=5400.0,
            end_seconds=10800.0,
            channel_id="UC1",
            part_index=1,
            max_height=720,
        )
    assert res.file_path == part_file
    assert res.ignored_sections is False
    assert callable(captured_opts.get("download_ranges"))
    ranges = list(captured_opts["download_ranges"]({}, None))
    assert ranges == [{"start_time": 5400.0, "end_time": 10800.0}]
    assert "[height<=720]" in captured_opts["format"]

    # 2. Extractor ignored download_ranges and downloaded whole 10h file
    with (
        patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeYDL),
        patch("clipforge.scanner.downloader.get_video_duration", return_value=36000.0),
    ):
        res_ignored = download_video_section(
            "https://kick.com/streamer/videos/99",
            dl_cfg,
            start_seconds=0.0,
            end_seconds=5400.0,
            channel_id="UC1",
            part_index=1,
        )
    assert res_ignored.ignored_sections is True


def test_keyframe_aligned_stream_copy_computes_trim_lead_seconds(tmp_path: Path) -> None:
    src = _make_gop_video(tmp_path / "gop_src.mp4", duration_s=16, gop=120)
    out = tmp_path / "raw_clip.mp4"

    # Request start at 7.0s; keyframes are at 0.0s, 5.0s, 10.0s -> snaps back to 5.0s, trim_lead ~= 2.0s
    cut_res = cut_clip_with_sync(src, out, start_seconds=7.0, end_seconds=13.0, reencode=False)
    assert cut_res.used_stream_copy is True
    assert cut_res.clip_path.is_file()
    assert cut_res.actual_cut_start_seconds == pytest.approx(5.0, abs=0.2)
    assert 1.7 <= cut_res.trim_lead_seconds <= 2.3


def test_groq_whisper_mp3_under_25mb_word_timestamps_and_fallback(tmp_path: Path) -> None:
    # Build a 4-second WAV file
    wav_path = tmp_path / "speech.wav"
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
            "sine=frequency=440:duration=4",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(wav_path),
        ],
        check=True,
    )

    uploaded_sizes: list[int] = []

    def fake_groq_post(url: str, **kwargs: object) -> MagicMock:
        assert "audio/transcriptions" in url
        files = kwargs["files"]  # type: ignore[index]
        _, fh, mime = files["file"]  # type: ignore[index]
        assert mime == "audio/mpeg"
        data_bytes = fh.read()
        uploaded_sizes.append(len(data_bytes))
        assert len(data_bytes) < 25 * 1024 * 1024
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {
            "language": "en",
            "segments": [{"start": 0.2, "end": 2.4, "text": "No way dude!"}],
            "words": [
                {"word": "No", "start": 0.2, "end": 0.6},
                {"word": "way", "start": 0.7, "end": 1.2},
                {"word": "dude!", "start": 1.3, "end": 2.2},
            ],
        }
        return resp

    segs, lang = transcribe_slice_with_groq(
        wav_path,
        groq_api_key="gsk_test_secret_1234567890",  # secret-scan: allow
        start_seconds=1.0,
        duration_seconds=3.0,
        http_post=fake_groq_post,
    )
    assert lang == "en"
    assert len(uploaded_sizes) == 1
    assert len(segs) == 1
    assert segs[0].words[0].word == "No"
    assert segs[0].words[0].start == pytest.approx(1.2, abs=0.01)

    # Peak-windowed builder merges nearby peaks and limits spans
    moments_cfg = MomentsConfig(clips_dir=tmp_path / "aclips", target_clip_seconds=45.0)
    peaks = [
        EnergyPeak(peak_time=100.0, start=85.0, end=130.0, z_score=2.1, audio_score=0.9),
        EnergyPeak(peak_time=140.0, start=125.0, end=170.0, z_score=1.8, audio_score=0.8),
        EnergyPeak(peak_time=1200.0, start=1185.0, end=1230.0, z_score=2.4, audio_score=0.95),
    ]
    windows = build_candidate_transcription_windows(peaks, chunk_duration=3600.0, moments_cfg=moments_cfg)
    assert len(windows) < 10
    assert windows[0][0] == pytest.approx(80.0)
    assert windows[0][1] == pytest.approx(175.0)

    # Fallback to local faster-whisper when Groq raises 500
    def failing_groq(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("HTTP 500 upstream error gsk_test_secret_1234567890")  # secret-scan: allow

    fake_local_model = MagicMock()
    fake_local_model.transcribe.return_value = (
        [SimpleNamespace(start=0.5, end=2.0, text="Fallback ok", words=[SimpleNamespace(word="Fallback", start=0.5, end=1.2, probability=0.9)])],
        SimpleNamespace(language="en"),
    )
    fb_segs, fb_lang = transcribe_windows_with_words(
        wav_path,
        [(1.0, 3.0)],
        moments_cfg,
        whisper_model=fake_local_model,
        groq_api_key="gsk_test_secret_1234567890",  # secret-scan: allow
        http_post=failing_groq,
    )
    # Note: when whisper_model is None, Groq is tried first and falls back to WhisperModel
    with patch("clipforge.scanner.moment_extractor.WhisperModel", return_value=fake_local_model):
        fb_segs2, fb_lang2 = transcribe_windows_with_words(
            wav_path,
            [(1.0, 3.0)],
            moments_cfg,
            whisper_model=None,
            groq_api_key="gsk_test_secret_1234567890",  # secret-scan: allow
            http_post=failing_groq,
        )
    assert fb_lang2 == "en"
    assert fb_segs2[0].words[0].word == "Fallback"
    assert fb_segs2[0].words[0].start == pytest.approx(1.5, abs=0.01)


def test_fast_dedup_uses_drive_app_properties_without_downloading_sidecars(tmp_path: Path) -> None:
    svc = _FakeDriveService()
    client = GoogleDriveClient(
        svc,
        DriveConfig(credentials_file=tmp_path / "c.json", token_file=tmp_path / "t.json"),
    )
    client.ensure_stage_folders()

    mp4 = tmp_path / "c1.mp4"
    meta = tmp_path / "c1.json"
    mp4.write_bytes(b"mp4")
    meta.write_text("{}", encoding="utf-8")
    clip_obj = ExtractedClip(
        clip_id="c1",
        clip_path=mp4,
        metadata_path=meta,
        channel_name="IShowSpeed",
        channel_id="UC1",
        video_id="vid_fast",
        video_title="VOD",
        source_url="https://youtube.com/watch?v=vid_fast",
        chunk_filename="vod.mp4",
        start_seconds=12.0,
        end_seconds=52.0,
        duration_seconds=40.0,
        audio_score=0.9,
        speech_score=0.8,
        llm_score=0.9,
        composite_score=0.88,
        scoring_mode="hybrid_llm",
        hook_title="Fast hook",
        reason="High energy",
        tags=["hype"],
        language="en",
        transcript="Wow!",
        words=[],
        created_at="2026-12-26T05:00:00Z",
        start_sec=3612.0,
        end_sec=3652.0,
    )
    client.upload_clip_with_metadata(clip_obj, folder="Aclips")

    with patch.object(client, "read_json_file", side_effect=AssertionError("Should not read sidecar JSON!")):
        entries = load_entries_from_drive(client, folders=("Aclips",))
    assert len(entries) == 1
    assert entries[0].video_id == "vid_fast"
    assert entries[0].start_sec == pytest.approx(3612.0)
    assert entries[0].end_sec == pytest.approx(3652.0)


def test_ingestion_state_24h_pause_and_resume_past_lookback(tmp_path: Path) -> None:
    state_path = tmp_path / "ingestion_state.json"
    store = IngestionStateStore(state_path)
    discovered_3_days_ago = datetime.now(timezone.utc) - timedelta(days=3)

    st = store.upsert_discovered(
        video_id="vod_24h",
        url="https://www.youtube.com/watch?v=vod_24h",
        channel_id="UC1",
        channel_name="IShowSpeed",
        title="24H Subathon",
        total_duration_sec=86400.0,
        part_duration_sec=5400,
        now=discovered_3_days_ago,
    )
    assert st.status == "pending"

    store.mark_part_completed("vod_24h", part_index=0, next_start_sec=5400.0)
    store.mark_part_completed("vod_24h", part_index=1, next_start_sec=10800.0)
    store.mark_paused("vod_24h", status="paused_quota_cap", reason="lite_rolling_aclips_cap")

    # Reload in fresh run 3 days later -> video still resumes from 10800s!
    reloaded = IngestionStateStore(state_path)
    resumable = reloaded.resumable_videos()
    assert len(resumable) == 1
    assert resumable[0].video_id == "vod_24h"
    assert resumable[0].next_part_index == 2
    assert resumable[0].next_start_sec == pytest.approx(10800.0)
    assert reloaded.is_completed("vod_24h") is False

    reloaded.mark_completed("vod_24h", total_duration_sec=86400.0)
    assert reloaded.is_completed("vod_24h") is True
    assert reloaded.resumable_videos() == []

    # Prune old completed tombstones
    old_done_ts = datetime.now(timezone.utc) - timedelta(days=20)
    reloaded.videos["vod_24h"].updated_at = old_done_ts.isoformat()
    reloaded.save()
    assert reloaded.prune_old_completed(max_age_days=14) == 1
    assert reloaded.get("vod_24h") is None


def test_extract_best_moments_stream_copy_and_instant_callback(tmp_path: Path) -> None:
    from tests.test_phase2 import _FakeWhisperModel, _make_dynamic_test_mp4

    chunk_mp4 = _make_dynamic_test_mp4(tmp_path / "chunk_copy.mp4", duration_s=24)
    moments_cfg = MomentsConfig(
        clips_dir=tmp_path / "aclips",
        min_clip_seconds=5.0,
        max_clip_seconds=10.0,
        target_clip_seconds=7.0,
        min_gap_seconds=3.0,
        energy_threshold_z=0.9,
        min_score_threshold=0.55,
        reencode_clips=False,
    )
    uploaded_callbacks: list[str] = []

    def _on_clip(clip: ExtractedClip) -> None:
        uploaded_callbacks.append(clip.clip_id)

    extracted = extract_best_moments(
        chunk_path=chunk_mp4,
        moments_cfg=moments_cfg,
        channel_name="IShowSpeed",
        channel_id="UC1",
        video_id="vid_cb",
        whisper_model=_FakeWhisperModel(),
        on_clip_extracted=_on_clip,
    )
    assert len(extracted) >= 1
    assert uploaded_callbacks == [c.clip_id for c in extracted]
    sidecar = json.loads(extracted[0].metadata_path.read_text(encoding="utf-8"))
    assert "trim_lead_seconds" in sidecar
    assert sidecar["target_duration_seconds"] == pytest.approx(extracted[0].duration_seconds)
