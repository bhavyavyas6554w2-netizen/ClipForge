"""Chaos, fuzz, boundary, and concurrency stress tests across the ClipForge backend."""

from __future__ import annotations

import base64
import io
import json
import math
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
import requests
from PIL import Image

from clipforge.ai import AIConfig
from clipforge.analytics.aggregator import collect_analytics_snapshot
from clipforge.campaigns.submissions import (
    append_campaign_submission,
    load_campaign_submissions,
)
from clipforge.cli import main as cli_main
from clipforge.config import (
    BrandingConfig,
    CustomPlatformAnalyticsConfig,
    CustomPlatformConfig,
    MomentsConfig,
    ScheduleConfig,
    SubtitlesConfig,
    UploaderConfig,
    load_config,
)
from clipforge.editor.branding import (
    _apply_logo_shape,
    create_end_card_png,
    create_watermark_png,
    load_brand_logo_image,
    resolve_watermark_xy,
)
from clipforge.editor.fonts import ResolvedFont
from clipforge.editor.subtitles import (
    SubtitleLine,
    SubtitleWord,
    coerce_subtitle_words,
    extract_word_timestamps_for_clip,
    format_ass_timestamp,
    generate_ass_subtitles,
)
from clipforge.healer.memory import (
    MAX_ACTIVITY_LOG_ENTRIES,
    HealerMemoryStore,
)
from clipforge.manual import (
    extract_video_id_from_url,
    run_manual_clip,
    validate_manual_video_url,
)
from clipforge.scanner.dedup import (
    ClipHistoryEntry,
    load_clip_history_file,
    record_clips_in_history,
)
from clipforge.scanner.ingestion import IngestionStateStore
from clipforge.scanner.moment_extractor import (
    MomentCandidate,
    TranscriptSegment,
    TranscriptWord,
    build_moment_candidates,
    detect_audio_energy_peaks,
    extract_best_moments,
    score_candidates_with_freellm,
)
from clipforge.scanner.selector import ClipCandidateRecord, rank_clips
from clipforge.scheduler.manager import (
    DailyRunReport,
    DailyUploadPlan,
    QueuedClip,
    SchedulerState,
    SlotExecutionReport,
    plan_daily_uploads,
    run_next_upload_slot,
)
from clipforge.storage.gdrive import DriveFile, GoogleDriveClient
from clipforge.storage.state_store import DriveStateStore
from clipforge.uploader.direct_upload import (
    _normalize_history_doc,
    resolve_direct_upload_metadata,
    run_direct_upload,
)
from clipforge.uploader.models import PlatformUploadResult
from clipforge.utils.profanity import (
    sanitize_hashtags,
    sanitize_text,
    sanitize_word_token,
)
from tests.test_logo_and_direct_upload import (
    _DirectUploadFakeDriveService,
    _seed_drive_video,
)
from tests.test_phase2 import _FakeMediaDownloader


# ---------------------------------------------------------------------------
# 1. Extreme Scale & Boundary Inputs
# ---------------------------------------------------------------------------


def test_ass_timestamps_24h_plus_and_non_finite_safety(tmp_path: Path) -> None:
    # 24h boundary & multi-hour timestamps
    assert format_ass_timestamp(0.0) == "0:00:00.00"
    assert format_ass_timestamp(-999.0) == "0:00:00.00"
    assert format_ass_timestamp(35999.99) == "9:59:59.99"
    assert format_ass_timestamp(86399.99) == "23:59:59.99"
    assert format_ass_timestamp(86400.0) == "24:00:00.00"
    assert format_ass_timestamp(90061.5) == "25:01:01.50"

    # Non-finite or bad inputs never raise OverflowError or ValueError
    assert format_ass_timestamp(float("nan")) == "0:00:00.00"
    assert format_ass_timestamp(float("-inf")) == "0:00:00.00"
    assert format_ass_timestamp(float("inf")) == "99:59:59.99"

    # Coerce words containing non-finite & None values plus 24h timestamps
    words = coerce_subtitle_words(
        [
            {"word": "ok", "start": float("nan"), "end": 1.0},
            {"word": "inf", "start": float("inf"), "end": float("inf")},
            {"word": "late", "start": 86395.0, "end": 86398.5},
            {"word": "inf_end", "start": 86398.6, "end": float("inf")},
            {"word": "nullstart", "start": None, "end": 2.0},
        ],
        max_duration=86400.0,
    )
    texts = [w.text for w in words]
    assert "ok" not in texts
    assert "inf" not in texts
    assert "late" in texts
    assert all(math.isfinite(w.start) and math.isfinite(w.end) for w in words)

    out_ass = tmp_path / "24h_test.ass"
    resolved_font = ResolvedFont(
        preset_name="Cinzel",
        ass_font_name="Cinzel",
        font_path=None,
        fonts_dir=tmp_path,
        weight="bold",
        source="fallback",
    )
    sub_cfg = SubtitlesConfig(font="Cinzel")
    ass_path, _ = generate_ass_subtitles(
        lines=[SubtitleLine(words=words, start=words[0].start, end=words[-1].end)],
        out_ass_path=out_ass,
        subtitles_cfg=sub_cfg,
        resolved_font=resolved_font,
    )
    ass_text = ass_path.read_text(encoding="utf-8")
    assert "23:59:55.00" in ass_text


