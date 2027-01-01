"""Tests for ClipForge Phase 4: scheduler, 50/50 Pclips backlog, Gmail alerts, and uploaders."""

from __future__ import annotations

from dataclasses import replace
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

    # 5 PM NY (17:00 America/New_York = 22:00 UTC) edit window check guard using isolated schedule
    from clipforge.config import ScheduleConfig
    cfg = replace(
        load_config(Path("config.json")),
        schedule=ScheduleConfig(
            edit_start_time="17:00",
            upload_start_time="07:00",
            timezone="America/New_York",
        ),
    )
    early_edit = run_edit_window(
        cfg,
        now=datetime(2026, 12, 6, 21, 30, tzinfo=timezone.utc),  # 16:30 EST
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


def test_run_edit_window_drive_sidecar_uses_drive_metadata_file_id(tmp_path: Path) -> None:
    """BUG-01 regression: run_edit_window(upload_drive=True) reads clip_rec.drive_metadata_file_id."""
    from clipforge.config import DriveConfig
    from clipforge.editor.pipeline import EditedClipResult
    from clipforge.scanner.selector import ClipCandidateRecord, RankedClip, SelectionResult
    from clipforge.scanner.youtube_scanner import ScannedVideo

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [{"name": "IShowSpeed", "channel_id": "UC1", "enabled": True}],
                "download": {
                    "output_dir": str(tmp_path / "downloads"),
                    "chunks_dir": str(tmp_path / "chunks"),
                },
                "moments": {"clips_dir": str(tmp_path / "aclips")},
                "editor": {"output_dir": str(tmp_path / "cclips")},
                "schedule": {
                    "edit_start_time": "05:00",
                    "state_file": str(tmp_path / "state.json"),
                },
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(config_path=cfg_path)

    service = _FakeDriveService()
    client = GoogleDriveClient(
        service=service,
        config=DriveConfig(credentials_file=tmp_path / "c.json", token_file=tmp_path / "t.json"),
    )
    client.ensure_stage_folders()

    raw_mp4 = tmp_path / "src_clip.mp4"
    raw_meta = tmp_path / "src_clip.json"
    raw_mp4.write_bytes(b"fake-video-bytes")
    raw_meta.write_text(
        json.dumps(
            {
                "clip_id": "clip_drive_01",
                "channel_name": "IShowSpeed",
                "video_id": "vid_01",
                "hook_title": "Crazy Drive Clip",
            }
        ),
        encoding="utf-8",
    )
    mp4_df = client.upload_file(raw_mp4, folder="Aclips", remote_name="clip_drive_01.mp4", mimetype="video/mp4")
    meta_df = client.upload_file(raw_meta, folder="Aclips", remote_name="clip_drive_01.json", mimetype="application/json")

    vid_file = tmp_path / "vod.mp4"
    vid_file.write_bytes(b"vod")
    fake_video = ScannedVideo(
        channel_name="IShowSpeed",
        channel_id="UC1",
        video_id="vid_01",
        title="Stream",
        url="https://www.youtube.com/watch?v=vid_01",
        live_status="was_live",
        was_live=True,
        duration_seconds=120.0,
        published_at=datetime(2026, 3, 28, 1, 0, tzinfo=timezone.utc),
        effective_at=datetime(2026, 3, 28, 1, 0, tzinfo=timezone.utc),
        language="en",
    )
    clip_rec = ClipCandidateRecord(
        clip_id="clip_drive_01",
        filename="clip_drive_01.mp4",
        channel_name="IShowSpeed",
        channel_id="UC1",
        video_id="vid_01",
        composite_score=0.92,
        duration_seconds=30.0,
        drive_file_id=mp4_df.id,
        drive_metadata_file_id=meta_df.id,
    )
    sel_res = SelectionResult(
        selected=[RankedClip(rank=1, clip=clip_rec)],
        remaining=[],
        total_candidates=1,
        channels_in_pool=["IShowSpeed"],
        channels_selected=["IShowSpeed"],
        generated_at="2026-03-28T06:00:00+00:00",
    )
    edited_out = tmp_path / "cclips" / "clip_drive_01_edited.mp4"
    edited_meta = tmp_path / "cclips" / "clip_drive_01_edited.json"
    edited_out.parent.mkdir(parents=True, exist_ok=True)
    edited_out.write_bytes(b"edited")
    edited_meta.write_text("{}", encoding="utf-8")

    seen_edit_meta: dict[str, object] = {}

    def _fake_drive_edit(*, metadata_path: Path | None = None, **_kwargs: object) -> EditedClipResult:
        seen_edit_meta["path"] = metadata_path
        seen_edit_meta["existed_during_call"] = bool(metadata_path and metadata_path.is_file())
        seen_edit_meta["content"] = (
            json.loads(metadata_path.read_text(encoding="utf-8"))
            if metadata_path and metadata_path.is_file()
            else None
        )
        return EditedClipResult(
            clip_id="clip_drive_01",
            source_clip_path=raw_mp4,
            output_path=edited_out,
            metadata_path=edited_meta,
            channel_name="IShowSpeed",
            hook_title="Crazy Drive Clip",
            width=1080,
            height=1920,
            duration_seconds=30.0,
            facecam_detected=False,
            facecam_layout="none",
            subtitle_font="Montserrat Captions",
            subtitle_animation="karaoke_color_fill",
            subtitle_filter="thick_outer_stroke",
            word_count=10,
            end_card_applied=False,
            drive_video_file_id="cclip_vid_id",
        )

    with (
        patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader),
        patch("clipforge.scheduler.manager.scan_channels_sequentially", return_value=[fake_video]),
        patch("clipforge.scheduler.manager.download_video", return_value=vid_file),
        patch("clipforge.scheduler.manager.split_into_chunks", return_value=type("C", (), {"chunks": [vid_file]})()),
        patch("clipforge.scheduler.manager.get_video_duration", return_value=120.0),
        patch("clipforge.scheduler.manager.extract_best_moments", return_value=[]),
        patch("clipforge.scheduler.manager.select_top_clips_from_drive", return_value=sel_res),
        patch("clipforge.scheduler.manager.edit_clip", side_effect=_fake_drive_edit),
    ):
        report = run_edit_window(
            cfg=cfg,
            force_window=True,
            upload_drive=True,
            dry_run=False,
            drive_client=client,
            now=datetime(2026, 3, 28, 6, 0, tzinfo=timezone.utc),
        )

    assert report["executed"] is True
    assert report["edited_clip_ids"] == ["clip_drive_01"]
    assert seen_edit_meta["path"] is not None
    assert seen_edit_meta["existed_during_call"] is True
    assert seen_edit_meta["content"]["hook_title"] == "Crazy Drive Clip"  # type: ignore[index]


