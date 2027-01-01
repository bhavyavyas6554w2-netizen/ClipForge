"""Tests for StorageQuotaGuard, DriveStateStore, permanent delete + 403 fallback, and config defaults."""

from __future__ import annotations

import json
import ssl
from pathlib import Path
from unittest.mock import MagicMock, patch

import httplib2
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
    minimal_cfg = tmp_path / "minimal_config.json"
    minimal_cfg.write_text('{"brand_name": "ClipForge", "channels": []}', encoding="utf-8")
    cfg = load_config(minimal_cfg)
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
    assert isinstance(cfg.editor.video_preset, str) and cfg.editor.video_preset
    assert 0 <= cfg.editor.video_crf <= 51

    # Smoke-test live config.json parses cleanly without pinning user-editable preset values
    live_cfg = load_config(Path("config.json"))
    assert live_cfg.editor is not None
    assert isinstance(live_cfg.editor.video_preset, str) and live_cfg.editor.video_preset
    assert 0 <= live_cfg.editor.video_crf <= 51

    # Explicit env override
    monkeypatch.setenv("CLIPFORGE_STORAGE_MODE", "lite_15gb")
    cfg2 = load_config(minimal_cfg)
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


def test_drive_client_rebuilds_transport_and_recovers_from_socket_errors(tmp_path: Path) -> None:
    """GoogleDriveClient recovers from BrokenPipeError / ConnectionResetError / ssl.SSLError by rebuilding service."""
    drive_cfg = DriveConfig(
        credentials_file=tmp_path / "credentials.json",
        token_file=tmp_path / "token.json",
    )
    # Seed a persistent underlying store shared across rebuilt service instances
    backing_service = _QuotaAndErrorDriveService()
    seed_client = GoogleDriveClient(backing_service, drive_cfg)
    aclips_id = seed_client.resolve_folder_id("Aclips")

    local_mp4 = tmp_path / "clip_retry.mp4"
    local_mp4.write_bytes(b"video-bytes-for-drive-retry")
    dl_dest = tmp_path / "downloaded_retry.mp4"

    class _FlakyDriveService:
        def __init__(self, fail_plan: dict[str, list[Exception]], service_idx: int) -> None:
            self._fail_plan = fail_plan
            self._idx = service_idx
            self.closed = False
            self._http = MagicMock()
            self._http.http = MagicMock()
            self._http.http.connections = {"https:www.googleapis.com:443": MagicMock()}

        def _maybe_raise(self, op: str) -> None:
            queue = self._fail_plan.get(op)
            if queue:
                raise queue.pop(0)

        def about(self) -> _FlakyDriveService:
            return self

        def files(self) -> _FlakyDriveService:
            return self

        def get(self, **kwargs: object) -> object:
            self._maybe_raise("get")
            return backing_service.get(**kwargs)

        def list(self, **kwargs: object) -> object:
            q = str(kwargs.get("q") or "")
            op = "find_file_in_folder" if "name = '" in q and "trashed = false" in q else "list_files"
            self._maybe_raise(op)
            return backing_service.list(**kwargs)

        def create(self, **kwargs: object) -> object:
            self._maybe_raise("upload_file")
            return backing_service.create(**kwargs)

        def update(self, **kwargs: object) -> object:
            self._maybe_raise("upload_file")
            return backing_service.update(**kwargs)

        def get_media(self, **kwargs: object) -> object:
            self._maybe_raise("download_file")
            return backing_service.get_media(**kwargs)

        def delete(self, **kwargs: object) -> object:
            self._maybe_raise("delete_file")
            return backing_service.delete(**kwargs)

    fail_plan: dict[str, list[Exception]] = {
        "find_file_in_folder": [BrokenPipeError(32, "Broken pipe")],
        "upload_file": [ConnectionResetError(104, "Connection reset by peer")],
        "download_file": [ssl.SSLError("EOF occurred in violation of protocol")],
        "list_files": [TimeoutError("timed out")],
        "get": [BrokenPipeError(32, "Broken pipe on quota")],
        "delete_file": [ConnectionAbortedError("Software caused connection abort")],
    }
    built_services: list[_FlakyDriveService] = []

    def _service_factory() -> _FlakyDriveService:
        svc = _FlakyDriveService(fail_plan, len(built_services) + 1)
        built_services.append(svc)
        return svc

    sleep_calls: list[float] = []
    client = GoogleDriveClient(
        service=_service_factory(),
        config=drive_cfg,
        service_factory=_service_factory,
        sleep_fn=sleep_calls.append,
        max_attempts=5,
    )

    # 1. find_file_in_folder recovers from BrokenPipeError and rebuilds service
    assert client.find_file_in_folder(aclips_id, "missing.mp4") is None
    assert client._rebuild_count == 1
    assert len(built_services) == 2

    # 2. upload_file recovers from ConnectionResetError (and closes/recreates MediaFileUpload cleanly)
    uploaded = client.upload_file(local_mp4, folder=aclips_id, mimetype="video/mp4")
    assert uploaded.name == "clip_retry.mp4"
    assert client._rebuild_count == 2

    # 3. download_file recovers from ssl.SSLError
    with patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader):
        out_path = client.download_file(uploaded.id, dl_dest)
    assert out_path.read_bytes() == b"video-bytes-for-drive-retry"
    assert client._rebuild_count == 3

    # 4. list_files, get_storage_quota, upload_json_data, and delete_file recover cleanly
    listed = client.list_files(aclips_id)
    assert len(listed) == 1
    quota = client.get_storage_quota()
    assert quota.user_email == "creator@example.com"
    json_f = client.upload_json_data({"checkpoint": 1}, folder=aclips_id, filename="state.json")
    assert json_f.name == "state.json"
    assert client.delete_file(uploaded.id) == "deleted"
    assert client._rebuild_count == 6
    assert len(sleep_calls) == 6

    # 5. Resumable next_chunk() loop also rebuilds transport mid-upload on BrokenPipeError
    resumable_attempts = {"calls": 0}

    class _ResumableReq:
        def __init__(self, fail_on_first_chunk: bool) -> None:
            self.resumable = object()
            self.resumable_uri = "https://upload.googleapis.com/resumable/session_1"
            self._fail = fail_on_first_chunk

        def next_chunk(self, http: object = None) -> tuple[None, dict]:
            resumable_attempts["calls"] += 1
            if self._fail and resumable_attempts["calls"] == 1:
                raise BrokenPipeError(32, "Broken pipe during media chunk")
            return None, {
                "id": "resumable_ok_1",
                "name": "resumable.mp4",
                "mimeType": "video/mp4",
                "parents": [aclips_id],
            }

    res_out = client._execute_single_request(_ResumableReq(fail_on_first_chunk=True))
    assert res_out["id"] == "resumable_ok_1"
    assert resumable_attempts["calls"] == 2
    assert client._rebuild_count == 7


