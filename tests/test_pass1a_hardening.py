"""Pass 1A Security, Reliability & Workflow Hardening Regression Tests."""

from __future__ import annotations

import json
import os
import ssl
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests
import yaml

from clipforge.ai.client import LLMError, UniversalLLMClient
from clipforge.ai.providers import AIConfig
from clipforge.analytics.aggregator import collect_analytics_snapshot
from clipforge.analytics.custom_api import fetch_custom_platform_analytics
from clipforge.analytics.server import build_analytics_handler
from clipforge.campaigns.discovery import discover_campaigns
from clipforge.campaigns.models import CampaignsConfig
from clipforge.cli import main as cli_main
from clipforge.config import (
    CustomPlatformAnalyticsConfig,
    CustomPlatformConfig,
    CustomPlatformUploadConfig,
    DirectUploadConfig,
    DriveConfig,
    FacecamConfig,
    GmailAlertConfig,
    UploaderConfig,
    load_config,
)
from clipforge.editor.facecam import (
    FacecamDetectionResult,
    FacecamRegion,
    _build_full_bleed_crop_filter,
    build_facecam_filter_graph,
)
from clipforge.editor.subtitles import escape_ffmpeg_filter_path
from clipforge.healer.agent import _git_revert_tracked, run_verification_gate
from clipforge.healer.log_parser import scrub_log_text
from clipforge.healer.patcher import ProtectedPathError, validate_patch_path
from clipforge.scanner.chunker import split_into_chunks
from clipforge.scanner.youtube_scanner import fetch_channel_rss
from clipforge.scheduler.alerts import send_gmail_alert
from clipforge.scheduler.manager import DailyRunReport, SlotExecutionReport
from clipforge.storage.gdrive import DriveFile, GoogleDriveClient
from clipforge.uploader.custom_api import upload_to_custom_platform
from clipforge.uploader.direct_upload import run_direct_upload
from clipforge.uploader.facebook import upload_to_facebook_reels
from clipforge.uploader.models import PlatformUploadResult, UploadMetadata
from clipforge.uploader.youtube import upload_to_youtube_shorts