def test_24h_video_100plus_clips_moment_scoring_and_scheduling_overflow(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    duration_24h = 86400.0
    # 125 separated peaks along a 24h timeline (~every 680s)
    num_steps = 4320
    times = np.linspace(0.0, duration_24h, num_steps, endpoint=False)
    z_scores = np.full(num_steps, -0.5, dtype=np.float64)
    segments: list[TranscriptSegment] = []

    peak_centers = [300.0 + i * 680.0 for i in range(125)]
    for idx, t in enumerate(peak_centers):
        grid_idx = int(round((t / duration_24h) * (num_steps - 1)))
        z_scores[grid_idx] = 2.8 + (idx % 5) * 0.1
        w = TranscriptWord(word=f"word{idx}", start=t - 12.0, end=t + 12.0, probability=0.95)
        segments.append(
            TranscriptSegment(
                start=t - 15.0,
                end=t + 15.0,
                text=f"Insane highlight moment number {idx}!",
                words=[w],
            )
        )

    fake_wav = tmp_path / "24h.wav"
    fake_wav.write_bytes(b"RIFF")

    monkeypatch.setattr(
        "clipforge.scanner.moment_extractor.librosa.load",
        lambda *a, **kw: (np.zeros(1600, dtype=np.float32), 16000),
    )
    monkeypatch.setattr(
        "clipforge.scanner.moment_extractor._compute_energy_curve",
        lambda y, sr: (times, z_scores),
    )

    moments_cfg = MomentsConfig(
        clips_dir=tmp_path / "clips",
        min_clip_seconds=20.0,
        max_clip_seconds=60.0,
        target_clip_seconds=45.0,
        min_gap_seconds=15.0,
        energy_threshold_z=1.0,
    )
    peaks, out_times, out_z = detect_audio_energy_peaks(fake_wav, duration_24h, moments_cfg)
    assert len(peaks) >= 120

    candidates = build_moment_candidates(
        peaks=peaks,
        segments=segments,
        times=out_times,
        combined_z=out_z,
        chunk_duration=duration_24h,
        moments_cfg=moments_cfg,
    )
    assert len(candidates) >= 120

    # Mock LLM batch scoring across >40 batches & inject hostile score/tag payloads
    llm_batches_seen: list[int] = []

    def _mock_post(*args: Any, **kwargs: Any) -> Any:
        body = kwargs.get("json") or {}
        messages = body.get("messages") or []
        user_payload = json.loads(messages[-1]["content"])
        batch_cands = user_payload["candidates"]
        llm_batches_seen.append(len(batch_cands))
        scores_out = []
        for idx, c in enumerate(batch_cands):
            if idx % 17 == 0:
                scores_out.append(
                    {
                        "candidate_id": c["candidate_id"],
                        "score": "not_a_number",
                        "tags": "hype, clutch",
                    }
                )
            elif idx % 19 == 0:
                scores_out.append(
                    {
                        "candidate_id": c["candidate_id"],
                        "score": float("nan"),
                        "tags": None,
                    }
                )
            else:
                scores_out.append(
                    {
                        "candidate_id": c["candidate_id"],
                        "score": 8.5 if idx % 2 == 0 else 0.72,
                        "hook_title": "Epic Play",
                        "tags": ["viral", "gaming"],
                    }
                )
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {
            "choices": [{"message": {"content": json.dumps({"scores": scores_out})}}]
        }
        return resp

    ai_cfg = AIConfig(provider="openai", api_key="sk-test-" + "123456", model="gpt-4o-mini")
    monkeypatch.setattr("clipforge.scanner.moment_extractor.requests.post", _mock_post)
    scored = score_candidates_with_freellm(
        candidates=candidates,
        ai_cfg=ai_cfg,
        video_title="24h Marathon Stream",
        channel_name="Tester",
    )
    assert len(scored) == len(candidates)
    assert len(llm_batches_seen) >= 3  # batched in chunks of <= 40
    assert all(len(b) <= 40 for b in [range(n) for n in llm_batches_seen])
    assert all(0.0 <= s.composite_score <= 1.0 and math.isfinite(s.composite_score) for s in scored)

    # Top-100 cross-channel selection including a NaN composite score record
    records = [
        ClipCandidateRecord(
            clip_id=f"clip_{i:03d}",
            filename=f"clip_{i:03d}.mp4",
            channel_name="ChA",
            channel_id="cha",
            video_id="v24h",
            composite_score=float("nan") if i == 5 else 0.99 - (i * 0.001),
            duration_seconds=35.0,
        )
        for i in range(125)
    ]
    sel = rank_clips(records, top_k=100)
    assert len(sel.selected) == 100
    assert len(sel.remaining) == 25

    # Scheduler overflow handling with 120 Cclips (including duplicate clip_id robustness)
    now = datetime(2026, 12, 28, 7, 0, tzinfo=timezone.utc)
    cclips = [
        QueuedClip(
            clip_id="dup_id" if i < 2 else f"fresh_{i:03d}",
            filename=f"fresh_{i:03d}.mp4",
            source_folder="Cclips",
            created_at=now,
        )
        for i in range(120)
    ]
    pclips = [
        QueuedClip(
            clip_id=f"backlog_{i:03d}",
            filename=f"backlog_{i:03d}.mp4",
            source_folder="Pclips",
            created_at=now,
        )
        for i in range(10)
    ]
    plan = plan_daily_uploads(cclips=cclips, pclips=pclips, schedule_cfg=ScheduleConfig(daily_upload_cap=6))
    assert len(plan.scheduled) == 6
    assert len(plan.overflow_to_pclips) == 117  # 120 fresh - 3 scheduled fresh (50/50 split)


@pytest.mark.parametrize(
    "min_s,max_s,target_s,gap_s",
    [
        (60.0, 10.0, 30.0, 15.0),     # inverted min > max
        (0.0, 0.0, 0.0, -25.0),       # zeros & negative min_gap (previously infinite-looped)
        (-10.0, -5.0, -1.0, -50.0),   # all negatives
        (99999.0, 99999.0, 99999.0, 99999.0),  # absurdly huge bounds
        (float("nan"), float("inf"), float("nan"), float("-inf")),  # non-finite bounds
    ],
)
def test_absurd_inverted_durations_never_hang_or_crash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    min_s: float,
    max_s: float,
    target_s: float,
    gap_s: float,
) -> None:
    times = np.linspace(0.0, 120.0, 240)
    z = np.sin(times) + 2.0
    fake_wav = tmp_path / "weird.wav"
    fake_wav.write_bytes(b"RIFF")

    monkeypatch.setattr(
        "clipforge.scanner.moment_extractor.librosa.load",
        lambda *a, **kw: (np.zeros(1600, dtype=np.float32), 16000),
    )
    monkeypatch.setattr(
        "clipforge.scanner.moment_extractor._compute_energy_curve",
        lambda y, sr: (times, z),
    )

    cfg = MomentsConfig(
        clips_dir=tmp_path / "aclips",
        min_clip_seconds=min_s,
        max_clip_seconds=max_s,
        target_clip_seconds=target_s,
        min_gap_seconds=gap_s,
    )
    peaks, out_t, out_z = detect_audio_energy_peaks(fake_wav, 120.0, cfg)
    cands = build_moment_candidates(
        peaks=peaks,
        segments=[TranscriptSegment(start=1.0, end=119.0, text="one two three four five six seven")],
        times=out_t,
        combined_z=out_z,
        chunk_duration=120.0,
        moments_cfg=cfg,
    )
    assert isinstance(peaks, list)
    assert isinstance(cands, list)