def test_build_drive_service_strips_http_308_and_never_retries_redirect_missing_location(
    tmp_path: Path,
) -> None:
    """build_drive_service strips 308 from httplib2 redirect_codes and never retries RedirectMissingLocation."""
    from google.oauth2.credentials import Credentials

    from clipforge.storage.gdrive import _is_transient_drive_error, build_drive_service

    drive_cfg = DriveConfig(
        credentials_file=tmp_path / "credentials.json",
        token_file=tmp_path / "token.json",
    )
    fake_creds = MagicMock(spec=Credentials)
    fake_creds.expired = False

    with patch("clipforge.storage.gdrive.load_drive_credentials", return_value=fake_creds):
        with patch("clipforge.storage.gdrive.build") as mock_build:
            mock_build.side_effect = lambda *_a, **kw: MagicMock(_http=kw["http"])
            svc = build_drive_service(drive_cfg, allow_interactive_oauth=False, http_timeout=30.0)

    raw_http = svc._http.http
    assert 308 not in raw_http.redirect_codes

    # Also verify _rebuild_service uses the same safe transport
    client = GoogleDriveClient(
        service=svc,
        config=drive_cfg,
        max_attempts=4,
        sleep_fn=lambda _s: None,
    )
    # Create dummy credentials file so _rebuild_service takes build_drive_service branch
    drive_cfg.token_file.write_text("{}", encoding="utf-8")
    with patch("clipforge.storage.gdrive.load_drive_credentials", return_value=fake_creds):
        with patch("clipforge.storage.gdrive.build") as mock_build:
            mock_build.side_effect = lambda *_a, **kw: MagicMock(_http=kw["http"])
            client._rebuild_service()
    assert 308 not in client.service._http.http.redirect_codes

    # Deterministic RedirectMissingLocation must NEVER be classified or retried as transient
    exc = httplib2.RedirectMissingLocation(
        "Redirected but the response is missing a Location: header.",
        response={"status": "308"},
        content=b"",
    )
    assert _is_transient_drive_error(exc) is False

    attempts = {"execute": 0, "chunk": 0}
    rebuilds_before = client._rebuild_count

    def _failing_factory() -> object:
        attempts["execute"] += 1
        raise exc

    with pytest.raises(httplib2.RedirectMissingLocation):
        client._execute_with_retry(_failing_factory)
    assert attempts["execute"] == 1
    assert client._rebuild_count == rebuilds_before

    class _Bad308ChunkReq:
        resumable = object()
        resumable_uri = "https://upload.googleapis.com/resumable/session_308"

        def next_chunk(self, http: object = None) -> tuple[None, dict]:
            attempts["chunk"] += 1
            raise exc

    with pytest.raises(httplib2.RedirectMissingLocation):
        client._execute_single_request(_Bad308ChunkReq())
    assert attempts["chunk"] == 1
    assert client._rebuild_count == rebuilds_before
