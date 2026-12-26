"""Tests for ClipForge Phase 2: best-moment extractor, Google Drive storage, and Top-6 selector."""

from __future__ import annotations

import io
import json
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from clipforge.config import DriveConfig, FreeLLMConfig, MomentsConfig, load_config
from clipforge.scanner.chunker import get_video_duration
from clipforge.scanner.dedup import (
    ClipHistoryEntry,
    is_duplicate_clip,
    load_clip_history_file,
)
from clipforge.scanner.moment_extractor import (
    ExtractedClip,
    MomentCandidate,
    detect_audio_energy_peaks,
    extract_audio_wav,
    extract_best_moments,
    score_candidates_with_freellm,
)
from clipforge.scanner.selector import (
    ClipCandidateRecord,
    rank_clips,
    select_top_clips_from_drive,
    select_top_clips_from_local,
)
from clipforge.storage.gdrive import GoogleDriveClient, clip_to_app_properties


def _make_dynamic_test_mp4(out_path: Path, duration_s: int = 24) -> Path:
    """Create a synthetic MP4 with quiet baseline and two loud audio bursts at 4-7s and 16-19s."""
    filter_complex = (
        f"sine=frequency=220:duration={duration_s},volume=0.04[base];"
        "sine=frequency=880:duration=3,adelay=4000|4000,volume=0.9[b1];"
        "sine=frequency=660:duration=3,adelay=16000|16000,volume=0.9[b2];"
        "[base][b1][b2]amix=inputs=3:duration=first:normalize=0[aout]"
    )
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
            "-filter_complex",
            filter_complex,
            "-map",
            "0:v:0",
            "-map",
            "[aout]",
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


@dataclass
class _FakeWord:
    word: str
    start: float
    end: float
    probability: float = 0.95


@dataclass
class _FakeSegment:
    start: float
    end: float
    text: str
    words: list[_FakeWord]


class _FakeWhisperModel:
    def transcribe(self, audio_path: str, **kwargs: object) -> tuple[list[_FakeSegment], SimpleNamespace]:
        assert kwargs.get("word_timestamps") is True
        segs = [
            _FakeSegment(
                start=3.0,
                end=9.0,
                text="Wait what just happened?! No way!",
                words=[
                    _FakeWord("Wait", 3.1, 3.5),
                    _FakeWord("what", 3.6, 4.0),
                    _FakeWord("just", 4.1, 4.5),
                    _FakeWord("happened?!", 4.6, 5.4),
                    _FakeWord("No", 6.0, 6.4),
                    _FakeWord("way!", 6.5, 7.2),
                ],
            ),
            _FakeSegment(
                start=15.0,
                end=21.0,
                text="Oh my god, that clutch was insane!",
                words=[
                    _FakeWord("Oh", 15.2, 15.5),
                    _FakeWord("my", 15.6, 15.9),
                    _FakeWord("god,", 16.0, 16.5),
                    _FakeWord("that", 16.6, 17.0),
                    _FakeWord("clutch", 17.1, 17.8),
                    _FakeWord("was", 17.9, 18.3),
                    _FakeWord("insane!", 18.4, 19.4),
                ],
            ),
        ]
        return segs, SimpleNamespace(language="en", language_probability=0.99)