def test_single_slot_failed_upload_does_not_move_overflow_to_pclips(tmp_path: Path) -> None:
    """BUG-05 regression: failed single-slot upload must NOT prematurely move Cclips/ overflow to Pclips/."""
    from clipforge.scheduler.manager import SchedulerState
    from clipforge.uploader.models import PlatformUploadResult

    cfg_path = tmp_path / "config.json"
    cclips = tmp_path / "cclips"
    pclips = tmp_path / "pclips"
    state_file = tmp_path / "scheduler_state.json"
    cfg_path.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "editor": {"output_dir": str(cclips)},
                "schedule": {
                    "upload_start_time": "07:00",
                    "daily_upload_cap": 2,
                    "platforms": ["youtube"],
                    "state_file": str(state_file),
                },
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(config_path=cfg_path)
    now = datetime(2026, 3, 28, 8, 0, tzinfo=timezone.utc)
    _write_dummy_clip(cclips, "fresh_a", created_at=now - timedelta(hours=2))
    _write_dummy_clip(cclips, "fresh_b", created_at=now - timedelta(hours=1))

    # 1 upload already happened today -> remaining capacity is 1 -> scheduled=[fresh_a], overflow=[fresh_b]
    state = SchedulerState(state_file)
    state.record_upload(
        day_str="2026-03-28",
        clip_id="prior_clip",
        source_folder="Cclips",
        platforms=("youtube",),
        dry_run=False,
    )

    failed_res = PlatformUploadResult(
        platform="youtube",
        clip_id="fresh_a",
        success=False,
        dry_run=False,
        status="failed",
        error="Simulated upload error",
    )
    with patch("clipforge.scheduler.manager.upload_to_platforms", return_value=[failed_res]):
        slot_rep = run_next_upload_slot(
            cfg=cfg,
            source="local",
            local_cclips_dir=cclips,
            local_pclips_dir=pclips,
            platforms=["youtube"],
            force_window=True,
            dry_run=False,
            now=now,
        )

    assert slot_rep.executed is True
    assert slot_rep.overflow_moved_count == 0
    assert (cclips / "fresh_b_edited.mp4").is_file()
    assert not (pclips / "fresh_b_edited.mp4").exists()


