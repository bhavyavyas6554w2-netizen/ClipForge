"""Tests for ClipForge Phase 4: scheduler, 50/50 Pclips backlog, Gmail alerts, and uploaders."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from clipforge.cli import main as cli_main
from clipforge.config import (
    CustomPlatformConfig,
    CustomPlatformUploadConfig,
    GmailAlertConfig,
    UploaderConfig,
    load_config,
)
from clipforge.scheduler import (
    QueuedClip,
    check_backlog_and_alert,
    compute_upload_slots,
    find_aged_backlog_items,
    plan_daily_uploads,
    run_daily_upload_batch,
    run_edit_window,
    run_next_upload_slot,
)
from clipforge.storage.gdrive import GoogleDriveClient
from clipforge.uploader import (
    UploadMetadata,
    build_upload_metadata,
    upload_to_custom_platform,
    upload_to_facebook_reels,
    upload_to_instagram_reels,
    upload_to_platforms,
    upload_to_youtube_shorts,
)
from tests.test_phase2 import _FakeDriveService, _FakeMediaDownloader


def _write_dummy_clip(folder: Path, clip_id: str, created_at: datetime, queued_at: datetime | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    mp4 = folder / f"{clip_id}_edited.mp4"
    meta = folder / f"{clip_id}_edited.json"
    mp4.write_bytes(f"mp4-{clip_id}".encode("utf-8"))
    payload = {
        "clip_id": clip_id,
        "channel_name": "IShowSpeed",
        "hook_title": f"Highlight {clip_id}",
        "tags": ["gaming", "viral"],
        "created_at": created_at.isoformat(),
    }
    if queued_at is not None:
        payload["queued_at"] = queued_at.isoformat()
    meta.write_text(json.dumps(payload), encoding="utf-8")
    return mp4


def test_load_config_phase4_sections_and_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "schedule": {
                    "edit_start_time": "05:00",
                    "upload_start_time": "07:00",
                    "upload_interval_minutes": 10,
                    "daily_upload_cap": 6,
                    "backlog_alert_days": 7,
                    "timezone": "UTC",
                    "state_file": "temp/scheduler_state.json",
                    "platforms": ["youtube", "instagram", "facebook"],
                },
                "uploader": {
                    "youtube_privacy_status": "unlisted",
                    "youtube_category_id": "20",
                    "graph_api_version": "v21.0",
                },
            }
        ),
        encoding="utf-8",
    )
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "INSTAGRAM_ACCESS_TOKEN=ig_tok",
                "INSTAGRAM_IG_USER_ID=ig_123",
                "FACEBOOK_ACCESS_TOKEN=fb_tok",
                "FACEBOOK_PAGE_ID=fb_456",
                "PUBLIC_VIDEO_BASE_URL=https://cdn.example.com/clips",
                "GMAIL_ALERT_EMAIL=alerts@example.com",
                "GMAIL_APP_PASSWORD=abcd efgh ijkl mnop",
                "GMAIL_ALERT_TO=owner@example.com",
                "CLIPFORGE_TIMEZONE=America/New_York",
            ]
        ),
        encoding="utf-8",
    )
    for var in (
        "INSTAGRAM_ACCESS_TOKEN",
        "INSTAGRAM_IG_USER_ID",
        "FACEBOOK_ACCESS_TOKEN",
        "FACEBOOK_PAGE_ID",
        "PUBLIC_VIDEO_BASE_URL",
        "GMAIL_ALERT_EMAIL",
        "GMAIL_APP_PASSWORD",
        "GMAIL_ALERT_TO",
        "CLIPFORGE_TIMEZONE",
    ):
        monkeypatch.delenv(var, raising=False)

    with patch.dict(os.environ, {}, clear=False):
        cfg = load_config(config_path=cfg_file, env_path=env_file)
    assert cfg.schedule is not None
    assert cfg.schedule.edit_start_time == "05:00"
    assert cfg.schedule.upload_start_time == "07:00"
    assert cfg.schedule.upload_interval_minutes == 10
    assert cfg.schedule.daily_upload_cap == 6
    assert cfg.schedule.backlog_alert_days == 7
    assert cfg.schedule.timezone == "America/New_York"

    assert cfg.uploader is not None
    assert cfg.uploader.youtube_privacy_status == "unlisted"
    assert cfg.uploader.instagram_access_token == "ig_tok"
    assert cfg.uploader.instagram_ig_user_id == "ig_123"
    assert cfg.uploader.facebook_access_token == "fb_tok"
    assert cfg.uploader.facebook_page_id == "fb_456"
    assert cfg.uploader.public_video_base_url == "https://cdn.example.com/clips"

    assert cfg.gmail_alert is not None
    assert cfg.gmail_alert.is_configured is True
    assert cfg.gmail_alert.recipient_email == "owner@example.com"


def test_youtube_instagram_facebook_dry_run_and_mocks(tmp_path: Path) -> None:
    clip = _write_dummy_clip(tmp_path, "clip_up_01", datetime.now(timezone.utc))
    meta = build_upload_metadata(clip, brand_name="ClipForge")
    assert "#Shorts" in meta.title

    up_cfg = UploaderConfig(
        youtube_client_secrets_file=tmp_path / "creds.json",
        youtube_token_file=tmp_path / "tok.json",
        instagram_access_token="ig_tok",
        instagram_ig_user_id="178414000000",
        facebook_access_token="fb_tok",
        facebook_page_id="99887766",
        public_video_base_url="https://cdn.example.com/cclips",
    )

    # 1. Dry-run across all 3 platforms
    dry_results = upload_to_platforms(clip, meta, up_cfg, dry_run=True)
    assert len(dry_results) == 3
    assert all(r.success and r.dry_run and r.status == "dry_run" for r in dry_results)

    # 2. YouTube Shorts live upload via mocked resumable MediaFileUpload
    fake_yt = MagicMock()
    fake_req = MagicMock()
    chunk_status = MagicMock()
    chunk_status.progress.return_value = 0.5
    fake_req.next_chunk.side_effect = [(chunk_status, None), (None, {"id": "yt_short_999"})]
    fake_yt.videos.return_value.insert.return_value = fake_req

    yt_res = upload_to_youtube_shorts(clip, meta, up_cfg, service=fake_yt, dry_run=False)
    assert yt_res.success is True
    assert yt_res.remote_id == "yt_short_999"
    assert yt_res.remote_url == "https://youtube.com/shorts/yt_short_999"
    insert_kwargs = fake_yt.videos.return_value.insert.call_args.kwargs
    assert insert_kwargs["part"] == "snippet,status"
    assert insert_kwargs["body"]["status"]["selfDeclaredMadeForKids"] is False

    # 3. Instagram Reels live upload via mocked Graph API (/media -> poll -> /media_publish)
    ig_session = MagicMock()
    ig_create = MagicMock(json=lambda: {"id": "ig_creation_1"})
    ig_poll_1 = MagicMock(json=lambda: {"status_code": "IN_PROGRESS"})
    ig_poll_2 = MagicMock(json=lambda: {"status_code": "FINISHED"})
    ig_pub = MagicMock(json=lambda: {"id": "ig_media_777"})
    ig_session.post.side_effect = [ig_create, ig_pub]
    ig_session.get.side_effect = [ig_poll_1, ig_poll_2]

    ig_res = upload_to_instagram_reels(
        clip,
        meta,
        up_cfg,
        session=ig_session,
        sleep_fn=lambda _: None,
        poll_interval_seconds=0.0,
        dry_run=False,
    )
    assert ig_res.success is True
    assert ig_res.remote_id == "ig_media_777"
    assert ig_session.post.call_count == 2
    assert ig_session.get.call_count == 2

    # Instagram fails cleanly when public URL is missing in live mode
    no_url_cfg = UploaderConfig(instagram_access_token="t", instagram_ig_user_id="1", public_video_base_url=None)
    ig_missing_url = upload_to_instagram_reels(
        clip,
        UploadMetadata(clip_id="c1", title="T #Shorts", description="D"),
        no_url_cfg,
        dry_run=False,
    )
    assert ig_missing_url.success is False
    assert ig_missing_url.status == "missing_public_url"

    # 4. Facebook Reels live upload via mocked 3-step Graph API
    fb_session = MagicMock()
    fb_start = MagicMock(json=lambda: {"video_id": "fb_vid_55", "upload_url": "https://rupload.facebook.com/up/55"})
    fb_bin = MagicMock(json=lambda: {"success": True})
    fb_finish = MagicMock(json=lambda: {"success": True})
    fb_session.post.side_effect = [fb_start, fb_bin, fb_finish]

    fb_res = upload_to_facebook_reels(clip, meta, up_cfg, session=fb_session, dry_run=False)
    assert fb_res.success is True
    assert fb_res.remote_id == "fb_vid_55"
    assert fb_res.remote_url == "https://www.facebook.com/reel/fb_vid_55"
    assert fb_session.post.call_count == 3


def test_scheduler_50_50_split_cadence_cap_and_slots(tmp_path: Path) -> None:
    cfg = load_config(Path("config.json"))
    assert cfg.schedule is not None
    now_0700 = datetime(2026, 12, 6, 7, 0, tzinfo=timezone.utc)

    slots = compute_upload_slots(now_0700.date(), timezone.utc, "07:00", 10, 6)
    assert [s.strftime("%H:%M") for s in slots] == [
        "07:00",
        "07:10",
        "07:20",
        "07:30",
        "07:40",
        "07:50",
    ]

    cclips = [
        QueuedClip(
            clip_id=f"fresh_{i}",
            filename=f"fresh_{i}.mp4",
            source_folder="Cclips",
            created_at=now_0700 - timedelta(hours=6 - i),
        )
        for i in range(1, 6)  # 5 fresh clips
    ]
    pclips = [
        QueuedClip(
            clip_id=f"old_{i}",
            filename=f"old_{i}.mp4",
            source_folder="Pclips",
            created_at=now_0700 - timedelta(days=10 - i),
            queued_at=now_0700 - timedelta(days=10 - i),  # oldest is 9 days, then 8, 7, 6
        )
        for i in range(1, 5)  # 4 backlog clips
    ]

    plan = plan_daily_uploads(cclips, pclips, cfg.schedule, now=now_0700)
    assert len(plan.scheduled) == 6
    fresh_chosen = [s for s in plan.scheduled if s.source_folder == "Cclips"]
    backlog_chosen = [s for s in plan.scheduled if s.source_folder == "Pclips"]
    assert len(fresh_chosen) == 3
    assert len(backlog_chosen) == 3
    # Oldest backlog clips first
    assert [s.clip.clip_id for s in backlog_chosen] == ["old_1", "old_2", "old_3"]
    # Remaining 2 fresh clips overflow to Pclips
    assert [c.clip_id for c in plan.overflow_to_pclips] == ["fresh_4", "fresh_5"]
    # Clips >= 7 days old flagged for Gmail alert
    assert [a.clip_id for a in plan.aged_backlog] == ["old_1", "old_2", "old_3"]

    # Edge case: empty Pclips -> all 5 fresh clips fill daily cap without wasting slots
    plan_no_backlog = plan_daily_uploads(cclips, [], cfg.schedule, now=now_0700)
    assert len(plan_no_backlog.scheduled) == 5
    assert plan_no_backlog.overflow_to_pclips == []


def test_run_next_upload_slot_6_day_cap_overflow_and_gmail_alert(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text((Path("config.json")).read_text(encoding="utf-8"), encoding="utf-8")
    env_path = tmp_path / ".env"
    env_path.write_text(
        "GMAIL_ALERT_EMAIL=sender@example.com\nGMAIL_APP_PASSWORD=app_pw_123\nGMAIL_ALERT_TO=dest@example.com\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("GMAIL_ALERT_EMAIL", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)
    monkeypatch.delenv("GMAIL_ALERT_TO", raising=False)
    with patch.dict(os.environ, {}, clear=False):
        cfg = load_config(cfg_path, env_path=env_path)
    assert cfg.schedule is not None

    # Use temp state file & youtube-only platform for crisp state verification
    from dataclasses import replace

    cfg = replace(
        cfg,
        schedule=replace(
            cfg.schedule,
            timezone="UTC",
            state_file=tmp_path / "state.json",
            platforms=("youtube",),
        ),
    )

    cclips_dir = tmp_path / "cclips"
    pclips_dir = tmp_path / "pclips"
    now_utc = datetime(2026, 12, 6, 7, 0, tzinfo=timezone.utc)

    for i in range(1, 6):
        _write_dummy_clip(cclips_dir, f"fresh_{i}", now_utc - timedelta(hours=6 - i))
    for i, age in enumerate((8, 5, 3), start=1):
        _write_dummy_clip(
            pclips_dir,
            f"back_{i}",
            now_utc - timedelta(days=age),
            queued_at=now_utc - timedelta(days=age),
        )

    # Before 07:00 window -> blocked unless force_window=True
    early = run_next_upload_slot(
        cfg,
        source="local",
        local_cclips_dir=cclips_dir,
        local_pclips_dir=pclips_dir,
        now=datetime(2026, 12, 6, 6, 45, tzinfo=timezone.utc),
        dry_run=False,
    )
    assert early.executed is False
    assert "Before upload window" in early.reason

    fake_yt = MagicMock()
    fake_yt.videos.return_value.insert.return_value.next_chunk.side_effect = [
        (None, {"id": f"yt_{idx}"}) for idx in range(1, 10)
    ]
    fake_smtp_server = MagicMock()
    fake_smtp_cm = MagicMock()
    fake_smtp_cm.__enter__.return_value = fake_smtp_server
    fake_smtp_factory = MagicMock(return_value=fake_smtp_cm)

    # Execute 6 slots one by one -> exact 3 fresh + 3 backlog split!
    slot_reports = []
    for idx in range(6):
        rep = run_next_upload_slot(
            cfg,
            source="local",
            local_cclips_dir=cclips_dir,
            local_pclips_dir=pclips_dir,
            now=now_utc + timedelta(minutes=10 * idx),
            dry_run=False,
            youtube_service=fake_yt,
            smtp_factory=fake_smtp_factory,
        )
        assert rep.executed is True
        slot_reports.append(rep)

    assert sum(1 for r in slot_reports if r.source_folder == "Cclips") == 3
    assert sum(1 for r in slot_reports if r.source_folder == "Pclips") == 3
    # Remaining 2 fresh clips moved from Cclips -> Pclips after hitting 6/day cap
    assert len(list(cclips_dir.glob("*.mp4"))) == 0
    assert len(list(pclips_dir.glob("*.mp4"))) == 2

    # 7th slot on the same day is blocked by daily cap
    seventh = run_next_upload_slot(
        cfg,
        source="local",
        local_cclips_dir=cclips_dir,
        local_pclips_dir=pclips_dir,
        now=now_utc + timedelta(minutes=60),
        dry_run=False,
    )
    assert seventh.executed is False
    assert "Daily upload cap reached" in seventh.reason

    # Verify Gmail alert sent for the 8-day aged clip
    assert fake_smtp_factory.called
    assert fake_smtp_server.login.called
    assert fake_smtp_server.send_message.called
    sent_email = fake_smtp_server.send_message.call_args_list[0].args[0]
    assert sent_email["To"] == "dest@example.com"


def test_drive_mode_batch_cadence_and_7day_alert(tmp_path: Path) -> None:
    from dataclasses import replace

    cfg = load_config(Path("config.json"))
    assert cfg.schedule is not None and cfg.drive is not None
    cfg = replace(
        cfg,
        schedule=replace(
            cfg.schedule,
            timezone="UTC",
            state_file=tmp_path / "drive_state.json",
            platforms=("youtube",),
        ),
        gmail_alert=GmailAlertConfig(
            email="sender@example.com",
            app_password="app_pw_123",
            to_email="owner@example.com",
        ),
    )

    drive_service = _FakeDriveService()
    drive_client = GoogleDriveClient(service=drive_service, config=cfg.drive)
    folders = drive_client.ensure_stage_folders()

    now_utc = datetime(2026, 12, 6, 7, 0, tzinfo=timezone.utc)
    # Seed 4 clips in Drive Cclips/ and 1 aged clip (9 days old) in Drive Pclips/
    for i in range(1, 5):
        mp4 = _write_dummy_clip(tmp_path / "seed_c", f"dc_{i}", now_utc - timedelta(hours=i))
        drive_client.upload_file(
            mp4,
            "Cclips",
            mimetype="video/mp4",
            app_properties={"clip_id": f"dc_{i}", "stage": "cclips"},
        )
        drive_client.upload_file(mp4.with_suffix(".json"), "Cclips", mimetype="application/json")

    old_mp4 = _write_dummy_clip(
        tmp_path / "seed_p",
        "dp_old",
        now_utc - timedelta(days=9),
        queued_at=now_utc - timedelta(days=9),
    )
    drive_client.upload_file(
        old_mp4,
        "Pclips",
        mimetype="video/mp4",
        app_properties={
            "clip_id": "dp_old",
            "stage": "pclips",
            "queued_at": (now_utc - timedelta(days=9)).isoformat(),
        },
    )
    drive_client.upload_file(old_mp4.with_suffix(".json"), "Pclips", mimetype="application/json")

    fake_yt = MagicMock()
    fake_yt.videos.return_value.insert.return_value.next_chunk.side_effect = [
        (None, {"id": f"yt_d_{i}"}) for i in range(1, 10)
    ]
    fake_smtp_server = MagicMock()
    fake_smtp_cm = MagicMock()
    fake_smtp_cm.__enter__.return_value = fake_smtp_server
    fake_smtp_factory = MagicMock(return_value=fake_smtp_cm)
    sleeps: list[float] = []

    with patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader):
        aged, alert = check_backlog_and_alert(
            cfg,
            source="drive",
            drive_client=drive_client,
            now=now_utc,
            dry_run=False,
            smtp_factory=fake_smtp_factory,
        )
        assert len(aged) == 1
        assert aged[0].clip_id == "dp_old"
        assert aged[0].age_days >= 9.0
        assert alert is not None and alert.sent is True

        report = run_daily_upload_batch(
            cfg=cfg,
            source="drive",
            drive_client=drive_client,
            now=now_utc,
            wait_cadence=True,
            sleep_fn=sleeps.append,
            dry_run=False,
            youtube_service=fake_yt,
            smtp_factory=fake_smtp_factory,
        )

    assert len(report.slot_reports) == 5  # 4 Cclips + 1 Pclips
    assert sleeps == [600.0, 600.0, 600.0, 600.0]  # 10-min cadence between slots
    assert len(drive_client.list_files("Cclips")) == 0
    assert len(drive_client.list_files("Pclips")) == 0
    assert folders["Cclips"] != folders["Pclips"]


def test_cli_phase4_dry_run_commands_and_edit_window_guard(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    clip = _write_dummy_clip(tmp_path / "cclips", "cli_clip_1", datetime.now(timezone.utc))
    pclips = tmp_path / "pclips"
    _write_dummy_clip(
        pclips,
        "cli_old_1",
        datetime.now(timezone.utc) - timedelta(days=8),
        queued_at=datetime.now(timezone.utc) - timedelta(days=8),
    )

    assert cli_main(["upload-clip", str(clip), "--dry-run"]) == 0
    out_upload = json.loads(capsys.readouterr().out)
    assert len(out_upload) == 3
    assert all(item["dry_run"] is True and item["success"] is True for item in out_upload)

    assert (
        cli_main(
            [
                "schedule-plan",
                "--source",
                "local",
                "--cclips-dir",
                str(tmp_path / "cclips"),
                "--pclips-dir",
                str(pclips),
            ]
        )
        == 0
    )
    out_plan = json.loads(capsys.readouterr().out)
    assert out_plan["scheduled_count"] == 2
    assert len(out_plan["aged_backlog"]) == 1

    assert (
        cli_main(
            [
                "check-backlog",
                "--source",
                "local",
                "--pclips-dir",
                str(pclips),
                "--dry-run",
            ]
        )
        == 0
    )
    out_backlog = json.loads(capsys.readouterr().out)
    assert out_backlog["aged_count"] == 1
    assert out_backlog["alert_result"]["status"] == "dry_run"

    # 5 AM edit window check guard
    cfg = load_config(Path("config.json"))
    early_edit = run_edit_window(
        cfg,
        now=datetime(2026, 12, 6, 4, 30, tzinfo=timezone.utc),
        force_window=False,
    )
    assert early_edit["executed"] is False
    assert "Before edit window" in early_edit["reason"]


def test_custom_platform_uploader_multipart_json_dry_run_and_secret_hygiene(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clip = _write_dummy_clip(tmp_path / "cclips", "custom_clip_1", datetime.now(timezone.utc))
    meta = UploadMetadata(
        clip_id="custom_clip_1",
        title="Custom Platform Hook",
        description="Test description",
        tags=("gaming", "clips"),
        channel_name="IShowSpeed",
        video_url="https://cdn.example.com/custom_clip_1.mp4",
    )

    # 1. Raw secret pasted into api_key_env_var is rejected cleanly
    bad_plat = CustomPlatformConfig(
        id="my_social",
        name="MySocial",
        enabled=True,
        upload=CustomPlatformUploadConfig(
            enabled=True,
            endpoint_url="https://api.mysocial.test/v1/upload",
            auth_type="bearer",
            api_key_env_var="ghp_test_fixture",  # secret-scan: allow
        ),
    )
    bad_res = upload_to_custom_platform(clip, meta, bad_plat, dry_run=False)
    assert bad_res.success is False
    assert bad_res.status == "invalid_env_var"

    # 2. Missing env var returns missing_credentials when not dry-run
    plat_multipart = CustomPlatformConfig(
        id="tiktok_bridge",
        name="TikTok Bridge",
        enabled=True,
        upload=CustomPlatformUploadConfig(
            enabled=True,
            endpoint_url="https://api.bridge.test/videos",
            method="POST",
            auth_type="bearer",
            api_key_env_var="TIKTOK_BRIDGE_TEST_KEY",
            payload_mode="multipart_file",
            file_field_name="media_file",
            extra_headers={"X-App": "ClipForge"},
            extra_fields={"visibility": "public"},
        ),
    )
    monkeypatch.delenv("TIKTOK_BRIDGE_TEST_KEY", raising=False)
    missing_res = upload_to_custom_platform(clip, meta, plat_multipart, dry_run=False)
    assert missing_res.success is False
    assert missing_res.status == "missing_credentials"

    # 3. Dry-run succeeds without credentials
    dry_res = upload_to_custom_platform(clip, meta, plat_multipart, dry_run=True)
    assert dry_res.success is True
    assert dry_res.dry_run is True
    assert dry_res.status == "dry_run"

    # 4. Multipart upload sends file stream, auth header, extra_headers, and extra_fields
    monkeypatch.setenv("TIKTOK_BRIDGE_TEST_KEY", "secret-val-999")
    captured_requests: list[dict] = []

    class FakeHttp:
        def request(self, method: str, url: str, **kwargs: object) -> MagicMock:
            captured_requests.append({"method": method, "url": url, **kwargs})
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            resp.json.return_value = {"id": "custom_vid_42", "url": "https://bridge.test/v/42"}
            return resp

    ok_multipart = upload_to_custom_platform(
        clip, meta, plat_multipart, session=FakeHttp(), dry_run=False
    )
    assert ok_multipart.success is True
    assert ok_multipart.remote_id == "custom_vid_42"
    assert ok_multipart.remote_url == "https://bridge.test/v/42"
    assert captured_requests[0]["headers"]["Authorization"] == "Bearer secret-val-999"
    assert captured_requests[0]["headers"]["X-App"] == "ClipForge"
    assert captured_requests[0]["data"]["visibility"] == "public"
    assert "media_file" in captured_requests[0]["files"]

    # 5. JSON video_url upload
    plat_json = CustomPlatformConfig(
        id="webhook_dest",
        name="Webhook Dest",
        enabled=True,
        upload=CustomPlatformUploadConfig(
            enabled=True,
            endpoint_url="https://hooks.test/clip",
            method="PUT",
            auth_type="header",
            auth_header_name="X-Api-Key",
            api_key_env_var="TIKTOK_BRIDGE_TEST_KEY",
            payload_mode="json_video_url",
            extra_fields={"channel": "main"},
        ),
    )
    ok_json = upload_to_custom_platform(
        clip, meta, plat_json, session=FakeHttp(), dry_run=False
    )
    assert ok_json.success is True
    assert captured_requests[1]["method"] == "PUT"
    assert captured_requests[1]["headers"]["X-Api-Key"] == "secret-val-999"
    assert captured_requests[1]["json"]["video_url"] == "https://cdn.example.com/custom_clip_1.mp4"
    assert captured_requests[1]["json"]["channel"] == "main"

    # 6. Dispatcher uploads default 3 + enabled custom_platforms, and CLI --platform <custom_id> works
    results = upload_to_platforms(
        clip,
        meta,
        UploaderConfig(),
        platforms=["youtube", "instagram", "facebook", "tiktok_bridge"],
        custom_platforms=[plat_multipart],
        dry_run=True,
    )
    assert [r.platform for r in results] == ["youtube", "instagram", "facebook", "tiktok_bridge"]

    custom_cfg_path = tmp_path / "custom_config.json"
    custom_cfg_path.write_text(
        json.dumps(
            {
                "custom_platforms": [
                    {
                        "id": "snap_api",
                        "name": "Snapchat API",
                        "enabled": True,
                        "upload": {
                            "enabled": True,
                            "endpoint_url": "https://api.snap.test/upload",
                            "api_key_env_var": "SNAP_TOKEN",
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert cli_main(
        ["--config", str(custom_cfg_path), "upload-clip", str(clip), "--platform", "snap_api", "--dry-run"]
    ) == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert [item["platform"] for item in cli_out] == ["snap_api"]
    assert cli_out[0]["dry_run"] is True