def test_load_config_phase2_sections_and_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "scanner": {},
                "download": {},
                "moments": {
                    "clips_dir": "temp/aclips",
                    "min_clip_seconds": 15,
                    "max_clip_seconds": 60,
                    "whisper_model": "small",
                },
                "drive": {
                    "aclips_folder_name": "Aclips",
                    "cclips_folder_name": "Cclips",
                    "pclips_folder_name": "Pclips",
                    "top_k": 6,
                },
            }
        ),
        encoding="utf-8",
    )
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "FREELLM_API_KEY=test-key-123",
                "FREELLM_BASE_URL=https://api.example.com/v1",
                "FREELLM_MODEL=llama-3.3-70b",
                "DRIVE_ACLIPS_FOLDER_ID=folder_a",
                "DRIVE_CCLIPS_FOLDER_ID=folder_c",
                "DRIVE_PCLIPS_FOLDER_ID=folder_p",
            ]
        ),
        encoding="utf-8",
    )
    for var in (
        "FREELLM_API_KEY",
        "FREELLM_BASE_URL",
        "FREELLM_MODEL",
        "DRIVE_ACLIPS_FOLDER_ID",
        "DRIVE_CCLIPS_FOLDER_ID",
        "DRIVE_PCLIPS_FOLDER_ID",
    ):
        monkeypatch.delenv(var, raising=False)

    cfg = load_config(config_path=cfg_file, env_path=env_file)
    assert cfg.moments is not None
    assert cfg.moments.whisper_model == "small"
    assert cfg.moments.clips_dir == (tmp_path / "temp/aclips").resolve()
    assert cfg.freellm is not None
    assert cfg.freellm.is_configured is True
    assert cfg.freellm.model == "llama-3.3-70b"
    assert cfg.drive is not None
    assert cfg.drive.aclips_folder_id == "folder_a"
    assert cfg.drive.cclips_folder_id == "folder_c"
    assert cfg.drive.pclips_folder_id == "folder_p"
    assert cfg.drive.top_k == 6


def test_audio_energy_peaks_and_hybrid_extraction_real_ffmpeg(tmp_path: Path) -> None:
    chunk_mp4 = _make_dynamic_test_mp4(tmp_path / "chunk_000.mp4", duration_s=24)
    wav_path = tmp_path / "chunk_000.wav"
    assert extract_audio_wav(chunk_mp4, wav_path) is True

    moments_cfg = MomentsConfig(
        clips_dir=tmp_path / "aclips",
        min_clip_seconds=5.0,
        max_clip_seconds=10.0,
        target_clip_seconds=7.0,
        min_gap_seconds=3.0,
        energy_threshold_z=0.9,
        min_score_threshold=0.55,
        reencode_clips=True,
    )

    peaks, _, _ = detect_audio_energy_peaks(wav_path, chunk_duration=24.0, moments_cfg=moments_cfg)
    assert len(peaks) >= 2
    assert any(2.0 <= p.peak_time <= 8.5 for p in peaks)
    assert any(14.0 <= p.peak_time <= 20.5 for p in peaks)

    freellm_cfg = FreeLLMConfig(
        api_key="dummy-key",
        base_url="https://api.example.com/v1",
        model="gpt-4o-mini",
    )

    def fake_post(url: str, **kwargs: object) -> MagicMock:
        payload = json.loads(kwargs["json"]["messages"][1]["content"])  # type: ignore[index]
        cands = payload["candidates"]
        scores = []
        for idx, c in enumerate(cands):
            scores.append(
                {
                    "candidate_id": c["candidate_id"],
                    # First candidate passes, others are scored dynamically
                    "score": 0.92 if idx == 0 else 0.20,
                    "hook_title": f"Clip Hook {idx + 1}",
                    "reason": "Strong reaction" if idx == 0 else "Low retention",
                    "tags": ["hype", "gaming"],
                }
            )
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {
            "choices": [{"message": {"content": json.dumps({"scores": scores})}}]
        }
        return resp

    with patch("clipforge.scanner.moment_extractor.requests.post", side_effect=fake_post):
        extracted = extract_best_moments(
            chunk_path=chunk_mp4,
            moments_cfg=moments_cfg,
            freellm_cfg=freellm_cfg,
            channel_name="IShowSpeed",
            channel_id="UCWsDFcIhY2DBi3GB5uykGXA",
            video_id="vid_test_1",
            video_title="Crazy Stream",
            whisper_model=_FakeWhisperModel(),
        )

    assert len(extracted) == 1
    clip = extracted[0]
    assert clip.clip_path.is_file()
    assert clip.metadata_path.is_file()
    assert clip.scoring_mode == "hybrid_llm"
    assert clip.llm_score == pytest.approx(0.92, abs=1e-3)
    assert 4.5 <= get_video_duration(clip.clip_path) <= 10.5
    meta = json.loads(clip.metadata_path.read_text(encoding="utf-8"))
    assert len(meta["words"]) >= 1
    assert meta["words"][0]["start"] >= 0.0