def test_check_backlog_exits_nonzero_on_unconfigured_live_alert_and_missing_youtube_creds_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """BUG-10 & BUG-11 regressions: check-backlog exit code + structured YouTube missing_credentials JSON."""
    monkeypatch.delenv("GMAIL_ALERT_EMAIL", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)
    monkeypatch.delenv("GMAIL_ALERT_TO", raising=False)

    pclips = tmp_path / "pclips"
    clip_path = _write_dummy_clip(
        pclips,
        "aged_01",
        created_at=datetime.now(timezone.utc) - timedelta(days=10),
        queued_at=datetime.now(timezone.utc) - timedelta(days=10),
    )
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "editor": {"output_dir": str(tmp_path / "cclips")},
                "schedule": {"backlog_alert_days": 7, "platforms": ["youtube"]},
            }
        ),
        encoding="utf-8",
    )

    # Dry-run stays exit 0 even unconfigured
    rc_dry = cli_main(
        ["--config", str(cfg_path), "check-backlog", "--source", "local", "--pclips-dir", str(pclips), "--dry-run"]
    )
    assert rc_dry == 0
    capsys.readouterr()

    # Live run with aged backlog and missing Gmail creds returns non-zero
    rc_live = cli_main(
        ["--config", str(cfg_path), "check-backlog", "--source", "local", "--pclips-dir", str(pclips)]
    )
    assert rc_live == 1
    out_backlog = json.loads(capsys.readouterr().out)
    assert out_backlog["aged_count"] == 1
    assert out_backlog["alert_result"]["status"] == "unconfigured"

    # BUG-11: upload-clip --platform youtube with missing credentials returns structured JSON
    monkeypatch.setenv("YOUTUBE_CLIENT_SECRETS_FILE", str(tmp_path / "nonexistent_secrets.json"))
    monkeypatch.setenv("YOUTUBE_TOKEN_FILE", str(tmp_path / "nonexistent_token.json"))
    rc_yt = cli_main(
        ["--config", str(cfg_path), "upload-clip", str(clip_path), "--platform", "youtube"]
    )
    assert rc_yt == 1
    yt_out = json.loads(capsys.readouterr().out)
    assert isinstance(yt_out, list) and len(yt_out) == 1
    assert yt_out[0]["platform"] == "youtube"
    assert yt_out[0]["success"] is False
    assert yt_out[0]["status"] == "missing_credentials"


