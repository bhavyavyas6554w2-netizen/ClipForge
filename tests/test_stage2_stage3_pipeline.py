"""Comprehensive integration tests for Stage 1-3 Zero-Runner-Storage pipeline, trim sync, and matrix DAG."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import yaml

from clipforge.config import (
    DownloadConfig,
    DriveConfig,
    EditorConfig,
    FacecamConfig,
    MomentsConfig,
    MusicConfig,
    MusicTrackConfig,
    ScannerConfig,
    StorageConfig,
    SubtitlesConfig,
    load_config,
)
from clipforge.editor.pipeline import EditedClipResult, edit_clip, probe_video_info
from clipforge.manual import run_manual_clip
from clipforge.scanner.dedup import load_clip_history_file
from clipforge.scanner.downloader import SectionDownloadResult
from clipforge.scanner.moment_extractor import ExtractedClip, cut_clip_with_sync
from clipforge.scanner.youtube_scanner import ScannedVideo
from clipforge.scheduler import (
    run_next_upload_slot,
    run_stage1_ingest,
    stage2_finalize,
    stage2_plan,
    stage2_worker,
)
from clipforge.storage import DriveStateStore, GoogleDriveClient
from clipforge.uploader import PlatformUploadResult
from tests.test_phase2 import _FakeMediaDownloader, _FakeSegment, _FakeWhisperModel, _FakeWord
from tests.test_storage_and_quota import GIB, _QuotaAndErrorDriveService


def _make_gop_video(out_path: Path, duration_s: int = 16, gop: int = 120) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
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


def _make_extracted_clip(
    base_dir: Path,
    *,
    clip_id: str,
    channel_id: str,
    channel_name: str,
    video_id: str,
    start_sec: float,
    end_sec: float,
    score: float,
) -> ExtractedClip:
    base_dir.mkdir(parents=True, exist_ok=True)
    mp4 = base_dir / f"{clip_id}.mp4"
    meta = base_dir / f"{clip_id}.json"
    mp4.write_bytes(b"fake_raw_mp4_" + clip_id.encode("utf-8"))
    rec = ExtractedClip(
        clip_id=clip_id,
        clip_path=mp4,
        metadata_path=meta,
        channel_name=channel_name,
        channel_id=channel_id,
        video_id=video_id,
        video_title=f"Stream {video_id}",
        source_url=f"https://www.youtube.com/watch?v={video_id}",
        chunk_filename=f"{video_id}_part000.mp4",
        start_seconds=start_sec,
        end_seconds=end_sec,
        duration_seconds=end_sec - start_sec,
        audio_score=score,
        speech_score=score,
        llm_score=score,
        composite_score=score,
        scoring_mode="hybrid",
        hook_title=f"Clutch {clip_id}",
        reason="High energy moment",
        tags=["gaming", "shorts"],
        language="en",
        transcript="insane clutch play",
        words=[{"word": "insane", "start": 0.1, "end": 0.5, "probability": 0.99}],
        created_at="2026-12-06T05:00:00+00:00",
        start_sec=start_sec,
        end_sec=end_sec,
    )
    payload = {
        "clip_id": rec.clip_id,
        "clip_path": str(mp4),
        "metadata_path": str(meta),
        "channel_name": rec.channel_name,
        "channel_id": rec.channel_id,
        "video_id": rec.video_id,
        "video_title": rec.video_title,
        "source_url": rec.source_url,
        "start_seconds": rec.start_seconds,
        "end_seconds": rec.end_seconds,
        "duration_seconds": rec.duration_seconds,
        "audio_score": rec.audio_score,
        "speech_score": rec.speech_score,
        "llm_score": rec.llm_score,
        "composite_score": rec.composite_score,
        "scoring_mode": rec.scoring_mode,
        "hook_title": rec.hook_title,
        "reason": rec.reason,
        "tags": rec.tags,
        "language": rec.language,
        "transcript": rec.transcript,
        "words": rec.words,
        "created_at": rec.created_at,
        "start_sec": rec.start_sec,
        "end_sec": rec.end_sec,
    }
    meta.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return rec


def test_trim_lead_seconds_sync_in_edit_clip_and_fallback_whisper(tmp_path: Path) -> None:
    src = _make_gop_video(tmp_path / "source_gop.mp4", duration_s=16, gop=120)
    raw_clip = tmp_path / "raw_copy.mp4"
    cut_res = cut_clip_with_sync(src, raw_clip, start_seconds=6.8, end_seconds=12.8, reencode=False)
    assert cut_res.used_stream_copy is True
    assert cut_res.trim_lead_seconds > 1.0  # Aligned back to ~5.0s keyframe

    raw_meta = raw_clip.with_suffix(".json")
    raw_meta.write_text(
        json.dumps(
            {
                "clip_id": "trim_sync_01",
                "channel_name": "Creator",
                "video_id": "vid12345678",
                "start_sec": 6.8,
                "end_sec": 12.8,
                "hook_title": "Lead Trim Test",
                "trim_lead_seconds": cut_res.trim_lead_seconds,
                "target_duration_seconds": 6.0,
            }
        ),
        encoding="utf-8",
    )

    # Whisper fallback on untrimmed raw_clip emits words in lead (0.3s) and inside target (lead + 0.5s).
    lead = cut_res.trim_lead_seconds

    class _LeadWhisper:
        def transcribe(self, audio_path: str, **kwargs: object) -> tuple[list[_FakeSegment], SimpleNamespace]:
            segs = [
                _FakeSegment(
                    0.2,
                    lead + 2.0,
                    "leadonly keptone kepttwo",
                    [
                        _FakeWord("leadonly", 0.2, 0.7),
                        _FakeWord("keptone", lead + 0.4, lead + 0.9),
                        _FakeWord("kepttwo", lead + 1.1, lead + 1.6),
                    ],
                )
            ]
            return segs, SimpleNamespace(language="en", duration=lead + 2.0)

    fake_whisper = _LeadWhisper()
    editor_cfg = EditorConfig(
        output_dir=tmp_path / "cclips",
        target_width=360,
        target_height=640,
        fps=24,
        video_preset="ultrafast",
        video_crf=28,
        facecam=FacecamConfig(enabled=False),
        subtitles=SubtitlesConfig(enabled=True, font="Impact", fonts_dir=tmp_path / "fonts"),
        music=MusicConfig(enabled=False),
    )
    edited = edit_clip(
        clip_path=raw_clip,
        editor_cfg=editor_cfg,
        metadata_path=raw_meta,
        output_dir=tmp_path / "cclips",
        upload_to_drive=False,
        whisper_model=fake_whisper,
        allow_font_download=False,
    )

    _, _, out_dur, _ = probe_video_info(edited.output_path)
    # target_duration_seconds (6.0s) + default branding end_card_seconds (1.6s) = 7.6s
    assert out_dur == pytest.approx(6.0 + editor_cfg.branding.end_card_seconds, abs=0.45)
    assert edited.word_count == 2  # "leadonly" inside trimmed lead was dropped cleanly
    assert edited.transcript == "keptone kepttwo"


def test_stage1_ingest_resumable_24h_sections_pause_and_resume_past_lookback(
    tmp_path: Path,
) -> None:
    cfg = load_config(Path("config.json"))
    assert cfg.moments is not None and cfg.drive is not None and cfg.schedule is not None
    cfg = replace(
        cfg,
        channels=[],
        download=replace(
            cfg.download,
            output_dir=tmp_path / "downloads",
            chunks_dir=tmp_path / "chunks",
            section_duration_seconds=5400,
            long_video_threshold_seconds=7200,
            full_download_max_hours=6.0,
            long_video_max_height=720,
        ),
        moments=replace(
            cfg.moments,
            clips_dir=tmp_path / "aclips",
            clip_history_file=tmp_path / "clip_history.json",
            section_overlap_seconds=15.0,
        ),
        storage=replace(
            cfg.storage,
            mode="auto",
            lite_aclips_cap=2,
            delete_after_upload=True,
        ),
        drive=replace(cfg.drive, token_file=tmp_path / "tok.json", credentials_file=tmp_path / "cred.json"),
        schedule=replace(cfg.schedule, timezone="UTC", state_file=tmp_path / "sched_state.json"),
    )

    service = _QuotaAndErrorDriveService(
        quota_payload={
            "storageQuota": {"limit": str(15 * GIB), "usage": str(4 * GIB)},
            "user": {"emailAddress": "free15@example.com"},
        }
    )
    drive = GoogleDriveClient(service=service, config=cfg.drive)

    long_video = ScannedVideo(
        channel_name="LongVOD",
        channel_id="UC_LONG",
        video_id="vod_24h_01",
        title="Four Hour Stream",
        url="https://www.youtube.com/watch?v=vod_24h_01",
        live_status="was_live",
        was_live=True,
        duration_seconds=14400.0,
        published_at=datetime(2026, 12, 5, 1, 0, tzinfo=timezone.utc),
        effective_at=datetime(2026, 12, 5, 1, 0, tzinfo=timezone.utc),
    )

    section_calls: list[tuple[float, float, int]] = []

    def _fake_download_section(*args: object, **kwargs: object) -> SectionDownloadResult:
        s = float(kwargs["start_seconds"])
        e = float(kwargs["end_seconds"])
        idx = int(kwargs["part_index"])
        assert kwargs.get("max_height") == 720  # lite_15gb + >2h enforces 720p
        section_calls.append((s, e, idx))
        part_mp4 = tmp_path / "downloads" / f"vod_24h_01_part{idx:03d}.mp4"
        part_mp4.parent.mkdir(parents=True, exist_ok=True)
        part_mp4.write_bytes(b"fake_section_" + str(idx).encode("utf-8"))
        return SectionDownloadResult(
            file_path=part_mp4,
            requested_start_sec=s,
            requested_end_sec=e,
            actual_duration_sec=e - s,
            ignored_sections=False,
        )

    def _fake_extract(
        chunk_path: Path,
        moments_cfg: MomentsConfig,
        **kwargs: object,
    ) -> list[ExtractedClip]:
        assert chunk_path.is_file()  # Section still on disk during extraction
        offset = float(kwargs.get("chunk_offset_seconds") or 0.0)
        part_tag = chunk_path.stem.split("_")[-1]
        # Part 0 emits 2 clips (hitting lite_aclips_cap=2); Part 1 & 2 emit 1 clip each to complete video.
        count = 2 if part_tag == "part000" else 1
        out: list[ExtractedClip] = []
        on_clip = kwargs.get("on_clip_extracted")
        for i in range(count):
            c = _make_extracted_clip(
                moments_cfg.clips_dir / "longvod",
                clip_id=f"vod_24h_01_{part_tag}_m{i}",
                channel_id="UC_LONG",
                channel_name="LongVOD",
                video_id="vod_24h_01",
                start_sec=offset + 100.0 + i * 200.0,
                end_sec=offset + 145.0 + i * 200.0,
                score=0.90 - i * 0.05,
            )
            out.append(c)
            if callable(on_clip):
                on_clip(c)
        return out

    with (
        patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader),
        patch("clipforge.scheduler.pipeline_stages.scan_channels_sequentially", return_value=[long_video]),
        patch(
            "clipforge.scheduler.pipeline_stages.extract_youtube_metadata_resilient",
            return_value={"id": "vod_24h_01", "duration": 14400.0},
        ),
        patch("clipforge.scheduler.pipeline_stages.download_video_section", side_effect=_fake_download_section),
        patch("clipforge.scheduler.pipeline_stages.extract_best_moments", side_effect=_fake_extract),
    ):
        run1 = run_stage1_ingest(
            cfg,
            force_window=True,
            upload_drive=True,
            dry_run=False,
            drive_client=drive,
        )

    assert run1["storage_mode"] == "lite_15gb"
    assert run1["uploaded_to_aclips"] == 2
    assert len(run1["paused_videos"]) == 1
    assert run1["paused_videos"][0]["reason"] == "paused_quota_cap"
    assert section_calls == [(0.0, 5400.0, 0)]
    # Zero leftover videos or raw clips on runner disk
    assert list((tmp_path / "downloads").glob("*.mp4")) == []
    assert list((tmp_path / "aclips").rglob("*.mp4")) == []

    # Simulate Stage 2 clearing Aclips/ before next run, AND scanner returning [] (>24h old VOD!).
    for f in list(drive.list_files("Aclips")):
        drive.delete_file(f.id)

    # Clear local ingestion_state so Run #2 MUST restore from Drive _clipforge_state/!
    (tmp_path / "ingestion_state.json").unlink(missing_ok=True)
    section_calls.clear()

    with (
        patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader),
        patch("clipforge.scheduler.pipeline_stages.scan_channels_sequentially", return_value=[]),
        patch(
            "clipforge.scheduler.pipeline_stages.extract_youtube_metadata_resilient",
            return_value={"id": "vod_24h_01", "duration": 14400.0},
        ),
        patch("clipforge.scheduler.pipeline_stages.download_video_section", side_effect=_fake_download_section),
        patch("clipforge.scheduler.pipeline_stages.extract_best_moments", side_effect=_fake_extract),
    ):
        run2 = run_stage1_ingest(
            cfg,
            force_window=True,
            upload_drive=True,
            dry_run=False,
            drive_client=drive,
        )

    assert "vod_24h_01" in run2["completed_videos"]
    assert section_calls == [(5385.0, 10785.0, 1), (10770.0, 14400.0, 2)]
    assert list((tmp_path / "downloads").glob("*.mp4")) == []
    assert list((tmp_path / "aclips").rglob("*.mp4")) == []


def test_stage2_plan_worker_finalize_matrix_dag_and_music_preassign(tmp_path: Path) -> None:
    cfg = load_config(Path("config.json"))
    assert cfg.moments is not None and cfg.drive is not None and cfg.editor is not None
    music_dir = tmp_path / "music"
    music_dir.mkdir(parents=True, exist_ok=True)
    tracks: list[MusicTrackConfig] = []
    for idx in range(1, 5):
        mp3 = music_dir / f"track_{idx}.mp3"
        mp3.write_bytes(b"ID3_FAKE_MP3")
        tracks.append(
            MusicTrackConfig(
                id=f"track_{idx}",
                title=f"Track {idx}",
                filename=mp3.name,
                energy="high",
                mood="hype",
                enabled=True,
            )
        )

    cfg = replace(
        cfg,
        drive=replace(cfg.drive, top_k=5, token_file=tmp_path / "tok.json", credentials_file=tmp_path / "cred.json"),
        moments=replace(cfg.moments, clips_dir=tmp_path / "aclips", clip_history_file=tmp_path / "clip_history.json"),
        editor=replace(
            cfg.editor,
            output_dir=tmp_path / "cclips",
            music=replace(
                cfg.editor.music,
                enabled=True,
                source="local",
                local_music_dir=music_dir,
                selection_mode="auto_pool",
                pool_strategy="round_robin",
                history_file=tmp_path / "music_history.json",
                tracks=tracks,
            ),
        ),
        storage=replace(cfg.storage, mode="auto", lite_matrix_workers=3, delete_after_upload=True),
    )

    service = _QuotaAndErrorDriveService(
        quota_payload={
            "storageQuota": {"limit": str(15 * GIB), "usage": str(5 * GIB)},
            "user": {"emailAddress": "free15@example.com"},
        }
    )
    drive = GoogleDriveClient(service=service, config=cfg.drive)
    drive.ensure_stage_folders(include_music=True, include_state=True)

    # Seed 5 raw clips in Aclips/
    seed_dir = tmp_path / "seed_aclips"
    for i in range(5):
        raw = _make_extracted_clip(
            seed_dir,
            clip_id=f"clip_mat_{i}",
            channel_id=f"UC_{i}",
            channel_name=f"Channel{i}",
            video_id=f"vid_{i}",
            start_sec=10.0 * (i + 1),
            end_sec=40.0 * (i + 1),
            score=0.95 - i * 0.03,
        )
        drive.upload_clip_with_metadata(raw, folder="Aclips")

    gh_out = tmp_path / "gh_output.txt"
    plan_path = tmp_path / "stage2_plan.json"

    with patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader):
        plan = stage2_plan(
            cfg,
            run_id="run_matrix_001",
            manifest_output=plan_path,
            github_output_path=gh_out,
            drive_client=drive,
        )

    assert plan["storage_mode"] == "lite_15gb"
    assert plan["worker_count"] == 3
    assert plan["selected_count"] == 5
    assert plan["plan_file_id"]
    gh_text = gh_out.read_text(encoding="utf-8")
    assert "has_work=true" in gh_text
    assert "worker_csv=0,1,2" in gh_text
    assert f"plan_file_id={plan['plan_file_id']}" in gh_text
    assert "worker_indices=" not in gh_text
    for forbidden_ch in ("[", "]", "{", "}"):
        assert forbidden_ch not in gh_text

    # Empty Aclips/ emits has_work=false and empty worker_csv='' with zero brackets/braces
    for f in list(drive.list_files("Aclips")):
        drive.delete_file(f.id)
    gh_empty_out = tmp_path / "gh_output_empty.txt"
    with patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader):
        empty_plan = stage2_plan(
            cfg,
            run_id="run_matrix_empty",
            github_output_path=gh_empty_out,
            drive_client=drive,
        )
    assert empty_plan["worker_count"] == 0
    assert empty_plan["selected_count"] == 0
    gh_empty_text = gh_empty_out.read_text(encoding="utf-8")
    assert "has_work=false" in gh_empty_text
    assert "worker_csv=\n" in gh_empty_text
    for forbidden_ch in ("[", "]", "{", "}"):
        assert forbidden_ch not in gh_empty_text

    # Re-seed Aclips/ for worker execution below by cloning plan items from initial run
    for i in range(5):
        raw = _make_extracted_clip(
            seed_dir,
            clip_id=f"clip_mat_{i}",
            channel_id=f"UC_{i}",
            channel_name=f"Channel{i}",
            video_id=f"vid_{i}",
            start_sec=10.0 * (i + 1),
            end_sec=40.0 * (i + 1),
            score=0.95 - i * 0.03,
        )
        drive.upload_clip_with_metadata(raw, folder="Aclips")
    with patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader):
        plan = stage2_plan(
            cfg,
            run_id="run_matrix_001",
            manifest_output=plan_path,
            drive_client=drive,
        )

    all_shard_ids = [c["clip_id"] for w in plan["workers"] for c in w["clips"]]
    assert len(all_shard_ids) == 5
    assert len(set(all_shard_ids)) == 5  # Disjoint shards

    assigned_tracks = [c["assigned_music_track_id"] for w in plan["workers"] for c in w["clips"]]
    assert len(set(assigned_tracks)) == 4  # All 4 unique tracks distributed cleanly across shards!

    edited_calls: list[tuple[str, str | None, bool]] = []

    def _fake_edit_worker(
        clip_path: Path,
        editor_cfg: EditorConfig,
        output_dir: Path | None = None,
        drive_client: GoogleDriveClient | None = None,
        upload_to_drive: bool = False,
        **kwargs: object,
    ) -> EditedClipResult:
        out_dir = Path(output_dir or tmp_path)
        out_dir.mkdir(parents=True, exist_ok=True)
        meta_path = kwargs.get("metadata_path")
        meta_dict = json.loads(Path(meta_path).read_text(encoding="utf-8")) if meta_path else {}
        cid = str(meta_dict.get("clip_id") or clip_path.stem)
        assigned_tid = kwargs.get("assigned_music_track_id")
        edited_calls.append((cid, str(assigned_tid) if assigned_tid else None, bool(kwargs.get("record_music_history"))))

        out_mp4 = out_dir / f"{cid}_edited.mp4"
        out_meta = out_dir / f"{cid}_edited.json"
        out_mp4.write_bytes(b"edited_bytes_" + cid.encode("utf-8"))
        out_meta.write_text(json.dumps({**meta_dict, "clip_id": cid, "stage": "cclips"}), encoding="utf-8")
        assert drive_client is not None and upload_to_drive is True
        vf = drive_client.upload_file(out_mp4, folder="Cclips", mimetype="video/mp4", app_properties={"clip_id": cid})
        mf = drive_client.upload_file(out_meta, folder="Cclips", mimetype="application/json")
        return EditedClipResult(
            clip_id=cid,
            source_clip_path=clip_path,
            output_path=out_mp4,
            metadata_path=out_meta,
            channel_name=str(meta_dict.get("channel_name") or "Ch"),
            hook_title=str(meta_dict.get("hook_title") or cid),
            width=1080,
            height=1920,
            duration_seconds=30.0,
            facecam_detected=False,
            facecam_layout="none",
            subtitle_font="Montserrat Captions",
            subtitle_animation="karaoke_color_fill",
            subtitle_filter="thick_outer_stroke",
            word_count=5,
            end_card_applied=True,
            video_id=str(meta_dict.get("video_id") or ""),
            start_sec=meta_dict.get("start_sec"),
            end_sec=meta_dict.get("end_sec"),
            drive_video_file_id=vf.id,
            drive_metadata_file_id=mf.id,
            music_track={"id": str(assigned_tid), "title": str(assigned_tid)} if assigned_tid else None,
        )

    worker_reports = []
    with (
        patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader),
        patch("clipforge.scheduler.pipeline_stages.edit_clip", side_effect=_fake_edit_worker),
    ):
        for w_idx in range(plan["worker_count"]):
            rep = stage2_worker(
                cfg,
                run_id="run_matrix_001",
                worker_index=w_idx,
                drive_client=drive,
            )
            worker_reports.append(rep)

    assert sum(r["edited_count"] for r in worker_reports) == 5
    assert sum(r["deleted_aclips_count"] for r in worker_reports) == 5
    assert all(rec_hist is False for _, _, rec_hist in edited_calls)
    # All Aclips deleted permanently after Cclips/ upload!
    assert len(drive.list_files("Aclips")) == 0
    assert len([f for f in drive.list_files("Cclips") if f.name.endswith(".mp4")]) == 5

    # Remove local histories to verify stage2_finalize merges cleanly from Drive deltas + _clipforge_state
    (tmp_path / "clip_history.json").unlink(missing_ok=True)
    (tmp_path / "music_history.json").unlink(missing_ok=True)

    with patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader):
        fin = stage2_finalize(cfg, run_id="run_matrix_001", drive_client=drive)

    assert fin["deltas_merged"] == 3
    assert fin["deltas_deleted"] == 3
    assert fin["new_clip_entries"] == 5
    assert fin["plan_deleted"] is True
    assert len(load_clip_history_file(tmp_path / "clip_history.json")) == 5

    music_state = json.loads((tmp_path / "music_history.json").read_text(encoding="utf-8"))
    assert len(music_state["history"]) == 5

    # Verify Drive _clipforge_state/ holds merged clip_history & music_history and zero deltas
    state_files = {f.name for f in drive.list_files(DriveStateStore(drive).ensure_state_folder())}
    assert "clip_history.json" in state_files
    assert "music_history.json" in state_files
    assert not any(name.startswith("delta_") for name in state_files)


def test_stage3_configured_platforms_gate_partial_retry_and_permanent_delete(
    tmp_path: Path,
) -> None:
    cfg = load_config(Path("config.json"))
    assert cfg.schedule is not None and cfg.drive is not None and cfg.moments is not None
    cfg = replace(
        cfg,
        drive=replace(cfg.drive, token_file=tmp_path / "tok.json", credentials_file=tmp_path / "cred.json"),
        moments=replace(cfg.moments, clip_history_file=tmp_path / "clip_history.json"),
        schedule=replace(
            cfg.schedule,
            timezone="UTC",
            state_file=tmp_path / "sched_state.json",
            platforms=("youtube", "instagram", "facebook"),
        ),
        storage=replace(cfg.storage, mode="lite_15gb", delete_after_upload=True),
    )

    service = _QuotaAndErrorDriveService()
    drive = GoogleDriveClient(service=service, config=cfg.drive)
    drive.ensure_stage_folders(include_state=True)

    now_utc = datetime(2026, 12, 6, 7, 0, tzinfo=timezone.utc)
    for cid, vid, s, e in (("clip_yt_only", "v_a", 10.0, 45.0), ("clip_partial", "v_b", 50.0, 85.0)):
        mp4 = tmp_path / "seed" / f"{cid}_edited.mp4"
        mp4.parent.mkdir(parents=True, exist_ok=True)
        mp4.write_bytes(b"edited_clip_bytes")
        meta = mp4.with_suffix(".json")
        meta.write_text(
            json.dumps(
                {
                    "clip_id": cid,
                    "video_id": vid,
                    "start_sec": s,
                    "end_sec": e,
                    "created_at": (now_utc - timedelta(hours=2 if cid == "clip_yt_only" else 1)).isoformat(),
                    "hook_title": cid,
                }
            ),
            encoding="utf-8",
        )
        drive.upload_file(
            mp4,
            "Cclips",
            mimetype="video/mp4",
            app_properties={"clip_id": cid, "video_id": vid, "start_sec": str(s), "end_sec": str(e)},
        )
        drive.upload_file(meta, "Cclips", mimetype="application/json")

    yt_calls: list[str] = []

    def _mock_upload_a(video_path: Path, metadata: object, uploader_cfg: object, platforms: object, **kw: object):
        cid = getattr(metadata, "clip_id")
        res = []
        for p in platforms:  # type: ignore[attr-defined]
            if p == "youtube":
                yt_calls.append(cid)
                res.append(PlatformUploadResult(platform="youtube", clip_id=cid, success=True, dry_run=False, status="uploaded"))
            elif p == "instagram":
                res.append(PlatformUploadResult(platform="instagram", clip_id=cid, success=False, dry_run=False, status="missing_public_url"))
            elif p == "facebook":
                res.append(PlatformUploadResult(platform="facebook", clip_id=cid, success=False, dry_run=False, status="missing_credentials"))
        return res

    # Case A: IG missing_public_url + FB missing_credentials -> YT-only success permanently deletes clip_yt_only!
    with (
        patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader),
        patch("clipforge.scheduler.manager.upload_to_platforms", side_effect=_mock_upload_a),
    ):
        rep_a = run_next_upload_slot(cfg, source="drive", drive_client=drive, now=now_utc, dry_run=False)

    assert rep_a.clip_id == "clip_yt_only"
    assert rep_a.reason == "uploaded"
    assert yt_calls == ["clip_yt_only"]
    remaining_names = {f.name for f in drive.list_files("Cclips")}
    assert "clip_yt_only_edited.mp4" not in remaining_names
    assert "clip_partial_edited.mp4" in remaining_names
    # Permanently saved in Drive _clipforge_state/clip_history.json!
    assert any(e.clip_name == "clip_yt_only" for e in load_clip_history_file(tmp_path / "clip_history.json"))

    # Case B: YT succeeds + FB fails transiently -> preserves clip in Cclips/ with uploaded_platforms=["youtube"].
    # Retry runs ONLY FB without re-uploading YouTube!
    fb_attempt = {"count": 0}

    def _mock_upload_b(video_path: Path, metadata: object, uploader_cfg: object, platforms: object, **kw: object):
        cid = getattr(metadata, "clip_id")
        res = []
        for p in platforms:  # type: ignore[attr-defined]
            if p == "youtube":
                yt_calls.append(cid)
                res.append(PlatformUploadResult(platform="youtube", clip_id=cid, success=True, dry_run=False, status="uploaded"))
            elif p == "instagram":
                res.append(PlatformUploadResult(platform="instagram", clip_id=cid, success=False, dry_run=False, status="missing_public_url"))
            elif p == "facebook":
                fb_attempt["count"] += 1
                if fb_attempt["count"] == 1:
                    res.append(PlatformUploadResult(platform="facebook", clip_id=cid, success=False, dry_run=False, status="failed", error="HTTP 500"))
                else:
                    res.append(PlatformUploadResult(platform="facebook", clip_id=cid, success=True, dry_run=False, status="uploaded"))
        return res

    with (
        patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader),
        patch("clipforge.scheduler.manager.upload_to_platforms", side_effect=_mock_upload_b),
    ):
        rep_b1 = run_next_upload_slot(cfg, source="drive", drive_client=drive, now=now_utc + timedelta(minutes=10), dry_run=False)
        assert rep_b1.reason == "partial_platform_failure"
        assert yt_calls == ["clip_yt_only", "clip_partial"]
        # Still in Cclips/ with uploaded_platforms recorded
        still_cclips = [f for f in drive.list_files("Cclips") if f.name == "clip_partial_edited.mp4"]
        assert len(still_cclips) == 1
        assert still_cclips[0].app_properties.get("uploaded_platforms") == "youtube"

        # Retry slot: skips YouTube, completes Facebook, permanently deletes Cclips/ pair!
        rep_b2 = run_next_upload_slot(cfg, source="drive", drive_client=drive, now=now_utc + timedelta(minutes=20), dry_run=False)

    assert rep_b2.reason == "uploaded"
    assert yt_calls == ["clip_yt_only", "clip_partial"]  # YouTube was NOT called a 2nd time!
    assert fb_attempt["count"] == 2
    assert len(drive.list_files("Cclips")) == 0
    assert any(e.clip_name == "clip_partial" for e in load_clip_history_file(tmp_path / "clip_history.json"))


def test_manual_long_video_sections_cleanup_and_cli_lazy_imports(tmp_path: Path) -> None:
    cfg = load_config(Path("config.json"))
    cfg = replace(
        cfg,
        download=replace(
            cfg.download,
            output_dir=tmp_path / "dl",
            chunks_dir=tmp_path / "ch",
            section_duration_seconds=5400,
            long_video_threshold_seconds=7200,
            full_download_max_hours=6.0,
            long_video_max_height=720,
        ),
        moments=replace(cfg.moments, section_overlap_seconds=15.0),
    )

    sec_calls: list[tuple[float, float, int | None]] = []

    def _fake_sec(*args: object, **kwargs: object) -> SectionDownloadResult:
        s = float(kwargs["start_seconds"])
        e = float(kwargs["end_seconds"])
        mh = kwargs.get("max_height")
        sec_calls.append((s, e, int(mh) if mh is not None else None))
        p = tmp_path / "dl" / f"manual_p{int(kwargs['part_index']):03d}.mp4"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"section_bytes")
        return SectionDownloadResult(
            file_path=p,
            requested_start_sec=s,
            requested_end_sec=e,
            actual_duration_sec=e - s,
        )

    def _fake_extract(chunk_path: Path, moments_cfg: MomentsConfig, **kwargs: object) -> list[ExtractedClip]:
        assert chunk_path.is_file()
        off = float(kwargs.get("chunk_offset_seconds") or 0.0)
        return [
            _make_extracted_clip(
                moments_cfg.clips_dir,
                clip_id=f"man_{int(off)}",
                channel_id="manual",
                channel_name="Manual",
                video_id="manual12345",
                start_sec=off + 10.0,
                end_sec=off + 45.0,
                score=0.92 - off / 100000.0,
            )
        ]

    def _fake_edit(clip_path: Path, editor_cfg: EditorConfig, output_dir: Path | None = None, **kwargs: object) -> EditedClipResult:
        out = Path(output_dir or tmp_path / "out")
        out.mkdir(parents=True, exist_ok=True)
        out_mp4 = out / f"{clip_path.stem}_edited.mp4"
        out_meta = out / f"{clip_path.stem}_edited.json"
        out_mp4.write_bytes(b"edited")
        out_meta.write_text("{}", encoding="utf-8")
        return EditedClipResult(
            clip_id=clip_path.stem,
            source_clip_path=clip_path,
            output_path=out_mp4,
            metadata_path=out_meta,
            channel_name="Manual",
            hook_title="Manual Long",
            width=1080,
            height=1920,
            duration_seconds=35.0,
            facecam_detected=False,
            facecam_layout="none",
            subtitle_font="Cinzel",
            subtitle_animation="karaoke_color_fill",
            subtitle_filter="thick_outer_stroke",
            word_count=3,
            end_card_applied=True,
        )

    with (
        patch("clipforge.manual.extract_youtube_metadata_resilient", return_value={"id": "manual12345", "duration": 10000.0}),
        patch("clipforge.manual.download_video_section", side_effect=_fake_sec),
        patch("clipforge.manual.extract_best_moments", side_effect=_fake_extract),
        patch("clipforge.manual.edit_clip", side_effect=_fake_edit),
    ):
        report = run_manual_clip(
            cfg,
            url="https://youtu.be/manual12345",
            max_clips=1,
            output_dir=tmp_path / "manual_out",
            cleanup_source=True,
        )

    # 10000s (~2.78h): part 0 (0..5400) + part 1 (5385..10000) capped at 720p!
    assert sec_calls == [(0.0, 5400.0, 720), (5385.0, 10000.0, 720)]
    assert report.candidates_extracted == 2
    assert len(report.edited_clips) == 1
    assert list((tmp_path / "dl").glob("*.mp4")) == []

    # Verify importing clipforge.cli never loads cv2 or mediapipe eagerly
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import clipforge.cli, sys; assert 'cv2' not in sys.modules and 'mediapipe' not in sys.modules",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_stage1_ingest_persists_checkpoint_when_clip_upload_exhausts_retries(tmp_path: Path) -> None:
    """If an individual clip upload still fails after all Drive retries, ingestion_state.json is saved."""
    cfg = load_config(Path("config.json"))
    assert cfg.moments is not None and cfg.drive is not None and cfg.schedule is not None
    cfg = replace(
        cfg,
        channels=[],
        download=replace(
            cfg.download,
            output_dir=tmp_path / "dl",
            chunks_dir=tmp_path / "ch",
            long_video_threshold_seconds=7200,
        ),
        moments=replace(
            cfg.moments,
            clips_dir=tmp_path / "aclips",
            clip_history_file=tmp_path / "clip_history.json",
        ),
        drive=replace(cfg.drive, token_file=tmp_path / "tok.json", credentials_file=tmp_path / "cred.json"),
        schedule=replace(cfg.schedule, timezone="UTC", state_file=tmp_path / "sched.json"),
    )

    service = _QuotaAndErrorDriveService()
    drive = GoogleDriveClient(service=service, config=cfg.drive, sleep_fn=lambda _: None, max_attempts=2)
    video = ScannedVideo(
        channel_name="Speed",
        channel_id="UC_1",
        video_id="vid_fail_upload",
        title="Stream",
        url="https://www.youtube.com/watch?v=vid_fail_upload",
        live_status="was_live",
        was_live=True,
        duration_seconds=9000.0,
        published_at=datetime(2026, 12, 26, 1, 0, tzinfo=timezone.utc),
        effective_at=datetime(2026, 12, 26, 1, 0, tzinfo=timezone.utc),
    )

    def _fake_section(*_args: object, **kwargs: object) -> SectionDownloadResult:
        s = float(kwargs["start_seconds"])
        e = float(kwargs["end_seconds"])
        p_idx = int(kwargs["part_index"])
        p = tmp_path / "dl" / f"part{p_idx:03d}.mp4"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"part")
        return SectionDownloadResult(
            file_path=p,
            requested_start_sec=s,
            requested_end_sec=e,
            actual_duration_sec=e - s,
        )

    part_call = {"count": 0}
    checkpoint_seen_on_part0 = {"exists": False}

    def _fake_extract(chunk_path: Path, moments_cfg: MomentsConfig, **kwargs: object) -> list[ExtractedClip]:
        idx = part_call["count"]
        part_call["count"] += 1
        c = _make_extracted_clip(
            moments_cfg.clips_dir,
            clip_id=f"clip_p{idx}",
            channel_id="UC_1",
            channel_name="Speed",
            video_id="vid_fail_upload",
            start_sec=10.0 + idx * 5400.0,
            end_sec=40.0 + idx * 5400.0,
            score=0.9,
        )
        on_clip = kwargs.get("on_clip_extracted")
        if callable(on_clip):
            on_clip(c)
        if idx == 0:
            checkpoint_seen_on_part0["exists"] = (tmp_path / "ingestion_state.json").is_file()
        return [c]

    def _fail_first_clip_only(clip: ExtractedClip, folder: str = "Aclips", overwrite: bool = True) -> tuple[object, object]:
        if clip.clip_id == "clip_p0":
            raise BrokenPipeError(32, "Broken pipe")
        return GoogleDriveClient.upload_clip_with_metadata(drive, clip, folder=folder, overwrite=overwrite)

    with (
        patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader),
        patch("clipforge.scheduler.pipeline_stages.scan_channels_sequentially", return_value=[video]),
        patch(
            "clipforge.scheduler.pipeline_stages.extract_youtube_metadata_resilient",
            return_value={"id": "vid_fail_upload", "duration": 9000.0},
        ),
        patch("clipforge.scheduler.pipeline_stages.download_video_section", side_effect=_fake_section),
        patch("clipforge.scheduler.pipeline_stages.extract_best_moments", side_effect=_fake_extract),
        patch.object(drive, "upload_clip_with_metadata", side_effect=_fail_first_clip_only),
    ):
        report = run_stage1_ingest(
            cfg,
            force_window=True,
            upload_drive=True,
            dry_run=False,
            drive_client=drive,
        )

    assert report["executed"] is True
    assert checkpoint_seen_on_part0["exists"] is True
    assert report["uploaded_to_aclips"] == 1
    assert len(report["upload_failures"]) == 1
    assert report["upload_failures"][0]["clip_id"] == "clip_p0"
    # Checkpoint MUST be saved locally and synced to Drive even after clip upload exhaustion
    ing_file = tmp_path / "ingestion_state.json"
    assert ing_file.is_file()
    saved = json.loads(ing_file.read_text(encoding="utf-8"))
    assert "vid_fail_upload" in saved["videos"]
    assert "vid_fail_upload" in report["completed_videos"]


def test_edit_pipeline_and_all_workflows_yaml_bracket_free_and_security() -> None:
    root = Path(__file__).resolve().parent.parent
    workflows_dir = root / ".github" / "workflows"
    workflow_files = sorted(workflows_dir.glob("*.yml"))
    assert len(workflow_files) in (10, 11)

    for wf_path in workflow_files:
        raw = wf_path.read_text(encoding="utf-8")
        doc = yaml.safe_load(raw)
        assert isinstance(doc, dict), f"{wf_path.name} failed YAML parse"
        has_perms = "permissions" in doc or any(
            isinstance(j, dict) and "permissions" in j for j in (doc.get("jobs") or {}).values()
        )
        assert has_perms, f"{wf_path.name} missing explicit permissions"
        for job_name, job in (doc.get("jobs") or {}).items():
            for step in job.get("steps") or []:
                run_block = step.get("run") or ""
                assert "${{" not in run_block, (
                    f"{wf_path.name} job '{job_name}' has expression inside run: block"
                )

    edit_raw = (workflows_dir / "edit-pipeline.yml").read_text(encoding="utf-8")
    edit_doc = yaml.safe_load(edit_raw)
    assert "worker_indices" not in edit_raw

    ingest_job = edit_doc["jobs"]["stage1-ingest"]
    assert "run_id" in (ingest_job.get("outputs") or {})
    ingest_step = next(s for s in ingest_job["steps"] if s.get("id") == "ingest")
    assert ingest_step["env"]["GITHUB_RUN_ID_VAL"] == "${{ github.run_id }}"
    assert "run_id=${GITHUB_RUN_ID_VAL}" in (ingest_step.get("run") or "")

    plan_job = edit_doc["jobs"]["stage2-plan"]
    assert set(plan_job["outputs"].keys()) == {
        "run_id",
        "has_work",
        "worker_csv",
        "worker_count",
        "selected_count",
        "plan_file_id",
    }
    plan_step = next(s for s in plan_job["steps"] if s.get("id") == "plan")
    assert plan_step["env"]["RUN_ID_VAL"] == "${{ needs.stage1-ingest.outputs.run_id || github.run_id }}"
    assert "run_attempt" not in str(plan_step["env"]["RUN_ID_VAL"])
    assert plan_step["env"]["PYTHONUNBUFFERED"] == "1"
    plan_env_keys = set()
    for step in plan_job["steps"]:
        plan_env_keys.update((step.get("env") or {}).keys())
    # Minimal Drive credentials only in stage2-plan
    for forbidden_secret in (
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "OPENAI_API_KEY",
        "YOUTUBE_TOKEN_JSON",
        "INSTAGRAM_ACCESS_TOKEN",
        "FACEBOOK_ACCESS_TOKEN",
        "GMAIL_APP_PASSWORD",
        "YT_COOKIES_TXT",
    ):
        assert forbidden_secret not in plan_env_keys

    edit_job = edit_doc["jobs"]["stage2-edit"]
    assert "needs.stage2-plan.outputs.has_work == 'true'" in str(edit_job["if"])
    assert "needs.stage2-plan.outputs.worker_csv != ''" in str(edit_job["if"])
    assert (
        edit_job["strategy"]["matrix"]["worker"]
        == "${{ fromJson(format('[{0}]', needs.stage2-plan.outputs.worker_csv)) }}"
    )
    exec_step = next(s for s in edit_job["steps"] if "Execute Stage 2" in s.get("name", ""))
    assert exec_step["env"]["WORKER_IDX"] == "${{ matrix.worker }}"

    fin_job = edit_doc["jobs"]["stage2-finalize"]
    assert "always()" in str(fin_job["if"])
    assert "needs.stage2-plan.outputs.has_work == 'true'" in str(fin_job["if"])
    assert not re.search(r"worker_indices", edit_raw)


def test_cli_stage2_plan_dispatch_and_nonblank_stderr_on_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from clipforge.cli import main as cli_main

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"brand_name": "ClipForge", "channels": []}), encoding="utf-8")
    gh_out = tmp_path / "github_output.txt"

    captured_kwargs: dict[str, object] = {}

    def _fake_stage2_plan(**kwargs: object) -> dict[str, object]:
        captured_kwargs.update(kwargs)
        out_path = kwargs.get("github_output_path")
        if isinstance(out_path, Path):
            out_path.write_text("run_id=52627526341\nhas_work=false\nworker_csv=\n", encoding="utf-8")
        return {
            "run_id": kwargs.get("run_id"),
            "worker_count": 0,
            "selected_count": 0,
            "workers": [],
        }

    monkeypatch.setattr("clipforge.cli.stage2_plan", _fake_stage2_plan)
    rc = cli_main(
        [
            "--config",
            str(cfg_path),
            "stage2-plan",
            "--run-id",
            "52627526341",
            "--github-output",
            str(gh_out),
            "--dry-run",
        ]
    )
    assert rc == 0
    assert captured_kwargs["run_id"] == "52627526341"
    assert captured_kwargs["github_output_path"] == gh_out
    assert captured_kwargs["dry_run"] is True
    out = capsys.readouterr().out
    assert json.loads(out)["run_id"] == "52627526341"
    assert "run_id=52627526341" in gh_out.read_text(encoding="utf-8")

    # Subprocess failure must emit explicit error/traceback to stderr (never silent exit 1).
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "clipforge.cli",
            "--config",
            str(cfg_path),
            "stage2-plan",
            "--run-id",
            "52627526341",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    assert proc.stderr.strip() != ""
    assert "stage2-plan" in proc.stderr
    assert "FileNotFoundError" in proc.stderr or "Fatal error" in proc.stderr