def test_freellm_heuristic_fallback_when_unconfigured() -> None:
    cands = [
        MomentCandidate(
            candidate_id="cand_001",
            start_seconds=0.0,
            end_seconds=30.0,
            duration_seconds=30.0,
            audio_score=0.85,
            speech_score=0.75,
            transcript="What just happened?!",
            peak_time=10.0,
        )
    ]
    scored = score_candidates_with_freellm(cands, freellm_cfg=None)
    assert len(scored) == 1
    assert scored[0].scoring_mode == "heuristic_fallback"
    assert scored[0].llm_score is None
    assert scored[0].composite_score == pytest.approx(0.55 * 0.85 + 0.45 * 0.75, abs=1e-4)


class _FakeDriveService:
    """In-memory mock of Google Drive API v3 files() resource."""

    def __init__(self) -> None:
        self.items: dict[str, dict] = {}
        self.contents: dict[str, bytes] = {}
        self._seq = 0

    def _next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}_{self._seq}"

    def files(self) -> _FakeDriveService:
        return self

    def list(self, **kwargs: object) -> _FakeDriveService._Req:
        q = str(kwargs.get("q") or "")
        page_token = kwargs.get("pageToken")
        page_size = int(kwargs.get("pageSize") or 100)

        matched = []
        for item in self.items.values():
            if item.get("trashed"):
                continue
            if "mimeType = 'application/vnd.google-apps.folder'" in q:
                if item.get("mimeType") != "application/vnd.google-apps.folder":
                    continue
                if f"name = '{item['name']}'" not in q:
                    continue
            elif "in parents" in q:
                parent_match = False
                for p in item.get("parents") or []:
                    if f"'{p}' in parents" in q:
                        parent_match = True
                if not parent_match:
                    continue
                if "name = '" in q and f"name = '{item['name']}'" not in q:
                    continue
            matched.append(item)

        offset = int(page_token) if page_token else 0
        chunk = matched[offset : offset + page_size]
        next_tok = str(offset + page_size) if offset + page_size < len(matched) else None
        payload: dict = {"files": chunk}
        if next_tok:
            payload["nextPageToken"] = next_tok
        return _FakeDriveService._Req(payload)

    def create(self, **kwargs: object) -> _FakeDriveService._Req:
        body = dict(kwargs.get("body") or {})  # type: ignore[arg-type]
        media_body = kwargs.get("media_body")
        fid = self._next_id("file")
        data_bytes = b""
        if media_body is not None:
            fd = getattr(media_body, "_fd", None)
            if fd is not None:
                fd.seek(0)
                data_bytes = fd.read()
        item = {
            "id": fid,
            "name": body.get("name", fid),
            "mimeType": body.get("mimeType", "application/octet-stream"),
            "parents": list(body.get("parents") or []),
            "appProperties": dict(body.get("appProperties") or {}),
            "description": body.get("description"),
            "size": str(len(data_bytes)),
            "createdTime": "2026-12-05T18:00:00Z",
        }
        self.items[fid] = item
        self.contents[fid] = data_bytes
        return _FakeDriveService._Req(item)

    def update(self, **kwargs: object) -> _FakeDriveService._Req:
        fid = str(kwargs["fileId"])
        item = self.items[fid]
        body = dict(kwargs.get("body") or {})  # type: ignore[arg-type]
        if "appProperties" in body:
            merged = dict(item.get("appProperties") or {})
            merged.update(body["appProperties"])
            item["appProperties"] = merged
        if "description" in body:
            item["description"] = body["description"]
        if kwargs.get("addParents"):
            add_p = str(kwargs["addParents"]).split(",")
            rem_p = set(str(kwargs.get("removeParents") or "").split(","))
            parents = [p for p in item.get("parents", []) if p not in rem_p]
            for p in add_p:
                if p and p not in parents:
                    parents.append(p)
            item["parents"] = parents
        media_body = kwargs.get("media_body")
        if media_body is not None:
            fd = getattr(media_body, "_fd", None)
            if fd is not None:
                fd.seek(0)
                self.contents[fid] = fd.read()
                item["size"] = str(len(self.contents[fid]))
        return _FakeDriveService._Req(item)

    def get(self, **kwargs: object) -> _FakeDriveService._Req:
        return _FakeDriveService._Req(self.items[str(kwargs["fileId"])])

    def get_media(self, **kwargs: object) -> _FakeDriveService._MediaReq:
        fid = str(kwargs["fileId"])
        return _FakeDriveService._MediaReq(self.contents[fid])

    def delete(self, **kwargs: object) -> _FakeDriveService._Req:
        fid = str(kwargs["fileId"])
        self.items.pop(fid, None)
        self.contents.pop(fid, None)
        return _FakeDriveService._Req({})

    class _Req:
        def __init__(self, payload: dict) -> None:
            self._payload = payload

        def execute(self) -> dict:
            return self._payload

    class _MediaReq:
        def __init__(self, data: bytes) -> None:
            self._data = data
            self.headers: dict = {}

        def execute(self) -> bytes:
            return self._data


