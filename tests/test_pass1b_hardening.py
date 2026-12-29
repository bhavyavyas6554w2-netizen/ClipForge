"""Pass 1B Hardening Regression Tests (Deploy, CodeQL, Quota, Policy Judge, Direct Upload, CLI, Workflows)."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

from clipforge.campaigns.models import CampaignBrief
from clipforge.campaigns.policy_judge import evaluate_clip_compliance
from clipforge.cli import main as cli_main
from clipforge.config import (
    DirectUploadConfig,
    DriveConfig,
    ScheduleConfig,
    StorageConfig,
    load_config,
)
from clipforge.healer.seeded_playbooks import match_non_ai_solvable_rule
from clipforge.scanner.dedup import is_duplicate_clip
from clipforge.scanner.ingestion import IngestionStateStore
from clipforge.scheduler.manager import SchedulerState
from clipforge.scheduler.pipeline_stages import stage2_finalize, stage2_worker
from clipforge.storage.gdrive import DriveFile
from clipforge.storage.quota import StorageQuotaGuard
from clipforge.uploader.direct_upload import resolve_direct_upload_metadata, run_direct_upload
from scripts.secret_scan import scan_repository


def test_secret_scan_never_outputs_raw_or_partial_secret_chars(tmp_path: Path) -> None:
    tok = "AIza" + "FakeSecretPayload1234567890"
    (tmp_path / "leak.py").write_text(f'KEY = "{tok}"\n', encoding="utf-8")
    findings = scan_repository(tmp_path)
    assert len(findings) == 1
    assert "Google API Key" in findings[0]
    assert "<redacted count=" in findings[0]
    assert "FakeSecretPayload" not in findings[0]
    assert "AIza" not in findings[0]


def test_storage_quota_fail_safe_and_aclips_folder_id() -> None:
    fake_client = MagicMock()
    fake_client.config = DriveConfig(
        credentials_file=Path("c.json"),
        token_file=Path("t.json"),
        aclips_folder_id="aclips_direct_id_99",
    )
    fake_client.get_storage_quota.side_effect = RuntimeError("quota api down")
    fake_client.list_files.return_value = []

    ev = StorageQuotaGuard(StorageConfig()).inspect_drive(fake_client, include_aclips=True)
    assert ev.is_unlimited is False
    assert ev.can_ingest_more is False
    assert ev.pause_reason == "drive_quota_unavailable"
    fake_client.list_files.assert_called_once_with("aclips_direct_id_99")
    assert not fake_client.find_folder.called


def test_dedup_nan_and_ingestion_malformed_entry(tmp_path: Path) -> None:
    assert is_duplicate_clip("v1", math.nan, 10.0, [{"video_id": "v1", "start_sec": 0, "end_sec": 20}]) is False
    assert is_duplicate_clip("v1", 0.0, math.inf, [{"video_id": "v1", "start_sec": 0, "end_sec": 20}]) is False

    ing_file = tmp_path / "ingestion.json"
    ing_file.write_text(
        json.dumps(
            {
                "version": 1,
                "videos": {
                    "bad": {"video_id": "bad", "next_start_sec": "not-a-float"},
                    "good": {"video_id": "good", "url": "https://youtu.be/abc", "status": "pending"},
                },
            }
        ),
        encoding="utf-8",
    )
    store = IngestionStateStore(ing_file)
    assert "bad" not in store.videos
    assert "good" in store.videos


def test_policy_judge_nan_duration_and_strict_bool_passed(tmp_path: Path) -> None:
    cfg = load_config(Path("config.json"))
    test_ai = replace(
        cfg.ai,
        provider="custom",
        base_url="https://api.example.com/v1",
        api_key="sk-" + "test-policy-key-1234",
    )
    camp = CampaignBrief(
        id="c1",
        name="Test Camp",
        marketplace="whop",
        min_seconds=15,
        max_seconds=60,
        brief_text="funny gameplay clip",
        allowed_platforms=("youtube",),
    )
    # NaN duration must not crash formatting or bypass bounds
    fake_resp = MagicMock(
        parsed_json={"score": 95, "passed": "false", "violations": [], "reason": "ok"}
    )
    with patch("clipforge.campaigns.policy_judge.UniversalLLMClient") as mcli:
        mcli.return_value.chat_json.return_value = fake_resp
        verdict = evaluate_clip_compliance(
            {"title": "Good clip", "duration_seconds": math.nan},
            "great funny gameplay clip",
            camp,
            ai_cfg=test_ai,
        )
    assert verdict["passed"] is False


def test_seeded_playbook_does_not_misclassify_traceback_env_var_mention() -> None:
    pb = match_non_ai_solvable_rule(
        "TypeError: unexpected keyword argument near INSTAGRAM_ACCESS_TOKEN handling"
    )
    assert pb is None

    pb_real = match_non_ai_solvable_rule("Missing INSTAGRAM_ACCESS_TOKEN in environment")
    assert pb_real is not None
    assert pb_real.rule_id == "meta_access_token_or_permissions"


def test_direct_upload_dry_run_no_folder_create_profanity_fallback_and_delete_retry(tmp_path: Path) -> None:
    cfg = load_config(Path("config.json"))
    cfg = replace(
        cfg,
        drive=DriveConfig(credentials_file=tmp_path / "c.json", token_file=tmp_path / "t.json"),
        direct_upload=DirectUploadConfig(enabled=True, drive_folder="CVideo", delete_after_upload=True),
    )

    # 1. dry_run uses find_folder and avoids ensure_folder mutation
    dry_client = MagicMock()
    dry_client.find_folder.return_value = None
    dry_rep = run_direct_upload(cfg, drive_client=dry_client, dry_run=True)
    assert dry_rep.executed is True
    assert not dry_client.ensure_folder.called

    # 2. remove profanity mode does not fall back to unfiltered human_name
    cfg_remove = replace(
        cfg,
        editor=replace(
            cfg.editor,
            subtitles=replace(
                cfg.editor.subtitles,
                profanity_filter_enabled=True,
                profanity_filter_mode="remove",
                custom_blocked_words=("badword",),
            ),
        ),
    )
    vf = DriveFile(id="f1", name="badword.mp4", mime_type="video/mp4", size=100, md5_checksum="abc")
    meta = resolve_direct_upload_metadata(cfg_remove, vf, sidecar={})
    assert "badword" not in meta.title.lower()

    # 3. Completed record with deleted_from_drive=False retries deletion on next live run
    retry_client = MagicMock()
    retry_client.ensure_folder.return_value = "cvideo_id"
    retry_client.list_files.return_value = [vf]
    done_hist = {
        "records": [
            {
                "drive_file_id": "f1",
                "filename": "badword.mp4",
                "status": "completed",
                "uploaded_platforms": ["youtube", "instagram", "facebook"],
                "deleted_from_drive": False,
                "delete_pending": True,
            }
        ]
    }
    with (
        patch("clipforge.storage.state_store.DriveStateStore.pull_json", return_value=done_hist),
        patch("clipforge.storage.state_store.DriveStateStore.push_json"),
    ):
        rep_del = run_direct_upload(cfg, drive_client=retry_client, dry_run=False)
    assert retry_client.delete_clip_pair.called
    assert rep_del.deleted_count == 1


def test_stage2_worker_shard_retry_merges_and_dry_run_finalize_skips_writes(tmp_path: Path) -> None:
    cfg = load_config(Path("config.json"))
    cfg = replace(
        cfg,
        drive=DriveConfig(credentials_file=tmp_path / "c.json", token_file=tmp_path / "t.json"),
        moments=replace(cfg.moments, clip_history_file=tmp_path / "clip_history.json"),
    )

    plan_doc = {
        "permanent_delete": True,
        "workers": [{"worker_index": 0, "clips": [{"clip_id": "c2", "drive_file_id": "vid2"}]}],
    }
    prev_delta = {
        "clip_entries": [{"video_id": "v1", "start_sec": 0.0, "end_sec": 20.0, "clip_name": "c1"}],
        "music_events": [{"track_id": "t1", "clip_id": "c1"}],
        "edited_clip_ids": ["c1"],
        "deleted_aclips_ids": ["vid1"],
    }
    fake_client = MagicMock()
    edited_out = MagicMock(
        clip_id="c2",
        video_id="v2",
        start_sec=10.0,
        end_sec=40.0,
        created_at="2026-12-28T00:00:00Z",
        music_track={"id": "t2", "title": "T2"},
        drive_video_file_id="out_vid2",
        output_path=tmp_path / "o.mp4",
        metadata_path=tmp_path / "o.json",
    )
    with (
        patch("clipforge.storage.state_store.DriveStateStore.pull_json", side_effect=[plan_doc, prev_delta]),
        patch("clipforge.storage.state_store.DriveStateStore.write_worker_delta") as mwrite,
        patch("clipforge.scheduler.pipeline_stages._get_edit_clip", return_value=lambda **_kw: edited_out),
    ):
        mwrite.return_value = MagicMock(id="delta_id")
        res = stage2_worker(cfg, run_id="r9", worker_index=0, drive_client=fake_client, dry_run=False)
    assert res["executed"] is True
    call_kw = mwrite.call_args.kwargs
    assert call_kw["edited_clip_ids"] == ["c1", "c2"]
    assert call_kw["deleted_aclips_ids"] == ["vid1", "vid2"]

    # stage2_finalize(dry_run=True) never pushes to Drive or overwrites local history
    with (
        patch("clipforge.storage.state_store.DriveStateStore.sync_down_to_paths"),
        patch("clipforge.storage.state_store.DriveStateStore.push_from_path") as mpush,
    ):
        fake_client.list_files.return_value = []
        stage2_finalize(cfg, run_id="r9", dry_run=True, drive_client=fake_client)
    assert not mpush.called


def test_cli_schedule_plan_uses_real_scheduler_state_and_workflow_fixes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state_file = tmp_path / "scheduler_state.json"
    cfg_file = tmp_path / "config.json"
    cfg_data = json.loads(Path("config.json").read_text(encoding="utf-8"))
    cfg_data["schedule"]["state_file"] = str(state_file)
    cfg_data["schedule"]["daily_upload_cap"] = 2
    cfg_data["schedule"]["timezone"] = "UTC"
    cfg_file.write_text(json.dumps(cfg_data), encoding="utf-8")

    st = SchedulerState(state_file)
    from datetime import datetime, timezone

    today_str = datetime.now(timezone.utc).date().isoformat()
    st.record_upload(day_str=today_str, clip_id="already1", source_folder="Cclips", platforms=("youtube",), dry_run=False)
    st.record_upload(day_str=today_str, clip_id="already2", source_folder="Pclips", platforms=("youtube",), dry_run=False)

    c_dir = tmp_path / "cclips"
    p_dir = tmp_path / "pclips"
    c_dir.mkdir()
    p_dir.mkdir()
    (c_dir / "queued.mp4").write_bytes(b"mp4")

    rc = cli_main(
        [
            "--config",
            str(cfg_file),
            "schedule-plan",
            "--source",
            "local",
            "--cclips-dir",
            str(c_dir),
            "--pclips-dir",
            str(p_dir),
        ]
    )
    assert rc == 0
    out_json = json.loads(capsys.readouterr().out)
    assert out_json["scheduled"] == []

    # Workflows: deploy-landing SHA, escaped \~/, and --wait-cadence
    dl_text = Path(".github/workflows/deploy-landing.yml").read_text(encoding="utf-8")
    assert "d6db90164ac5ed86f2b6aed7e0febac5b3c0c03e" in dl_text
    for wf_name in ("backlog-alert.yml", "edit-pipeline.yml", "upload-scheduler.yml"):
        txt = Path(".github/workflows", wf_name).read_text(encoding="utf-8")
        assert r"${TARGET_DIR#\~/}" in txt
        yaml.safe_load(txt)
    up_txt = Path(".github/workflows/upload-scheduler.yml").read_text(encoding="utf-8")
    assert "--wait-cadence" in up_txt
