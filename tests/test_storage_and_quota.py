"""Tests for StorageQuotaGuard, DriveStateStore, permanent delete + 403 fallback, and config defaults."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from clipforge.config import DriveConfig, StorageConfig, load_config
from clipforge.scanner.dedup import ClipHistoryEntry, load_clip_history_file
from clipforge.storage import (
    DriveQuotaInfo,
    DriveStateStore,
    GoogleDriveClient,
    StorageQuotaGuard,
)
from tests.test_phase2 import _FakeDriveService, _FakeMediaDownloader

GIB = 1024 ** 3


class _QuotaAndErrorDriveService(_FakeDriveService):
    """Extends _FakeDriveService with about().get() quota and configurable delete errors."""

    def __init__(self, quota_payload: dict | None = None, delete_error: Exception | None = None) -> None:
        super().__init__()
        self._quota_payload = quota_payload or {
            "storageQuota": {
                "limit": str(15 * GIB),
                "usage": str(4 * GIB),
                "usageInDrive": str(2 * GIB),
                "usageInDriveTrash": "0",
            },
            "user": {"emailAddress": "creator@example.com"},
        }
        self._delete_error = delete_error

    def about(self) -> _QuotaAndErrorDriveService:
        return self

    def get(self, **kwargs: object) -> _FakeDriveService._Req:
        if "fields" in kwargs and "storageQuota" in str(kwargs["fields"]):
            return _FakeDriveService._Req(self._quota_payload)
        return super().get(**kwargs)

    def update(self, **kwargs: object) -> _FakeDriveService._Req:
        fid = str(kwargs["fileId"])
        body = dict(kwargs.get("body") or {})  # type: ignore[arg-type]
        if "trashed" in body:
            self.items[fid]["trashed"] = bool(body["trashed"])
        return super().update(**kwargs)

    def delete(self, **kwargs: object) -> _FakeDriveService._Req:
        if self._delete_error is not None:
            raise self._delete_error
        return super().delete(**kwargs)


def test_config_loads_storage_and_new_pipeline_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DRIVE_STATE_FOLDER_ID", "state_folder_xyz")
    cfg = load_config(Path("config.json"))
    assert cfg.storage.mode == "auto"
    assert cfg.storage.safety_buffer_gb == pytest.approx(2.0)
    assert cfg.storage.lite_threshold_gb == pytest.approx(30.0)
    assert cfg.storage.lite_aclips_cap == 12
    assert cfg.storage.lite_matrix_workers == 3
    assert cfg.storage.high_matrix_workers == 6
    assert cfg.storage.delete_after_upload is True
    assert cfg.storage.soft_timeout_minutes == 270
    assert cfg.drive is not None
    assert cfg.drive.state_folder_id == "state_folder_xyz"
    assert cfg.drive.state_folder_name == "_clipforge_state"
    assert cfg.download.section_duration_seconds == 5400
    assert cfg.download.long_video_max_height == 720
    assert cfg.moments is not None
    assert cfg.moments.reencode_clips is False
    assert cfg.moments.windowed_transcription is True
    assert cfg.moments.groq_whisper_model == "whisper-large-v3-turbo"
    assert cfg.editor is not None
    assert cfg.editor.video_preset == "veryfast"
    assert cfg.editor.video_crf == 22

    # Explicit env override
    monkeypatch.setenv("CLIPFORGE_STORAGE_MODE", "lite_15gb")
    cfg2 = load_config(Path("config.json"))
    assert cfg2.storage.mode == "lite_15gb"


def test_storage_quota_guard_lite_high_capacity_unlimited_and_buffer() -> None:
    guard = StorageQuotaGuard(
        StorageConfig(
            mode="auto",
            safety_buffer_gb=2.0,
            lite_threshold_gb=30.0,
            lite_aclips_cap=12,
            high_aclips_cap=200,
            lite_matrix_workers=3,
            high_matrix_workers=6,
        )
    )

    # 1. Free 15 GB user with 11 GB free (< 30 GB threshold) -> lite_15gb
    q_lite = DriveQuotaInfo(
        limit_bytes=15 * GIB,
        usage_bytes=4 * GIB,
        usage_in_drive_bytes=2 * GIB,
        usage_in_trash_bytes=0,
        free_bytes=11 * GIB,
        is_unlimited=False,
    )
    ev_lite = guard.evaluate(q_lite, pending_aclips_count=5)
    assert ev_lite.mode == "lite_15gb"
    assert ev_lite.can_ingest_more is True
    assert ev_lite.recommended_workers == 3
    assert ev_lite.permanent_delete is True

    # Rolling Aclips cap hits at 12
    ev_capped = guard.evaluate(q_lite, pending_aclips_count=12)
    assert ev_capped.can_ingest_more is False
    assert ev_capped.pause_reason == "lite_rolling_aclips_cap"

    # 2 GB safety buffer protects Gmail/Photos shared quota
    q_tight = DriveQuotaInfo(
        limit_bytes=15 * GIB,
        usage_bytes=int(13.5 * GIB),
        usage_in_drive_bytes=1 * GIB,
        usage_in_trash_bytes=0,
        free_bytes=int(1.5 * GIB),
        is_unlimited=False,
    )
    ev_tight = guard.evaluate(q_tight, pending_aclips_count=0)
    assert ev_tight.mode == "lite_15gb"
    assert ev_tight.can_ingest_more is False
    assert ev_tight.pause_reason == "drive_safety_buffer"

    # 2. 1 TB power user with 900 GB free -> high_capacity
    q_1tb = DriveQuotaInfo(
        limit_bytes=1024 * GIB,
        usage_bytes=124 * GIB,
        usage_in_drive_bytes=100 * GIB,
        usage_in_trash_bytes=0,
        free_bytes=900 * GIB,
        is_unlimited=False,
    )
    ev_1tb = guard.evaluate(q_1tb, pending_aclips_count=50)
    assert ev_1tb.mode == "high_capacity"
    assert ev_1tb.can_ingest_more is True
    assert ev_1tb.recommended_workers == 6

    # 3. Unlimited Workspace drive (limit=None) -> high_capacity
    q_unlim = DriveQuotaInfo(
        limit_bytes=None,
        usage_bytes=500 * GIB,
        usage_in_drive_bytes=500 * GIB,
        usage_in_trash_bytes=0,
        free_bytes=None,
        is_unlimited=True,
    )
    ev_unlim = guard.evaluate(q_unlim, pending_aclips_count=20)
    assert ev_unlim.mode == "high_capacity"
    assert ev_unlim.can_ingest_more is True
    assert ev_unlim.is_unlimited is True


def test_drive_permanent_delete_and_403_shared_drive_trash_fallback(tmp_path: Path) -> None:
    drive_cfg = DriveConfig(credentials_file=tmp_path / "c.json", token_file=tmp_path / "t.json")

    # 1. Personal My Drive permanent delete removes file completely
    svc_ok = _QuotaAndErrorDriveService()
    client_ok = GoogleDriveClient(svc_ok, drive_cfg)
    quota = client_ok.get_storage_quota()
    assert quota.free_gb == pytest.approx(11.0, abs=0.01)
    assert quota.user_email == "creator@example.com"

    f = client_ok.upload_json_data({"ok": True}, folder="Aclips", filename="clip.json")
    assert client_ok.delete_file(f.id) == "deleted"
    assert f.id not in svc_ok.items
    assert client_ok.delete_file(f.id) == "deleted"  # fake service pops cleanly

    # 2. Shared Drive Content Manager 403 falls back cleanly to Trash
    class _Forbidden403(RuntimeError):
        status_code = 403

    svc_403 = _QuotaAndErrorDriveService(
        delete_error=_Forbidden403("HttpError 403 insufficientFilePermissions")
    )
    client_403 = GoogleDriveClient(svc_403, drive_cfg)
    f2 = client_403.upload_json_data({"ok": True}, folder="Cclips", filename="clip2.json")
    outcome = client_403.delete_file(f2.id, trash_fallback=True)
    assert outcome == "trashed"
    assert svc_403.items[f2.id]["trashed"] is True


def test_drive_state_store_sync_and_parallel_delta_merge(tmp_path: Path) -> None:
    svc = _QuotaAndErrorDriveService()
    drive_cfg = DriveConfig(credentials_file=tmp_path / "c.json", token_file=tmp_path / "t.json")
    client = GoogleDriveClient(svc, drive_cfg)
    store = DriveStateStore(client)

    # Seed initial clip_history in Drive
    store.push_json(
        "clip_history",
        {
            "clips": [
                {
                    "video_id": "v1",
                    "start_sec": 10.0,
                    "end_sec": 45.0,
                    "clip_name": "seed_clip",
                    "created_at": "2026-12-26T00:00:00Z",
                    "stage": "cclips",
                }
            ]
        },
    )

    # Two parallel matrix workers write isolated delta files
    store.write_worker_delta(
        "run_99",
        0,
        clip_entries=[
            ClipHistoryEntry(
                video_id="v1",
                start_sec=100.0,
                end_sec=140.0,
                clip_name="w0_clip",
                created_at="2026-12-26T05:01:00Z",
                stage="cclips",
            )
        ],
        music_events=[{"track_id": "track_01", "round_robin_index": 0, "clip_id": "w0_clip"}],
        edited_clip_ids=["w0_clip"],
    )
    store.write_worker_delta(
        "run_99",
        1,
        clip_entries=[
            ClipHistoryEntry(
                video_id="v2",
                start_sec=20.0,
                end_sec=65.0,
                clip_name="w1_clip",
                created_at="2026-12-26T05:02:00Z",
                stage="cclips",
            )
        ],
        music_events=[{"track_id": "track_02", "round_robin_index": 1, "clip_id": "w1_clip"}],
        edited_clip_ids=["w1_clip"],
    )

    local_clip_hist = tmp_path / "clip_history.json"
    local_music_hist = tmp_path / "music_history.json"

    with patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader):
        summary = store.merge_worker_deltas(
            "run_99",
            clip_history_path=local_clip_hist,
            music_history_path=local_music_hist,
            delete_merged_deltas=True,
        )

    assert summary["deltas_merged"] == 2
    assert summary["deltas_deleted"] == 2
    assert summary["total_clip_history"] == 3
    assert set(summary["edited_clip_ids"]) == {"w0_clip", "w1_clip"}

    entries = load_clip_history_file(local_clip_hist)
    assert {e.clip_name for e in entries} == {"seed_clip", "w0_clip", "w1_clip"}

    music_state = json.loads(local_music_hist.read_text(encoding="utf-8"))
    assert music_state["last_track_id"] == "track_02"
    assert music_state["round_robin_index"] == 1
    assert len(music_state["history"]) == 2

    # Verify delta files were deleted from Drive _clipforge_state/
    state_files = client.list_files("State")
    assert all(not f.name.startswith("delta_run_99_") for f in state_files)
    assert {f.name for f in state_files} == {"clip_history.json", "music_history.json"}