def test_short_5s_video_and_bad_manual_bounds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 5-second video with min_duration=25s cleanly returns []
    short_mp4 = tmp_path / "short_5s.mp4"
    short_mp4.write_bytes(b"ftypmp42")
    monkeypatch.setattr("clipforge.scanner.moment_extractor.get_video_duration", lambda p: 5.0)
    cfg_m = MomentsConfig(clips_dir=tmp_path / "out", min_clip_seconds=25.0, max_clip_seconds=60.0)
    assert extract_best_moments(short_mp4, moments_cfg=cfg_m, channel_name="Ch") == []

    # max_clips=0 cleanly short-circuits extract_best_moments
    monkeypatch.setattr("clipforge.scanner.moment_extractor.get_video_duration", lambda p: 120.0)
    assert extract_best_moments(short_mp4, moments_cfg=cfg_m, channel_name="Ch", max_clips=0) == []

    # run_manual_clip rejects 0 / negative / inverted / NaN bounds cleanly with ValueError
    app_cfg = load_config(Path("config.json"))
    for bad_kw in [
        {"max_clips": 0},
        {"max_clips": -5},
        {"min_duration": 0.0, "max_duration": 30.0},
        {"min_duration": -10.0, "max_duration": 30.0},
        {"min_duration": 45.0, "max_duration": 20.0},
        {"min_duration": float("nan"), "max_duration": 30.0},
        {"min_duration": 20.0, "max_duration": float("inf")},
        {"min_duration": 99999.0, "max_duration": 99999.0},
    ]:
        with pytest.raises(ValueError):
            run_manual_clip(app_cfg, "https://www.youtube.com/watch?v=dQw4w9WgXcQ", **bad_kw)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 2. Corrupt / Hostile Media & Text Inputs