class _FakeMediaDownloader:
    def __init__(self, fh: io.IOBase, request: _FakeDriveService._MediaReq, chunksize: int = 1024) -> None:
        self._fh = fh
        self._data = request._data
        self._done = False

    def next_chunk(self) -> tuple[None, bool]:
        if not self._done:
            self._fh.write(self._data)
            self._done = True
        return None, True


def test_google_drive_client_and_top6_selector(tmp_path: Path) -> None:
    service = _FakeDriveService()
    drive_cfg = DriveConfig(
        credentials_file=tmp_path / "credentials.json",
        token_file=tmp_path / "token.json",
        top_k=6,
    )
    client = GoogleDriveClient(service=service, config=drive_cfg)
    folders = client.ensure_stage_folders()
    assert set(folders.keys()) == {"Aclips", "Cclips", "Pclips"}
    # Idempotent folder lookup
    assert client.ensure_stage_folders() == folders

    # Create 8 clips across 8 channels locally & upload to Aclips/
    channels = [
        ("IShowSpeed", "UC1", 0.96),
        ("MrBeast Gaming", "UC2", 0.91),
        ("Mikecrack", "UC3", 0.72),
        ("JuegaGerman", "UC4", 0.88),
        ("Jess No Limit", "UC5", 0.65),
        ("Fernanfloo", "UC6", 0.84),
        ("Skibidi Toilet", "UC7", 0.94),
        ("TheDonato", "UC8", 0.79),
    ]
    local_aclips = tmp_path / "aclips"
    local_aclips.mkdir(parents=True, exist_ok=True)

    for idx, (ch_name, ch_id, score) in enumerate(channels, start=1):
        clip_id = f"clip_{idx:02d}"
        mp4 = local_aclips / f"{clip_id}.mp4"
        meta = local_aclips / f"{clip_id}.json"
        mp4.write_bytes(f"mp4-data-{idx}".encode("utf-8"))
        payload = {
            "clip_id": clip_id,
            "clip_path": str(mp4),
            "metadata_path": str(meta),
            "channel_name": ch_name,
            "channel_id": ch_id,
            "video_id": f"vid_{idx}",
            "video_title": f"Title {idx}",
            "source_url": f"https://youtube.com/watch?v=vid_{idx}",
            "chunk_filename": "chunk_000.mp4",
            "start_seconds": 0.0,
            "end_seconds": 40.0,
            "duration_seconds": 40.0,
            "audio_score": score,
            "speech_score": 0.8,
            "llm_score": score,
            "composite_score": score,
            "scoring_mode": "hybrid_llm",
            "hook_title": f"Hook {idx}",
            "reason": "Strong moment",
            "tags": ["viral"],
            "language": "en",
            "transcript": "Wow!",
            "words": [],
            "created_at": "2026-12-05T18:00:00Z",
        }
        meta.write_text(json.dumps(payload), encoding="utf-8")

        extracted_obj = ExtractedClip(**{**payload, "clip_path": mp4, "metadata_path": meta})
        app_props = clip_to_app_properties(extracted_obj)
        assert all(len(k.encode()) + len(v.encode()) <= 124 for k, v in app_props.items())
        v_file, m_file = client.upload_clip_with_metadata(extracted_obj, folder="Aclips")
        assert v_file.name == f"{clip_id}.mp4"
        assert m_file.name == f"{clip_id}.json"

    # Local Top-6 selection
    local_sel = select_top_clips_from_local(
        local_aclips,
        top_k=6,
        manifest_output=local_aclips / "top_6_selection.json",
    )
    assert local_sel.total_candidates == 8
    assert [r.clip.channel_name for r in local_sel.selected] == [
        "IShowSpeed",
        "Skibidi Toilet",
        "MrBeast Gaming",
        "JuegaGerman",
        "Fernanfloo",
        "TheDonato",
    ]
    assert len(local_sel.remaining) == 2

    # Drive Top-6 selection + pagination + move + download
    with patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader):
        drive_sel = select_top_clips_from_drive(
            client,
            folder="Aclips",
            top_k=6,
            tag_selected_on_drive=True,
        )
        assert len(drive_sel.selected) == 6
        assert drive_sel.selected[0].clip.clip_id == "clip_01"
        top_drive_id = drive_sel.selected[0].clip.drive_file_id
        assert top_drive_id is not None
        assert service.items[top_drive_id]["appProperties"]["selection_status"] == "selected"
        assert service.items[top_drive_id]["appProperties"]["selection_rank"] == "1"

        # Download & move test (Aclips -> Cclips -> Pclips)
        dl_target = tmp_path / "downloaded.mp4"
        client.download_file(top_drive_id, dl_target)
        assert dl_target.read_bytes() == b"mp4-data-1"

        moved = client.move_file(top_drive_id, "Pclips", remove_from_folder="Aclips")
        assert folders["Pclips"] in moved.parents
        assert folders["Aclips"] not in moved.parents
        assert len(client.list_files("Pclips", page_size=1)) == 1