def test_ny_workflow_crons_config_parity_and_upstream_sync_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify NY (EST -> UTC) workflow crons, 17:00 NY edit window, and sync-from-upstream config.json safety."""
    import yaml

    root = Path(__file__).resolve().parent.parent
    wf_dir = root / ".github" / "workflows"

    expected_crons = {
        "edit-pipeline.yml": ["0 22 * * *"],
        "upload-scheduler.yml": ["0,10,20,30,40,50 12 * * *"],
        "backlog-alert.yml": ["0 1 * * *"],
        "analytics-sync.yml": ["0 2 * * *"],
        "sync-from-upstream.yml": ["0 5 * * *"],
    }
    for wf_name, crons in expected_crons.items():
        doc = yaml.safe_load((wf_dir / wf_name).read_text(encoding="utf-8"))
        # PyYAML parses `on:` as boolean True
        on_section = doc.get("on") if "on" in doc else doc.get(True)
        sched = on_section["schedule"]
        assert [item["cron"] for item in sched] == crons, f"Unexpected cron in {wf_name}"

    # sync-from-upstream.yml must never rsync/overwrite config.json directly
    sync_raw = (wf_dir / "sync-from-upstream.yml").read_text(encoding="utf-8")
    assert "merge_config_defaults.py" in sync_raw
    assert 'rsync -a "$TMP_DIR/upstream/config.json"' not in sync_raw

    # Validate AppConfig default NY schedule without pinning user-editable live config.json choices
    from clipforge.config import ScheduleConfig
    default_sched = ScheduleConfig()
    assert default_sched.edit_start_time == "17:00"
    assert default_sched.upload_start_time == "07:00"
    assert default_sched.timezone == "America/New_York"

    # Smoke-test live config.json loads cleanly with valid types & bounds
    live_cfg = load_config(root / "config.json")
    assert live_cfg.editor is not None
    assert 0.0 <= live_cfg.editor.branding.watermark_bg_opacity <= 1.0
    assert 0.0 <= live_cfg.editor.facecam.creator_tag_bg_opacity <= 1.0

    # At 22:00 UTC (17:00 EST), run_edit_window passes the 17:00 NY window check (does NOT skip)
    cfg = replace(live_cfg, schedule=default_sched)
    monkeypatch.setattr(
        "clipforge.scheduler.manager.scan_channels_sequentially",
        lambda **_kw: [],
    )
    res_on_time = run_edit_window(
        cfg,
        now=datetime(2026, 12, 6, 22, 0, tzinfo=timezone.utc),
        force_window=False,
        upload_drive=False,
        dry_run=True,
    )
    assert res_on_time["executed"] is True


def test_customized_web_studio_config_loads_cleanly(tmp_path: Path) -> None:
    """Heavily customized Web Studio config.json exports parse cleanly via load_config()."""
    custom_cfg = {
        "brand_name": "MyCustomClips",
        "channels": [
            {
                "name": "CustomCreator",
                "channel_id": "UC1234567890123456789012",
                "handle": "@CustomCreator",
                "enabled": True,
            }
        ],
        "editor": {
            "target_width": 1080,
            "target_height": 1920,
            "fps": 60,
            "video_crf": 20,
            "video_preset": "medium",
            "audio_bitrate": "256k",
            "facecam": {
                "enabled": True,
                "layout": "top_half",
                "radius": 18,
                "size_ratio": 0.34,
                "split_ratio": 0.45,
                "position": "top_left",
                "creator_tag_enabled": True,
                "creator_tag_position": "custom",
                "creator_tag_x": 0.5,
                "creator_tag_y": 0.42,
                "creator_tag_bg_opacity": 0.55,
            },
            "subtitles": {
                "enabled": True,
                "font": "Cinzel",
                "size": 62,
                "position": "custom",
                "x_percent": 50.0,
                "y_percent": 78.0,
                "weight": "bold",
                "animation": "active_word_pop",
                "filter": "thick_outer_stroke",
                "max_words_per_line": 3,
                "primary_color": "#FFFFFF",
                "highlight_color": "#00FFAA",
                "profanity_filter_enabled": True,
                "profanity_filter_mode": "mask",
                "custom_blocked_words": ["spamword"],
            },
            "branding": {
                "enabled": True,
                "brand_text": "MyCustomClips",
                "watermark_position": "bottom_right",
                "watermark_opacity": 0.85,
                "watermark_bg_opacity": 0.45,
                "end_card_enabled": False,
                "end_card_seconds": 0.0,
            },
        },
        "schedule": {
            "edit_start_time": "17:00",
            "upload_start_time": "07:00",
            "upload_interval_minutes": 15,
            "daily_upload_cap": 4,
            "backlog_alert_days": 5,
            "timezone": "America/New_York",
            "platforms": ["youtube", "instagram"],
        },
    }
    cfg_path = tmp_path / "custom_studio_config.json"
    cfg_path.write_text(json.dumps(custom_cfg), encoding="utf-8")

    loaded = load_config(cfg_path)
    assert loaded.brand_name == "MyCustomClips"
    assert len(loaded.channels) == 1
    assert loaded.editor is not None
    assert loaded.editor.video_crf == 20
    assert loaded.editor.video_preset == "medium"
    assert loaded.editor.facecam.layout == "top_half"
    assert loaded.editor.facecam.creator_tag_position == "custom"
    assert loaded.editor.facecam.creator_tag_bg_opacity == pytest.approx(0.55)
    assert loaded.editor.subtitles.font == "Cinzel"
    assert loaded.editor.subtitles.size == 62
    assert loaded.editor.branding.watermark_bg_opacity == pytest.approx(0.45)
    assert loaded.schedule.daily_upload_cap == 4