# ---------------------------------------------------------------------------


def test_hostile_profanity_regex_metacharacters_and_500char_metadata(tmp_path: Path) -> None:
    # Massive custom_blocked_words list with dangerous regex metacharacters
    hostile_terms = [
        "[",
        "(",
        "*",
        "?",
        "\\",
        "[unclosed(group",
        "a*b+c?\\",
        "(.*)+",
        "^$.|{}[]()\\",
    ] + [f"custom_term_{i}" for i in range(600)]

    words = coerce_subtitle_words(
        [
            {"word": "", "start": 0.0, "end": 0.5},
            {"word": "fuck", "start": 0.5, "end": 1.0},
            {"word": "bitch", "start": 1.0, "end": 1.5},
            {"word": "[unclosed(group", "start": 1.5, "end": 2.0},
            {"word": "custom_term_550", "start": 2.0, "end": 2.5},
        ],
        profanity_enabled=True,
        profanity_mode="mask",
        custom_blocked_words=hostile_terms,
    )
    rendered = [w.text for w in words]
    assert "fuck" not in rendered
    assert "bitch" not in rendered
    assert "custom_term_550" not in rendered
    assert len(rendered) == 4  # empty word dropped cleanly

    # Passing a single string accidentally as custom_blocked_words doesn't match single letters
    assert sanitize_text("hello world", custom_blocked_words="zzz") == "hello world"  # type: ignore[arg-type]
    assert sanitize_word_token("", custom_blocked_words=hostile_terms) == ""

    # 500-char title with emojis, newlines, quotes, profanity + 50 duplicate/profane hashtags
    app_cfg = load_config(Path("config.json"))
    app_cfg = replace(
        app_cfg,
        direct_upload=replace(
            app_cfg.direct_upload,
            title_template="{filename}",
            default_hashtags=tuple(
                [f"#tag{i % 10}" for i in range(40)]
                + ["#fuckyeah", "#shitpost", "#PornHub", "#viral", "#shorts"] * 3
            ),
            use_ai_metadata=False,
        ),
    )
    hostile_title = ("🔥🚀 " * 30) + "fuck shit \"quoted\" 'apostrophe'\r\n\nline2 " + ("X" * 400)
    vf = DriveFile(
        id="drv_hostile",
        name="clip_01.mp4",
        mime_type="video/mp4",
        size=1024,
        md5_checksum="deadbeef",
    )
    meta = resolve_direct_upload_metadata(
        app_cfg,
        vf,
        sidecar={
            "title": hostile_title,
            "hashtags": [f"#dup{i % 5}" for i in range(30)] + ["#nsfwXXX", "#bitchin"],
        },
    )
    assert len(meta.title) <= 100
    assert "\n" not in meta.title and "\r" not in meta.title
    assert "fuck" not in meta.title.lower()
    assert "#fuckyeah" not in meta.description.lower()
    assert "#shitpost" not in meta.description.lower()
    assert len(meta.tags) <= 15
    assert sanitize_hashtags(["#Fuck", "#fuck", "#clean", "clean"]) == ["#clean"]