def test_rank_clips_tiebreaker_and_channel_cap() -> None:
    cands = [
        ClipCandidateRecord(
            clip_id="a1",
            filename="a1.mp4",
            channel_name="IShowSpeed",
            channel_id="UC1",
            video_id="v1",
            composite_score=0.90,
            duration_seconds=45.0,
        ),
        ClipCandidateRecord(
            clip_id="a2",
            filename="a2.mp4",
            channel_name="IShowSpeed",
            channel_id="UC1",
            video_id="v1",
            composite_score=0.89,
            duration_seconds=44.0,
        ),
        ClipCandidateRecord(
            clip_id="b1",
            filename="b1.mp4",
            channel_name="Mikecrack",
            channel_id="UC3",
            video_id="v2",
            composite_score=0.85,
            duration_seconds=45.0,
        ),
    ]
    capped = rank_clips(cands, top_k=2, max_per_channel=1)
    assert [r.clip.clip_id for r in capped.selected] == ["a1", "b1"]


def test_dedup_overlap_rules_and_config_defaults() -> None:
    cfg = load_config(Path("config.json"))
    assert cfg.moments is not None
    assert cfg.moments.deduplicate_clips is True
    assert cfg.moments.dedup_overlap_ratio == pytest.approx(0.5)
    assert cfg.moments.clip_history_file is not None
    assert cfg.moments.clip_history_file.name == "clip_history.json"

    history = [
        ClipHistoryEntry(
            video_id="vid_abc",
            start_sec=10.0,
            end_sec=50.0,
            clip_name="clip_1",
            created_at="2026-12-06T05:00:00Z",
        )
    ]

    # Exact match -> duplicate
    assert is_duplicate_clip("vid_abc", 10.0, 50.0, history, overlap_ratio=0.5) is True
    # >= 50% overlap (20s / 40s = 0.50) -> duplicate
    assert is_duplicate_clip("vid_abc", 30.0, 70.0, history, overlap_ratio=0.5) is True
    # < 50% overlap (15s / 40s = 0.375) -> allowed
    assert is_duplicate_clip("vid_abc", 35.0, 75.0, history, overlap_ratio=0.5) is False
    # Different non-overlapping timestamps on same video -> allowed
    assert is_duplicate_clip("vid_abc", 100.0, 140.0, history, overlap_ratio=0.5) is False
    # Different video_id with identical timestamps -> allowed
    assert is_duplicate_clip("vid_xyz", 10.0, 50.0, history, overlap_ratio=0.5) is False