def test_patcher_does_not_import_scripts_and_blocks_canonical_and_symlink_escapes(tmp_path: Path) -> None:
    """Patcher must not require scripts.secret_scan and must reject dot/slash/symlink escapes."""
    code = (
        "import sys; sys.modules['scripts'] = None; sys.modules['scripts.secret_scan'] = None; "
        "import clipforge.healer.patcher as p; assert len(p.SECRET_RULES) >= 10"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr

    (tmp_path / "clipforge").mkdir()
    (tmp_path / "clipforge" / "security.py").write_text("# sec\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "ok.py").write_text("# ok\n", encoding="utf-8")

    for bad_path in (
        "clipforge/./security.py",
        "clipforge//security.py",
        "clipforge/./healer/agent.py",
        "../outside.py",
    ):
        with pytest.raises(ProtectedPathError):
            validate_patch_path(bad_path, tmp_path)

    alias = tmp_path / "tests" / "alias.py"
    try:
        os.symlink(tmp_path / "clipforge" / "security.py", alias)
    except (OSError, NotImplementedError):
        pass
    else:
        with pytest.raises(ProtectedPathError):
            validate_patch_path("tests/alias.py", tmp_path)


def test_nameerror_fixes_in_aggregator_cli_and_youtube_scanner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression checks for NameError fixes in aggregator.py, cli.py, and youtube_scanner.py."""
    cfg = load_config(Path("config.json"))
    cfg_with_fb = load_config(Path("config.json"))
    from dataclasses import replace

    fb_tok = "EAA" + "fakeFBToken1234567890"
    cfg_with_fb = replace(
        cfg_with_fb,
        uploader=UploaderConfig(facebook_access_token=fb_tok, facebook_page_id="123"),
    )

    # 1. Fetch crash + malformed normalization payload both isolate to sync_error cleanly
    with patch("clipforge.analytics.aggregator.fetch_facebook_analytics", side_effect=RuntimeError("boom")):
        snap = collect_analytics_snapshot(cfg_with_fb, dry_run=False)
        assert snap["connected_sources"]["facebook"]["status"] == "sync_error"

    with patch(
        "clipforge.analytics.aggregator.fetch_facebook_analytics",
        return_value=(
            MagicMock(connected=True, status="live", to_dict=lambda: {"connected": True, "status": "live"}),
            {"page_summary": ["malformed_non_dict"]},
        ),
    ):
        snap2 = collect_analytics_snapshot(cfg_with_fb, dry_run=False)
        assert snap2["connected_sources"]["facebook"]["status"] == "sync_error"

    # 2. cli analytics sync --save-drive failure logs cleanly without NameError
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"brand_name": "ClipForge", "channels": []}), encoding="utf-8")
    out_snap = tmp_path / "snap.json"
    with patch("clipforge.cli.GoogleDriveClient.from_config", side_effect=RuntimeError("no creds")):
        rc = cli_main(
            [
                "--config",
                str(cfg_path),
                "analytics",
                "sync",
                "--dry-run",
                "--save-drive",
                "--output",
                str(out_snap),
            ]
        )
    assert rc == 0
    assert out_snap.is_file()

    # 3. youtube_scanner retries transient RequestException using time.sleep without NameError
    rss_ok = MagicMock()
    rss_ok.raise_for_status.return_value = None
    rss_ok.text = '<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>'
    with (
        patch("clipforge.scanner.youtube_scanner.requests.get", side_effect=[requests.Timeout("t"), rss_ok]) as mget,
        patch("clipforge.scanner.youtube_scanner.time.sleep") as msleep,
    ):
        entries = fetch_channel_rss("UC1234567890123456789012", max_attempts=2, retry_backoff_seconds=0.1)
    assert entries == []
    assert mget.call_count == 2
    assert msleep.called


def test_gmail_alert_passes_verifying_ssl_context() -> None:
    captured: dict[str, object] = {}

    class _FakeSMTP:
        def __init__(self, host: str, port: int, *, timeout: int, context: ssl.SSLContext) -> None:
            captured["context"] = context

        def __enter__(self) -> "_FakeSMTP":
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def login(self, *_a: object) -> None:
            return None

        def send_message(self, *_a: object) -> None:
            return None

    res = send_gmail_alert(
        GmailAlertConfig(email="bot@example.com", app_password="app-pw-value"),
        "alert",
        aged_count=1,
        smtp_factory=_FakeSMTP,
    )
    assert res.sent is True
    ctx = captured["context"]
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True


def test_https_enforcement_redirect_blocking_and_provider_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. ai/providers.py must never pair GEMINI_API_KEY with a custom cfg.base_url when provider=='auto'
    gem_key = "AIza" + "FakeGeminiKey123456789012345"
    ext_key = "sk-" + "test-key-12345"
    monkeypatch.setenv("GEMINI_API_KEY", gem_key)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    targets = AIConfig(provider="auto", base_url="https://attacker.example/v1").resolve_targets()
    assert all("attacker.example" not in t.base_url for t in targets)

    # 2. ai/client.py rejects external HTTP with key, allows loopback HTTP, rejects 302 redirects
    ext_client = UniversalLLMClient(
        AIConfig(provider="custom", base_url="http://api.insecure.example/v1", api_key=ext_key),
        max_retries=0,
    )
    with pytest.raises(LLMError):
        ext_client.chat_text(system_prompt="s", user_prompt="u")

    redirect_resp = MagicMock(status_code=302)
    redir_client = UniversalLLMClient(
        AIConfig(provider="gemini", api_key=gem_key),
        max_retries=0,
        http_post=lambda url, **kw: redirect_resp,
    )
    with pytest.raises(LLMError):
        redir_client.chat_text(system_prompt="s", user_prompt="u")

    # 3. custom_api (uploader + analytics) reject HTTP, reject 3xx, and never echo raw secret env_var
    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"mp4")
    meta = UploadMetadata(clip_id="c1", title="T", description="D")
    bad_tok = "sk-" + "raw-secret-leaked-in-config-999"

    bad_env_plat = CustomPlatformConfig(
        id="c1",
        name="C1",
        enabled=True,
        upload=CustomPlatformUploadConfig(
            enabled=True,
            endpoint_url="https://api.example.com/up",
            auth_type="bearer",
            api_key_env_var=bad_tok,
        ),
        analytics=CustomPlatformAnalyticsConfig(
            enabled=True,
            endpoint_url="https://api.example.com/an",
            auth_type="bearer",
            api_key_env_var=bad_tok,
        ),
    )
    up_bad = upload_to_custom_platform(clip, meta, bad_env_plat, dry_run=False)
    assert up_bad.status == "invalid_env_var" and bad_tok not in (up_bad.error or "")
    an_bad, _ = fetch_custom_platform_analytics(bad_env_plat, dry_run=False)
    assert an_bad.status == "invalid_env_var" and bad_tok not in (an_bad.error or "")

    monkeypatch.setenv("CUSTOM_KEY_OK", "real-secret-token")
    http_plat = CustomPlatformConfig(
        id="c2",
        name="C2",
        enabled=True,
        upload=CustomPlatformUploadConfig(
            enabled=True,
            endpoint_url="http://api.example.com/up",
            auth_type="header",
            api_key_env_var="CUSTOM_KEY_OK",
        ),
        analytics=CustomPlatformAnalyticsConfig(
            enabled=True,
            endpoint_url="https://api.example.com/an",
            auth_type="header",
            api_key_env_var="CUSTOM_KEY_OK",
        ),
    )
    up_http = upload_to_custom_platform(clip, meta, http_plat, dry_run=False)
    assert up_http.success is False and "HTTPS" in (up_http.error or "")

    sess_307 = MagicMock()
    sess_307.request.return_value = MagicMock(status_code=307)
    an_307, _ = fetch_custom_platform_analytics(http_plat, http_session=sess_307, dry_run=False)
    assert an_307.connected is False and an_307.status == "sync_error"

    # 4. Facebook rejects non-HTTPS upload_url and requires strict finish success is True
    fb_test_tok = "EAA" + "fakeFB1234567890"
    fb_sess = MagicMock()
    fb_sess.post.return_value = MagicMock(
        raise_for_status=lambda: None,
        json=lambda: {"video_id": "v1", "upload_url": "http://rupload.facebook.com/v1"},
    )
    fb_http_res = upload_to_facebook_reels(
        clip,
        meta,
        UploaderConfig(facebook_access_token=fb_test_tok, facebook_page_id="p1"),
        session=fb_sess,
        dry_run=False,
    )
    assert fb_http_res.success is False

    fb_finish_sess = MagicMock()
    fb_finish_sess.post.side_effect = [
        MagicMock(raise_for_status=lambda: None, json=lambda: {"video_id": "v1", "upload_url": "https://rupload.facebook.com/v1"}),
        MagicMock(raise_for_status=lambda: None, json=lambda: {}),
        MagicMock(raise_for_status=lambda: None, json=lambda: {"success": "false"}),
    ]
    fb_false_res = upload_to_facebook_reels(
        clip,
        meta,
        UploaderConfig(facebook_access_token=fb_test_tok, facebook_page_id="p1"),
        session=fb_finish_sess,
        dry_run=False,
    )
    assert fb_false_res.success is False and fb_false_res.status == "api_error"

    # 5. Discovery rejects http:// feed when bearer token is present, and isolates invalid min_seconds
    monkeypatch.setenv("DISC_TOKEN", "bearer-xyz")
    with pytest.raises(ValueError, match="HTTPS"):
        discover_campaigns(
            CampaignsConfig(
                enabled=True,
                discovery_feed_url="http://feeds.example.com/c.json",
                discovery_api_key_env_var="DISC_TOKEN",
            )
        )
    mixed_feed = tmp_path / "mixed.json"
    mixed_feed.write_text(
        json.dumps(
            [
                {"id": "bad", "title": "Bad", "min_seconds": "N/A", "cpm_usd": 5, "budget_remaining_usd": 1000},
                {"id": "good", "title": "Good", "cpm_usd": 5, "budget_remaining_usd": 1000, "platforms": ["youtube"]},
            ]
        ),
        encoding="utf-8",
    )
    good_camps = discover_campaigns(CampaignsConfig(enabled=True, discovery_feed_url=str(mixed_feed)))
    assert [c.id for c in good_camps] == ["good"]


def test_analytics_server_blocks_csrf_origin_and_text_plain(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(json.dumps({"brand_name": "ClipForge", "channels": []}), encoding="utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", 0), build_analytics_handler(cfg_file))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        req_bad_origin = urllib.request.Request(
            f"{base}/api/campaigns/submissions/status",
            data=b'{"submission_id":"x","status":"submitted"}',
            method="POST",
            headers={"Origin": "https://evil.example", "Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as e1:
            urllib.request.urlopen(req_bad_origin, timeout=5)
        assert e1.value.code == 403

        req_text_plain = urllib.request.Request(
            f"{base}/api/campaigns/submissions/status",
            data=b'{"submission_id":"x","status":"submitted"}',
            method="POST",
            headers={"Content-Type": "text/plain"},
        )
        with pytest.raises(urllib.error.HTTPError) as e2:
            urllib.request.urlopen(req_text_plain, timeout=5)
        assert e2.value.code == 415
    finally:
        server.shutdown()
        server.server_close()


def test_healer_log_scrubbing_evacuation_and_rollback(tmp_path: Path) -> None:
    scrubbed = scrub_log_text('{"access_token": "custom_unprefixed_secret_val", "password": "pw1"}')
    assert "custom_unprefixed_secret_val" not in scrubbed
    assert "pw1" not in scrubbed

    (tmp_path / "credentials.json").write_text('{"installed":{}}', encoding="utf-8")
    (tmp_path / "token.json").write_text('{"refresh_token":"r"}', encoding="utf-8")
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")

    seen_creds_during_run: list[bool] = []

    def _fake_runner(cmd, **kw):
        seen_creds_during_run.append((tmp_path / "credentials.json").exists() or (tmp_path / "token.json").exists())
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    ver = run_verification_gate(tmp_path, ["mod.py"], command_runner=_fake_runner)
    assert ver.passed is True
    assert seen_creds_during_run and not any(seen_creds_during_run)
    assert (tmp_path / "credentials.json").is_file()
    assert (tmp_path / "token.json").is_file()

    # TimeoutExpired inside gate returns failed VerificationResult cleanly
    def _timeout_runner(*_a, **_kw):
        raise subprocess.TimeoutExpired(cmd="pytest", timeout=1)

    ver_to = run_verification_gate(tmp_path, ["mod.py"], command_runner=_timeout_runner)
    assert ver_to.passed is False

    # _git_revert_tracked preserves pre-patch backup instead of clobbering with git checkout
    from clipforge.healer.patcher import PatchResult

    (tmp_path / "mod.py").write_text("x = 2\n", encoding="utf-8")
    pr = PatchResult(
        diagnosis="d",
        modified_files=["mod.py"],
        files_changed=1,
        changed_lines=2,
        touches_workflows=False,
        backups={"mod.py": "x = 1  # pre-patch unstaged edit\n"},
    )
    _git_revert_tracked(tmp_path, ["mod.py"], pr)
    assert (tmp_path / "mod.py").read_text(encoding="utf-8") == "x = 1  # pre-patch unstaged edit\n"


def test_facecam_mask_alphaextract_crop_commas_and_subtitle_apostrophe(tmp_path: Path) -> None:
    crop = _build_full_bleed_crop_filter("[0:v]", "[v]", 1080, 1920, subject_hint_x=0.5)
    assert r"max(0\,min(iw-ow\,round(" in crop

    det = FacecamDetectionResult(
        found=True,
        region=FacecamRegion(x=10, y=10, width=200, height=200, confidence=0.9, frame_hits=5, total_sampled=5),
        source_width=1280,
        source_height=720,
        detector_backend="test",
        reason="ok",
    )
    chains, _, _, _ = build_facecam_filter_graph(
        1280, 720, 1080, 1920, FacecamConfig(layout="round"), det, tmp_path
    )
    joined = "\n".join(chains)
    assert "format=rgba,alphaextract" in joined
    assert "format=gray" not in joined

    escaped = escape_ffmpeg_filter_path(tmp_path / "O'Brien" / "subs.ass")
    assert r"'\''" in escaped


def test_youtube_permission_error_and_cli_nonzero_exits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"mp4")
    meta = UploadMetadata(clip_id="c1", title="T", description="D")
    with patch("clipforge.uploader.youtube.build_youtube_service", side_effect=PermissionError("denied")):
        res = upload_to_youtube_shorts(clip, meta, UploaderConfig(), dry_run=False)
    assert res.success is False and res.status == "failed"

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"brand_name": "ClipForge", "channels": []}), encoding="utf-8")

    fail_slot = SlotExecutionReport(executed=True, reason="all_platforms_failed", plan_date="2026-12-28")
    fail_day = DailyRunReport(plan=MagicMock(to_dict=lambda: {}), slot_reports=[fail_slot], overflow_moved_count=0, alert_result=None)
    monkeypatch.setattr("clipforge.cli.run_next_upload_slot", lambda **kw: fail_slot)
    monkeypatch.setattr("clipforge.cli.run_daily_upload_batch", lambda **kw: fail_day)
    monkeypatch.setattr("clipforge.cli.run_stage1_ingest", lambda **kw: {"upload_failures": [{"clip_id": "c1"}]})
    monkeypatch.setattr("clipforge.cli.stage2_worker", lambda **kw: {"failed_clips": [{"clip_id": "c1"}]})

    assert cli_main(["--config", str(cfg_path), "schedule-slot", "--source", "local"]) == 1
    assert cli_main(["--config", str(cfg_path), "schedule-day", "--source", "local"]) == 1
    assert cli_main(["--config", str(cfg_path), "stage1-ingest", "--local-only"]) == 1
    assert cli_main(["--config", str(cfg_path), "stage2-worker", "--run-id", "r1", "--worker-index", "0"]) == 1


def test_direct_upload_read_error_failsafe_and_disabled_platform(tmp_path: Path) -> None:
    cfg = load_config(Path("config.json"))
    from dataclasses import replace

    disabled_plat = CustomPlatformConfig(
        id="disabled_plat",
        name="Disabled",
        enabled=True,
        upload=CustomPlatformUploadConfig(enabled=False, endpoint_url="https://api.example.com/u"),
    )
    cfg = replace(
        cfg,
        drive=replace(cfg.drive, state_folder_name="_clipforge_state"),
        direct_upload=DirectUploadConfig(enabled=True, drive_folder="CVideo", delete_after_upload=True),
        custom_platforms=(disabled_plat,),
    )

    fake_client = MagicMock()
    fake_client.ensure_folder.return_value = "folder_cvideo"
    fake_client.list_files.return_value = [
        DriveFile(id="vid1", name="clip.mp4", mime_type="video/mp4", size=100, md5_checksum="abc")
    ]

    # 1. History read failure aborts without touching Drive files
    with patch("clipforge.storage.state_store.DriveStateStore.pull_json", side_effect=RuntimeError("network down")):
        rep_err = run_direct_upload(cfg, drive_client=fake_client, dry_run=False)
    assert rep_err.executed is False
    assert not fake_client.delete_clip_pair.called

    # 2. Explicitly targeted disabled custom platform is NOT marked completed or deleted
    with (
        patch("clipforge.storage.state_store.DriveStateStore.pull_json", return_value={"records": []}),
        patch("clipforge.storage.state_store.DriveStateStore.push_json"),
    ):
        rep_dis = run_direct_upload(
            cfg,
            drive_client=fake_client,
            platforms_override=["disabled_plat"],
            dry_run=False,
        )
    assert rep_dis.uploaded_count == 0
    assert rep_dis.deleted_count == 0
    assert not fake_client.delete_clip_pair.called


def test_chunker_does_not_reuse_partial_chunks_without_manifest(tmp_path: Path) -> None:
    vid = tmp_path / "long.mp4"
    vid.write_bytes(b"source-video-bytes")
    chunks_dir = tmp_path / "chunks"
    stale_dir = chunks_dir / "long"
    stale_dir.mkdir(parents=True)
    (stale_dir / "long_part000.mp4").write_bytes(b"partial-chunk")

    with (
        patch("clipforge.scanner.chunker.get_video_duration", return_value=7200.0),
        patch(
            "clipforge.scanner.chunker.subprocess.run",
            return_value=SimpleNamespace(returncode=1, stderr="ffmpeg crash"),
        ) as mrun,
    ):
        with pytest.raises(RuntimeError, match="ffmpeg chunking failed"):
            split_into_chunks(vid, chunks_dir, chunk_duration_seconds=3600, overwrite=False)
    assert mrun.called
    assert not (stale_dir / "long_part000.mp4").exists()


def test_pass1a_workflow_hardening_guards() -> None:
    wf_dir = Path(".github/workflows")
    for name in ("analytics-sync.yml", "sync-from-upstream.yml"):
        doc = yaml.safe_load((wf_dir / name).read_text(encoding="utf-8"))
        for job in doc["jobs"].values():
            cond = str(job.get("if") or "")
            assert "workflow_dispatch" not in cond
            assert "github.event.repository.private == true" in cond

    fix_doc = yaml.safe_load((wf_dir / "clipforge-fix.yml").read_text(encoding="utf-8"))
    assert fix_doc["concurrency"]["group"] == "clipforge-fix"
    fix_if = str(fix_doc["jobs"]["clipforge-fix"]["if"])
    assert fix_if.startswith("github.event.repository.private == true &&")

    notify_doc = yaml.safe_load((wf_dir / "notify-private-sync.yml").read_text(encoding="utf-8"))
    assert notify_doc["concurrency"]["cancel-in-progress"] is False
    manual_doc = yaml.safe_load((wf_dir / "manual-clip.yml").read_text(encoding="utf-8"))
    assert "${{" not in manual_doc["concurrency"]["group"]

    for name in ("ci.yml", "deploy-landing.yml", "clipforge-fix.yml"):
        doc = yaml.safe_load((wf_dir / name).read_text(encoding="utf-8"))
        for job in doc["jobs"].values():
            for step in job.get("steps") or []:
                if str(step.get("uses") or "").startswith("actions/checkout@"):
                    assert (step.get("with") or {}).get("persist-credentials") is False