def test_corrupt_hostile_brand_logo_payloads(tmp_path: Path) -> None:
    # 0x0 image helper resilience
    empty_img = Image.new("RGBA", (0, 0))
    shaped = _apply_logo_shape(empty_img, shape="circle", target_size=32)
    assert shaped.size == (0, 0)

    # SVG/HTML payload masquerading as image data URL
    svg_b64 = base64.b64encode(b"<svg><script>alert(1)</script></svg>").decode("ascii")
    html_b64 = base64.b64encode(b"<!doctype html><html>xss</html>").decode("ascii")
    bad_png_hdr = base64.b64encode(b"\x89PNG\r\n\x1a\nCORRUPT").decode("ascii")

    # 20 MB junk base64 string
    huge_junk = "data:image/png;base64," + ("A" * (20 * 1024 * 1024))

    for bad_url in [
        "not-even-a-url",
        f"data:image/svg+xml;base64,{svg_b64}",
        f"data:image/png;base64,{svg_b64}",
        f"data:image/jpeg;base64,{html_b64}",
        f"data:image/png;base64,{bad_png_hdr}",
        huge_junk,
        "data:image/png;base64,!!!invalid-b64!!!",
    ]:
        assert load_brand_logo_image(BrandingConfig(logo_data_url=bad_url)) is None

    # Corrupt file via logo_path & fake large header dimensions
    corrupt_png = tmp_path / "corrupt.png"
    corrupt_png.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x01\x00\x00\x00\x01\x00\x00\x08\x06\x00\x00\x00")
    assert load_brand_logo_image(BrandingConfig(logo_path=str(corrupt_png))) is None

    # Watermark & End Card survive NaN opacity & huge/zero target_size gracefully
    cfg = BrandingConfig(enabled=True, brand_text="ChaosBrand", logo_data_url=f"data:image/png;base64,{bad_png_hdr}")
    wm_path, w, h = create_watermark_png("ChaosBrand", tmp_path / "wm.png", opacity=float("nan"), branding_cfg=cfg)
    assert wm_path.is_file() and w > 0 and h > 0
    assert resolve_watermark_xy(1080, 1920, w, h, "custom", x_percent=float("nan"), y_percent=float("inf")) == (
        max(0, min(1080 - w, int(round((14.0 / 100.0) * 1080 - w / 2.0)))),
        max(0, min(1920 - h, int(round((8.0 / 100.0) * 1920 - h / 2.0)))),
    )
    ec_path = create_end_card_png(cfg, tmp_path / "ec.png", width=540, height=960)
    assert ec_path.is_file()


def test_corrupt_truncated_and_null_json_resilience(tmp_path: Path) -> None:
    # 1. config.json with null sections, NaN/bad strings, non-dict lists
    bad_cfg_path = tmp_path / "null_config.json"
    bad_cfg_path.write_text(
        json.dumps(
            {
                "brand_name": None,
                "channels": [None, {"name": "C1", "platform": None}],
                "scanner": None,
                "download": {"disk_safety_ratio": "nan"},
                "moments": {"min_clip_seconds": -5, "max_clip_seconds": -1, "min_gap_seconds": "bad"},
                "editor": {"facecam": None, "subtitles": {"custom_blocked_words": "badstr", "size": "bad"}, "branding": {"logo_size": None}, "music": None},
                "schedule": None,
                "uploader": None,
                "campaigns": None,
                "healer": None,
                "direct_upload": None,
            }
        ),
        encoding="utf-8",
    )
    loaded_cfg = load_config(bad_cfg_path)
    assert loaded_cfg.moments is not None
    assert loaded_cfg.moments.min_clip_seconds >= 1.0
    assert loaded_cfg.moments.max_clip_seconds >= loaded_cfg.moments.min_clip_seconds
    assert loaded_cfg.editor is not None
    assert loaded_cfg.editor.subtitles.custom_blocked_words == ("badstr",)

    # 2. Non-object config JSON raises clean ValueError
    list_cfg = tmp_path / "list_config.json"
    list_cfg.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(list_cfg)

    # 3. Corrupt direct_upload_history.json, clip_history.json, scheduler_state.json, ingestion_state.json, campaign_submissions.json
    assert _normalize_history_doc(None)["records"] == []
    assert _normalize_history_doc(["bad"])["records"] == []
    assert _normalize_history_doc({"schema_version": "nan", "records": ["not_dict", {"drive_file_id": "1"}]})["records"] == [{"drive_file_id": "1"}]

    bad_hist = tmp_path / "clip_history.json"
    bad_hist.write_text("{truncated json", encoding="utf-8")
    assert load_clip_history_file(bad_hist) == []

    bad_sched = tmp_path / "scheduler_state.json"
    bad_sched.write_text("", encoding="utf-8")
    sched_state = SchedulerState(bad_sched)
    assert sched_state.data["uploads_by_date"] == {}

    bad_ingest = tmp_path / "ingestion_state.json"
    bad_ingest.write_text("{\"videos\": [1,2]", encoding="utf-8")
    ingest = IngestionStateStore(bad_ingest)
    assert ingest.videos == {}

    bad_subs = tmp_path / "campaign_submissions.json"
    bad_subs.write_text("{corrupt", encoding="utf-8")
    assert load_campaign_submissions(bad_subs) == []

    # 4. Corrupt activity_log.jsonl & playbooks/<sig>.json
    store = HealerMemoryStore(local_root=tmp_path / "healer_mem")
    act_file = store.local_root / "activity_log.jsonl"
    act_file.parent.mkdir(parents=True, exist_ok=True)
    act_file.write_text("{corrupt line\n\"just a string\"\n" + json.dumps({"summary": "ok"}) + "\n", encoding="utf-8")
    assert len(store.load_activity_log()) == 1

    pb_file = store.local_root / "playbooks" / "sig_1.json"
    pb_file.parent.mkdir(parents=True, exist_ok=True)
    pb_file.write_text(json.dumps({"success_count": "NaN", "created_at": 12345}), encoding="utf-8")
    reused = store.record_playbook_reuse("sig_1", verified_commit_sha="abc123")
    assert reused is not None and reused["success_count"] == 1