def test_moment_extractor_deduplication_and_history_persistence(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    chunk_mp4 = _make_dynamic_test_mp4(tmp_path / "chunk_001.mp4", duration_s=24)
    history_file = tmp_path / "clip_history.json"
    moments_cfg = MomentsConfig(
        clips_dir=tmp_path / "aclips",
        min_clip_seconds=5.0,
        max_clip_seconds=10.0,
        target_clip_seconds=7.0,
        min_gap_seconds=3.0,
        energy_threshold_z=0.9,
        min_score_threshold=0.55,
        reencode_clips=True,
        deduplicate_clips=True,
        dedup_overlap_ratio=0.5,
        clip_history_file=history_file,
    )
    freellm_cfg = FreeLLMConfig(
        api_key="dummy-key",
        base_url="https://api.example.com/v1",
        model="gpt-4o-mini",
    )

    def _make_llm_post(first_score: float, second_score: float):
        def _fake_post(url: str, **kwargs: object) -> MagicMock:
            payload = json.loads(kwargs["json"]["messages"][1]["content"])  # type: ignore[index]
            cands = payload["candidates"]
            scores = []
            for idx, c in enumerate(cands):
                scores.append(
                    {
                        "candidate_id": c["candidate_id"],
                        "score": first_score if idx == 0 else second_score,
                        "hook_title": f"Hook {idx + 1}",
                        "reason": "Test",
                        "tags": ["gaming"],
                    }
                )
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            resp.json.return_value = {
                "choices": [{"message": {"content": json.dumps({"scores": scores})}}]
            }
            return resp

        return _fake_post

    # Pass 1: extract only the first moment for vid_same at chunk offset 3600s
    with patch(
        "clipforge.scanner.moment_extractor.requests.post",
        side_effect=_make_llm_post(0.95, 0.20),
    ):
        first_run = extract_best_moments(
            chunk_path=chunk_mp4,
            moments_cfg=moments_cfg,
            freellm_cfg=freellm_cfg,
            channel_name="IShowSpeed",
            channel_id="UC1",
            video_id="vid_same",
            video_title="Stream VOD",
            whisper_model=_FakeWhisperModel(),
            chunk_offset_seconds=3600.0,
        )

    assert len(first_run) == 1
    c1 = first_run[0]
    assert c1.start_sec is not None and c1.start_sec >= 3600.0
    assert c1.end_sec is not None and c1.end_sec > c1.start_sec
    sidecar1 = json.loads(c1.metadata_path.read_text(encoding="utf-8"))
    assert sidecar1["video_id"] == "vid_same"
    assert sidecar1["start_sec"] == pytest.approx(c1.start_sec)
    assert sidecar1["end_sec"] == pytest.approx(c1.end_sec)

    persisted_after_1 = load_clip_history_file(history_file)
    assert len(persisted_after_1) == 1
    assert persisted_after_1[0].video_id == "vid_same"

    # Pass 2: re-scan same video & chunk -> first moment skipped as duplicate, second moment picked!
    caplog.set_level(logging.INFO)
    with patch(
        "clipforge.scanner.moment_extractor.requests.post",
        side_effect=_make_llm_post(0.98, 0.88),
    ):
        second_run = extract_best_moments(
            chunk_path=chunk_mp4,
            moments_cfg=moments_cfg,
            freellm_cfg=freellm_cfg,
            channel_name="IShowSpeed",
            channel_id="UC1",
            video_id="vid_same",
            video_title="Stream VOD",
            whisper_model=_FakeWhisperModel(),
            chunk_offset_seconds=3600.0,
        )

    assert len(second_run) == 1
    c2 = second_run[0]
    assert c2.clip_id != c1.clip_id
    assert c2.start_sec is not None and c2.start_sec > (c1.end_sec or 0.0)
    assert "Skipping duplicate clip for video_id=vid_same" in caplog.text
    assert len(load_clip_history_file(history_file)) == 2

    # Pass 3: different video_id with same timestamps -> allowed!
    with patch(
        "clipforge.scanner.moment_extractor.requests.post",
        side_effect=_make_llm_post(0.95, 0.20),
    ):
        third_run = extract_best_moments(
            chunk_path=chunk_mp4,
            moments_cfg=moments_cfg,
            freellm_cfg=freellm_cfg,
            channel_name="IShowSpeed",
            channel_id="UC1",
            video_id="vid_different",
            video_title="Another VOD",
            whisper_model=_FakeWhisperModel(),
            chunk_offset_seconds=3600.0,
        )

    assert len(third_run) == 1
    assert third_run[0].video_id == "vid_different"
    assert len(load_clip_history_file(history_file)) == 3


def test_selector_skips_duplicates_across_history_and_stage_folders(tmp_path: Path) -> None:
    aclips = tmp_path / "aclips"
    cclips = tmp_path / "cclips"
    pclips = tmp_path / "pclips"
    uploaded = tmp_path / "uploaded"
    for d in (aclips, cclips, pclips, uploaded):
        d.mkdir(parents=True, exist_ok=True)

    history_file = tmp_path / "clip_history.json"
    history_file.write_text(
        json.dumps(
            {
                "clips": [
                    {
                        "video_id": "v_hist",
                        "start_sec": 10.0,
                        "end_sec": 50.0,
                        "clip_name": "old_hist_clip",
                        "created_at": "2026-12-05T05:00:00Z",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    def _seed_local_clip(
        folder: Path, clip_id: str, video_id: str, start_sec: float, end_sec: float, score: float, suffix: str = ""
    ) -> None:
        mp4 = folder / f"{clip_id}{suffix}.mp4"
        meta = folder / f"{clip_id}{suffix}.json"
        mp4.write_bytes(b"mp4-bytes")
        meta.write_text(
            json.dumps(
                {
                    "clip_id": clip_id,
                    "clip_path": str(mp4),
                    "channel_name": "IShowSpeed",
                    "channel_id": "UC1",
                    "video_id": video_id,
                    "start_sec": start_sec,
                    "end_sec": end_sec,
                    "duration_seconds": end_sec - start_sec,
                    "composite_score": score,
                }
            ),
            encoding="utf-8",
        )

    # Already-processed clips in Cclips/, Pclips/, Uploaded/
    _seed_local_clip(cclips, "done_c", "v_cclips", 10.0, 50.0, 0.90, suffix="_edited")
    _seed_local_clip(pclips, "done_p", "v_pclips", 10.0, 50.0, 0.90, suffix="_edited")
    _seed_local_clip(uploaded, "done_u", "v_uploaded", 10.0, 50.0, 0.90, suffix="_edited")

    # Candidates in Aclips/
    _seed_local_clip(aclips, "dup_hist", "v_hist", 20.0, 60.0, 0.99)  # >=50% overlap with 10..50
    _seed_local_clip(aclips, "dup_cclips", "v_cclips", 10.0, 50.0, 0.97)
    _seed_local_clip(aclips, "dup_pclips", "v_pclips", 15.0, 55.0, 0.95)
    _seed_local_clip(aclips, "dup_uploaded", "v_uploaded", 10.0, 50.0, 0.93)
    _seed_local_clip(aclips, "fresh_same_vid", "v_cclips", 120.0, 160.0, 0.85)  # Unused timestamp!
    _seed_local_clip(aclips, "fresh_other_vid", "v_new", 10.0, 50.0, 0.80)

    local_res = select_top_clips_from_local(
        clips_dir=aclips,
        top_k=6,
        clip_history_file=history_file,
    )
    assert [r.clip.clip_id for r in local_res.selected] == ["fresh_same_vid", "fresh_other_vid"]

    # Also verify Google Drive selector skips clips present in Drive Cclips/, Pclips/, Uploaded/
    service = _FakeDriveService()
    client = GoogleDriveClient(
        service=service,
        config=DriveConfig(credentials_file=tmp_path / "c.json", token_file=tmp_path / "t.json"),
    )
    client.ensure_stage_folders()
    client.ensure_folder("Uploaded")

    def _upload_drive_clip(folder: str, clip_id: str, video_id: str, start_sec: float, end_sec: float, score: float) -> None:
        mp4 = tmp_path / f"{folder}_{clip_id}.mp4"
        meta = tmp_path / f"{folder}_{clip_id}.json"
        mp4.write_bytes(b"drive-mp4")
        meta.write_text(
            json.dumps(
                {
                    "clip_id": clip_id,
                    "channel_name": "IShowSpeed",
                    "channel_id": "UC1",
                    "video_id": video_id,
                    "start_sec": start_sec,
                    "end_sec": end_sec,
                    "duration_seconds": end_sec - start_sec,
                    "composite_score": score,
                }
            ),
            encoding="utf-8",
        )
        client.upload_file(mp4, folder=folder, remote_name=f"{clip_id}.mp4", mimetype="video/mp4")
        client.upload_file(meta, folder=folder, remote_name=f"{clip_id}.json", mimetype="application/json")

    _upload_drive_clip("Cclips", "c_done", "dv_1", 10.0, 50.0, 0.90)
    _upload_drive_clip("Pclips", "p_done", "dv_2", 10.0, 50.0, 0.90)
    _upload_drive_clip("Uploaded", "u_done", "dv_3", 10.0, 50.0, 0.90)

    _upload_drive_clip("Aclips", "d_dup_c", "dv_1", 10.0, 50.0, 0.99)
    _upload_drive_clip("Aclips", "d_dup_p", "dv_2", 15.0, 55.0, 0.97)
    _upload_drive_clip("Aclips", "d_dup_u", "dv_3", 10.0, 50.0, 0.95)
    _upload_drive_clip("Aclips", "d_fresh", "dv_3", 150.0, 190.0, 0.86)

    with patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader):
        drive_res = select_top_clips_from_drive(
            drive_client=client,
            folder="Aclips",
            top_k=6,
            clip_history_file=tmp_path / "drive_history.json",
        )
    assert [r.clip.clip_id for r in drive_res.selected] == ["d_fresh"]


def test_extract_best_moments_short_circuits_covered_chunk_before_audio_work(tmp_path: Path) -> None:
    """BUG-14 regression: already-covered duplicate chunks return [] before WAV extraction / Whisper."""
    chunk_mp4 = tmp_path / "covered_chunk.mp4"
    chunk_mp4.write_bytes(b"fake-video")
    history_file = tmp_path / "clip_history.json"
    history_file.write_text(
        json.dumps(
            {
                "clips": [
                    {
                        "video_id": "vid_dup_fast",
                        "start_sec": 0.0,
                        "end_sec": 40.0,
                        "clip_name": "dup_1",
                        "created_at": "2026-03-28T00:00:00+00:00",
                    },
                    {
                        "video_id": "vid_dup_fast",
                        "start_sec": 45.0,
                        "end_sec": 88.0,
                        "clip_name": "dup_2",
                        "created_at": "2026-03-28T00:00:00+00:00",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    moments_cfg = MomentsConfig(
        clips_dir=tmp_path / "aclips",
        min_clip_seconds=20.0,
        max_clip_seconds=60.0,
        deduplicate_clips=True,
        dedup_overlap_ratio=0.5,
        clip_history_file=history_file,
    )

    with (
        patch("clipforge.scanner.moment_extractor.get_video_duration", return_value=90.0),
        patch("clipforge.scanner.moment_extractor.extract_audio_wav") as mock_wav,
        patch("clipforge.scanner.moment_extractor.transcribe_audio_with_words") as mock_transcribe,
    ):
        clips = extract_best_moments(
            chunk_path=chunk_mp4,
            moments_cfg=moments_cfg,
            video_id="vid_dup_fast",
            chunk_offset_seconds=0.0,
        )

    assert clips == []
    mock_wav.assert_not_called()
    mock_transcribe.assert_not_called()