# ---------------------------------------------------------------------------
# 3. Concurrency, Double-Run Race Conditions & Partial API Survival
# ---------------------------------------------------------------------------


def test_concurrent_direct_upload_dedup_and_partial_failure_survival(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = load_config(Path("config.json"))
    cfg = replace(
        cfg,
        direct_upload=replace(cfg.direct_upload, enabled=True, drive_folder="CVideo", max_uploads_per_run=5),
    )

    svc = _DirectUploadFakeDriveService()
    client = GoogleDriveClient(svc, cfg.drive)
    state_store = DriveStateStore(client, state_folder_name="_clipforge_state")
    folder_id = client.ensure_folder("CVideo")
    _seed_drive_video(svc, client, folder_id, "race_video.mp4", b"video-payload-1234")

    # Seed corrupted remote history first to confirm graceful recovery
    state_folder = state_store.ensure_state_folder()
    svc.files().create(
        body={"name": "direct_upload_history.json", "mimeType": "application/json", "parents": [state_folder]},
        media_body=SimpleNamespace(_fd=io.BytesIO(b"{truncated-history")),
    ).execute()

    monkeypatch.setattr("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader)

    yt_calls = 0
    ig_calls = 0
    call_lock = threading.Lock()
    allow_ig_succeed = False

    def _mock_upload_to_platforms(**kwargs: Any) -> list[PlatformUploadResult]:
        nonlocal yt_calls, ig_calls
        plat = kwargs["platforms"][0]
        clip_id = getattr(kwargs["metadata"], "clip_id", "race_clip")
        time.sleep(0.02)
        with call_lock:
            if plat == "youtube":
                yt_calls += 1
                return [
                    PlatformUploadResult(
                        platform="youtube",
                        clip_id=clip_id,
                        success=True,
                        dry_run=False,
                        status="uploaded",
                        remote_id=f"yt_{yt_calls}",
                    )
                ]
            if plat == "instagram":
                ig_calls += 1
                if not allow_ig_succeed:
                    return [
                        PlatformUploadResult(
                            platform="instagram",
                            clip_id=clip_id,
                            success=False,
                            dry_run=False,
                            status="failed",
                            error="IG 503",
                        )
                    ]
                return [
                    PlatformUploadResult(
                        platform="instagram",
                        clip_id=clip_id,
                        success=True,
                        dry_run=False,
                        status="uploaded",
                        remote_id=f"ig_{ig_calls}",
                    )
                ]
            return [PlatformUploadResult(platform=plat, clip_id=clip_id, success=False, dry_run=False, status="disabled")]

    monkeypatch.setattr("clipforge.uploader.direct_upload.upload_to_platforms", _mock_upload_to_platforms)

    # Launch 6 concurrent threads hitting the SAME CVideo folder simultaneously
    with ThreadPoolExecutor(max_workers=6) as pool:
        reports = list(
            pool.map(
                lambda _: run_direct_upload(
                    cfg,
                    drive_client=client,
                    platforms_override=["youtube", "instagram"],
                ),
                range(6),
            )
        )

    assert len(reports) == 6
    # Because per-folder locking serializes and persists after YouTube succeeds:
    # YouTube MUST upload ONCE total across all 6 threads!
    assert yt_calls == 1
    assert ig_calls == 6  # IG kept retrying because IG kept returning failure
    pulled = state_store.pull_json("direct_upload_history.json")
    assert isinstance(pulled, dict) and len(pulled["records"]) == 1
    assert pulled["records"][0]["status"] == "partial"
    assert pulled["records"][0]["uploaded_platforms"] == ["youtube"]

    # Now IG recovers -> next run uploads IG only (still YT=1 total) and completes
    allow_ig_succeed = True
    r_finish = run_direct_upload(cfg, drive_client=client, platforms_override=["youtube", "instagram"])
    assert r_finish.uploaded_count == 1
    assert yt_calls == 1
    assert ig_calls == 7


def test_concurrent_healer_memory_cap_redaction_and_atomic_files(tmp_path: Path) -> None:
    secret_ghp = "ghp_" + "chaosSuperSecretToken9876543210"
    secret_sk = "sk-" + "ant-api03-ChaosSecret9876543210"
    store = HealerMemoryStore(
        local_root=tmp_path / "healer_mem",
        extra_secrets=[secret_ghp, secret_sk],
    )

    def _worker(i: int) -> None:
        store.append_activity(
            event_type="stress",
            workflow="Chaos Stress",
            status="ok",
            summary=f"run #{i} leaked token={secret_ghp} auth=Bearer {secret_sk}",
            details={"access_token": secret_ghp},
        )
        if i % 10 == 0:
            store.save_verified_playbook(
                error_signature="stress_sig",
                category="concurrency",
                title="Lock test",
                root_cause="race",
                solution_type="code_patch",
                target_files=["clipforge/healer/memory.py"],
                patch_diff="",
                fix_instructions=f"never store {secret_sk}",
                verified_commit_sha="deadbeef",
            )

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(_worker, range(200)))

    entries = store.load_activity_log()
    assert len(entries) == MAX_ACTIVITY_LOG_ENTRIES
    raw_log = (store.local_root / "activity_log.jsonl").read_text(encoding="utf-8")
    assert secret_ghp not in raw_log
    assert secret_sk not in raw_log
    pb = store.load_playbook("stress_sig")
    assert pb is not None and pb["success_count"] >= 1
    assert secret_sk not in json.dumps(pb)

    # Also stress atomic JSON stores concurrently
    hist_path = tmp_path / "concurrent_hist.json"
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(
            pool.map(
                lambda k: record_clips_in_history(
                    hist_path,
                    [ClipHistoryEntry(video_id="v1", start_sec=float(k * 40), end_sec=float(k * 40 + 25))],
                ),
                range(25),
            )
        )
    assert len(load_clip_history_file(hist_path)) == 25

    sub_path = tmp_path / "concurrent_subs.json"
    subs_camp = replace(load_config(Path("config.json")).campaigns.active_campaigns[0]) if load_config(Path("config.json")).campaigns.active_campaigns else None
    if subs_camp is not None:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(
                pool.map(
                    lambda k: append_campaign_submission(
                        sub_path,
                        clip_id=f"c_{k}",
                        campaign=subs_camp,
                        platform="youtube",
                        published_url=f"https://youtube.com/shorts/{k}",
                    ),
                    range(15),
                )
            )
        assert len(load_campaign_submissions(sub_path)) == 15


def test_partial_platform_api_failures_analytics_sync(tmp_path: Path) -> None:
    cfg = load_config(Path("config.json"))
    cfg = replace(
        cfg,
        uploader=UploaderConfig(
            youtube_client_secrets_file=tmp_path / "missing_secret.json",
            youtube_token_file=tmp_path / "missing_token.json",
            instagram_access_token="ig-tok-1234",
            instagram_ig_user_id="ig_123",
            facebook_access_token="fb-tok-1234",
            facebook_page_id="fb_123",
        ),
        custom_platforms=[
            CustomPlatformConfig(
                id="kick_custom",
                name="KickStats",
                enabled=True,
                analytics=CustomPlatformAnalyticsConfig(
                    enabled=True,
                    endpoint_url="https://api.example.com/stats",
                    method="GET",
                    auth_type="none",
                ),
            )
        ],
    )

    yt_500 = MagicMock()
    yt_500.channels.return_value.list.return_value.execute.side_effect = RuntimeError("HttpError 500 Backend Error")

    class _PartialFailingSession:
        def get(self, url: str, **kwargs: Any) -> Any:
            if "ig_123" in url:
                raise requests.Timeout("Instagram Graph API timed out")
            if "fb_123" in url:
                resp = MagicMock()
                resp.raise_for_status.side_effect = requests.HTTPError("403 Forbidden")
                return resp
            if "api.example.com" in url:
                resp = MagicMock()
                resp.status_code = 200
                resp.raise_for_status.return_value = None
                resp.json.return_value = {
                    "views": 12345,
                    "likes": 600,
                    "comments": 45,
                    "shares": 30,
                    "followers": 999,
                }
                return resp
            raise RuntimeError("Unexpected URL")

    snap = collect_analytics_snapshot(
        cfg=cfg,
        date_range="28d",
        youtube_service=yt_500,
        http_session=_PartialFailingSession(),
    )
    assert snap["data_mode"] == "partial"
    assert snap["connected_sources"]["youtube"]["status"] == "sync_error"
    assert snap["connected_sources"]["instagram"]["status"] == "sync_error"
    assert snap["connected_sources"]["facebook"]["status"] == "sync_error"
    assert snap["connected_sources"]["kick_custom"]["connected"] is True
    assert snap["total"]["kpis"]["views"]["value"] == 12345


def test_cli_schedule_and_stage1_post_run_activity_logging_no_attribute_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(Path("config.json").read_text(encoding="utf-8"), encoding="utf-8")

    slot_report = SlotExecutionReport(executed=False, reason="no_clips", plan_date="2026-12-28")
    day_report = DailyRunReport(
        plan=DailyUploadPlan(
            plan_date="2026-12-28",
            daily_cap=6,
            already_uploaded_today=0,
            remaining_cap=6,
            scheduled=[],
            overflow_to_pclips=[],
            aged_backlog=[],
        ),
        slot_reports=[],
        overflow_moved_count=0,
        alert_result=None,
    )

    monkeypatch.setattr("clipforge.cli.run_next_upload_slot", lambda **kw: slot_report)
    monkeypatch.setattr("clipforge.cli.run_daily_upload_batch", lambda **kw: day_report)
    monkeypatch.setattr(
        "clipforge.cli.run_stage1_ingest",
        lambda **kw: {"status": "completed", "raw_clips_extracted": 3, "uploaded_to_aclips": 2},
    )

    assert cli_main(["--config", str(cfg_path), "schedule-slot", "--source", "local"]) == 0
    assert cli_main(["--config", str(cfg_path), "schedule-day", "--source", "local"]) == 0
    assert cli_main(["--config", str(cfg_path), "stage1-ingest", "--local-only"]) == 0

    mem = HealerMemoryStore(local_root=tmp_path / "temp" / "healer_memory")
    events = mem.load_activity_log()
    assert len(events) == 3
    assert {e["event_type"] for e in events} == {"upload-scheduler", "stage1-ingest"}


def test_manual_url_validator_rejects_playlists_and_allows_shorts() -> None:
    with pytest.raises(ValueError):
        validate_manual_video_url("https://www.youtube.com/playlist?list=PL1234567890")
    valid_short = validate_manual_video_url("https://youtu.be/dQw4w9WgXcQ?t=10")
    assert extract_video_id_from_url(valid_short) == "dQw4w9WgXcQ"


def test_upload_scheduler_partial_platform_api_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cclips = tmp_path / "cclips"
    pclips = tmp_path / "pclips"
    cclips.mkdir()
    pclips.mkdir()
    clip_mp4 = cclips / "clip_partial.mp4"
    clip_json = cclips / "clip_partial.json"
    clip_mp4.write_bytes(b"ftypmp42")
    clip_json.write_text(
        json.dumps(
            {
                "clip_id": "clip_partial",
                "channel_name": "Tester",
                "channel_id": "ch_1",
                "video_id": "v_1",
                "duration_seconds": 30.0,
                "hook_title": "Highlight Moment",
            }
        ),
        encoding="utf-8",
    )

    cfg = load_config(Path("config.json"))
    cfg = replace(
        cfg,
        schedule=replace(
            cfg.schedule,
            state_file=tmp_path / "scheduler_state.json",
            platforms=("youtube", "instagram", "facebook"),
        ),
        campaigns=replace(cfg.campaigns, enabled=False),
    )

    def _mock_upload_to_platforms(**kwargs: Any) -> list[PlatformUploadResult]:
        clip_id = getattr(kwargs["metadata"], "clip_id", "clip_partial")
        return [
            PlatformUploadResult(
                platform="youtube",
                clip_id=clip_id,
                success=True,
                dry_run=False,
                status="uploaded",
                remote_id="yt_ok",
            ),
            PlatformUploadResult(
                platform="instagram",
                clip_id=clip_id,
                success=False,
                dry_run=False,
                status="api_error",
                error="Instagram Graph API timed out",
            ),
            PlatformUploadResult(
                platform="facebook",
                clip_id=clip_id,
                success=False,
                dry_run=False,
                status="api_error",
                error="403 Forbidden",
            ),
        ]

    monkeypatch.setattr("clipforge.scheduler.manager.upload_to_platforms", _mock_upload_to_platforms)
    report = run_next_upload_slot(
        cfg=cfg,
        source="local",
        local_cclips_dir=cclips,
        local_pclips_dir=pclips,
        platforms=["youtube", "instagram", "facebook"],
        force_window=True,
        dry_run=False,
    )
    assert report.executed is True
    assert report.reason == "partial_platform_failure"
    assert clip_mp4.is_file()  # NOT deleted because IG/FB still need retry
    updated_sidecar = json.loads(clip_json.read_text(encoding="utf-8"))
    assert updated_sidecar["uploaded_platforms"] == ["youtube"]

