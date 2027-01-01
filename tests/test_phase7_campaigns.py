"""Tests for ClipForge Campaign Mode (discovery, brief-aware extraction, Policy Judge, submissions)."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from clipforge.campaigns import (
    CampaignBrief,
    CampaignDiscoveryFilters,
    CampaignsConfig,
    compute_opportunity_score,
    discover_campaigns,
    evaluate_clip_compliance,
    load_campaign_submissions,
    update_submission_status,
)
from clipforge.cli import main as cli_main
from clipforge.config import FreeLLMConfig, MomentsConfig, load_config
from clipforge.scanner.moment_extractor import (
    MomentCandidate,
    extract_best_moments,
    score_candidates_with_freellm,
)
from clipforge.scheduler import run_daily_upload_batch, run_next_upload_slot
from tests.test_phase2 import _FakeWhisperModel, _make_dynamic_test_mp4


def _sample_campaign(**overrides: object) -> CampaignBrief:
    base = dict(
        id="whop_gaming_test",
        name="Whop Gaming Clutches",
        marketplace="whop",
        cpm_usd=3.5,
        budget_remaining_usd=10000.0,
        source_urls=("https://www.youtube.com/@MrBeastGaming",),
        brief_text="High-energy gaming clutches, insane reactions, and funny voice-chat moments.",
        required_hashtags=("#gaming", "#shorts"),
        required_caption_prefix="[Gaming Clip]",
        min_seconds=15.0,
        max_seconds=60.0,
        banned_keywords=("sponsor", "promo code", "gambling"),
        watermark_text="ClipForge",
        allowed_platforms=("youtube", "instagram"),
        submission_page_url="https://whop.com/content-rewards/viral-gaming-clutches/",
        enabled=True,
    )
    base.update(overrides)
    return CampaignBrief(**base)  # type: ignore[arg-type]


def _write_edited_campaign_clip(
    folder: Path,
    clip_id: str,
    created_at: datetime,
    *,
    campaign_id: str | None = "whop_gaming_test",
    duration_seconds: float = 30.0,
    transcript: str = "Insane clutch reaction in the final round!",
    tags: list[str] | None = None,
) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    mp4 = folder / f"{clip_id}_edited.mp4"
    meta = folder / f"{clip_id}_edited.json"
    mp4.write_bytes(f"mp4-{clip_id}".encode("utf-8"))
    payload: dict[str, object] = {
        "clip_id": clip_id,
        "channel_name": "MrBeast Gaming",
        "hook_title": f"Clutch {clip_id}",
        "duration_seconds": duration_seconds,
        "transcript": transcript,
        "tags": tags if tags is not None else ["gaming", "shorts"],
        "created_at": created_at.isoformat(),
    }
    if campaign_id is not None:
        payload["campaign_id"] = campaign_id
    meta.write_text(json.dumps(payload), encoding="utf-8")
    return mp4


def test_load_config_campaigns_defaults_and_active_briefs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    minimal_cfg = tmp_path / "minimal_config.json"
    minimal_cfg.write_text('{"brand_name": "ClipForge", "channels": []}', encoding="utf-8")
    default_cfg = load_config(minimal_cfg)
    assert default_cfg.campaigns.enabled is False
    assert default_cfg.campaigns.discovery_api_key_env_var == "CAMPAIGN_DISCOVERY_API_KEY"
    assert default_cfg.campaigns.min_compliance_score == 70
    assert default_cfg.campaigns.filters.min_cpm_usd == 1.0
    assert default_cfg.campaigns.filters.min_remaining_budget_usd == 500.0
    assert default_cfg.campaigns.filters.allowed_platforms == ("youtube", "instagram")
    assert default_cfg.campaigns.filters.open_only is True
    assert default_cfg.campaigns.active_campaigns == []

    # Smoke-test live repo config.json parses campaigns cleanly
    repo_cfg = load_config(Path("config.json"))
    assert isinstance(repo_cfg.campaigns.enabled, bool)
    assert isinstance(repo_cfg.campaigns.active_campaigns, list)

    custom_cfg_file = tmp_path / "config.json"
    custom_cfg_file.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "campaigns": {
                    "enabled": True,
                    "discovery_feed_url": "https://feeds.example.com/campaigns.json",
                    "discovery_api_key_env_var": "sk-test-fixture",  # secret-scan: allow
                    "filters": {
                        "min_cpm_usd": 2.0,
                        "min_remaining_budget_usd": 1000,
                        "allowed_platforms": ["youtube", "tiktok"],
                        "open_only": True,
                    },
                    "min_compliance_score": 80,
                    "active_campaigns": [
                        {
                            "id": "vyro_founders",
                            "name": "Vyro Founders",
                            "marketplace": "vyro",
                            "cpm_usd": 4.0,
                            "budget_remaining_usd": 7500,
                            "source_urls": ["https://www.youtube.com/@FounderPod"],
                            "brief_text": "Sharp founder lessons",
                            "required_hashtags": ["founder", "#shorts"],
                            "required_caption_prefix": "[Founder]",
                            "min_seconds": 20,
                            "max_seconds": 50,
                            "banned_keywords": ["sponsor"],
                            "watermark_text": "ClipForge",
                            "allowed_platforms": ["youtube"],
                            "submission_page_url": "https://app.vyro.io/campaigns/founders",
                            "enabled": True,
                        }
                    ],
                },
            }
        ),
        encoding="utf-8",
    )

    with caplog.at_level(logging.WARNING):
        loaded = load_config(custom_cfg_file)
    assert any("discovery_api_key_env_var" in rec.message for rec in caplog.records)
    assert loaded.campaigns.enabled is True
    assert loaded.campaigns.min_compliance_score == 80
    assert loaded.campaigns.filters.min_cpm_usd == 2.0
    assert loaded.campaigns.filters.allowed_platforms == ("youtube", "tiktok")
    assert len(loaded.campaigns.active_campaigns) == 1
    camp = loaded.campaigns.active_campaigns[0]
    assert camp.id == "vyro_founders"
    assert camp.required_hashtags == ("#founder", "#shorts")
    assert loaded.get_campaign("Vyro Founders") == camp


def test_campaign_discovery_filtering_and_opportunity_ranking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    feed_file = tmp_path / "campaigns_feed.json"
    feed_file.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "id": "camp_top",
                        "title": "Whop High CPM & Big Budget",
                        "marketplace": "whop",
                        "cpm": "$4.50",
                        "remaining_budget_usd": 20000,
                        "platforms": ["YouTube Shorts", "Instagram Reels"],
                        "status": "open",
                        "brief": "Best gaming reactions",
                        "url": "https://whop.com/content-rewards/high-cpm/",
                    },
                    {
                        "id": "camp_mid",
                        "name": "Vyro Solid Podcast Clip",
                        "marketplace": "vyro",
                        "cpm_usd": 2.0,
                        "budget_remaining_usd": 3000,
                        "allowed_platforms": ["youtube"],
                        "open_only": True,
                        "brief_text": "Startup takeaways",
                        "campaign_url": "https://app.vyro.io/campaigns/solid",
                    },
                    {
                        "id": "camp_low_cpm",
                        "title": "Filtered Low CPM",
                        "cpm_usd": 0.50,
                        "budget_remaining_usd": 5000,
                        "platforms": ["youtube"],
                        "open_only": True,
                    },
                    {
                        "id": "camp_low_budget",
                        "title": "Filtered Low Budget",
                        "cpm_usd": 5.0,
                        "budget_remaining_usd": 150,
                        "platforms": ["youtube"],
                        "open_only": True,
                    },
                    {
                        "id": "camp_closed",
                        "title": "Filtered Closed",
                        "cpm_usd": 6.0,
                        "budget_remaining_usd": 10000,
                        "platforms": ["youtube"],
                        "status": "closed",
                    },
                    {
                        "id": "camp_wrong_platform",
                        "title": "Filtered TikTok Only",
                        "cpm_usd": 3.5,
                        "budget_remaining_usd": 5000,
                        "platforms": ["tiktok"],
                        "open_only": True,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    cfg = CampaignsConfig(
        enabled=True,
        discovery_feed_url=str(feed_file),
        filters=CampaignDiscoveryFilters(
            min_cpm_usd=1.0,
            min_remaining_budget_usd=500.0,
            allowed_platforms=("youtube", "instagram"),
            open_only=True,
        ),
    )

    ranked = discover_campaigns(cfg)
    assert [c.id for c in ranked] == ["camp_top", "camp_mid"]
    assert ranked[0].opportunity_score > ranked[1].opportunity_score
    assert ranked[0].platforms == ("youtube", "instagram")
    assert compute_opportunity_score(4.5, 20000) > compute_opportunity_score(2.0, 3000)

    # HTTP feed passes Bearer token from configured env var (never hardcoded)
    monkeypatch.setenv("TEST_DISCOVERY_KEY", "secret-discovery-token")
    fake_session = MagicMock()
    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = [
        {
            "id": "apify_whop_1",
            "title": "Apify Whop Live",
            "cpm_usd": 3.0,
            "budget_remaining_usd": 6000,
            "platforms": ["instagram"],
            "open_only": True,
            "campaign_url": "https://whop.com/content-rewards/live-1/",
        }
    ]
    fake_session.get.return_value = fake_resp

    http_cfg = replace(
        cfg,
        discovery_feed_url="https://api.apify.com/v2/datasets/abc/items",
        discovery_api_key_env_var="TEST_DISCOVERY_KEY",
    )
    http_ranked = discover_campaigns(http_cfg, session=fake_session)
    assert len(http_ranked) == 1
    assert http_ranked[0].marketplace == "whop"
    assert (
        fake_session.get.call_args.kwargs["headers"]["Authorization"]
        == "Bearer secret-discovery-token"
    )

    # CLI campaigns-discover --json --dry-run returns sample fixtures when no feed URL is set
    assert cli_main(["campaigns-discover", "--json", "--dry-run"]) == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert cli_out["dry_run"] is True
    assert cli_out["feed_source"] == "sample_fixtures"
    assert cli_out["count"] == 3
    scores = [c["opportunity_score"] for c in cli_out["campaigns"]]
    assert scores == sorted(scores, reverse=True)


def test_brief_aware_moment_extraction_skips_banned_and_prioritizes_brief(tmp_path: Path) -> None:
    campaign = _sample_campaign(min_seconds=5.0, max_seconds=10.0)

    # 1. Heuristic scoring: banned keyword is zeroed out; brief-matching beats off-topic
    cand_banned = MomentCandidate(
        candidate_id="cand_banned",
        start_seconds=0.0,
        end_seconds=8.0,
        duration_seconds=8.0,
        audio_score=0.95,
        speech_score=0.95,
        transcript="This video is sponsored by Raid, use my promo code right now!",
    )
    cand_offtopic = MomentCandidate(
        candidate_id="cand_offtopic",
        start_seconds=10.0,
        end_seconds=18.0,
        duration_seconds=8.0,
        audio_score=0.75,
        speech_score=0.70,
        transcript="Yesterday I went grocery shopping and bought some apples.",
    )
    cand_brief = MomentCandidate(
        candidate_id="cand_brief",
        start_seconds=20.0,
        end_seconds=28.0,
        duration_seconds=8.0,
        audio_score=0.75,
        speech_score=0.70,
        transcript="Insane gaming clutch reaction in voice chat right there!",
    )

    scored = score_candidates_with_freellm(
        [cand_banned, cand_offtopic, cand_brief],
        freellm_cfg=None,
        campaign=campaign,
    )
    by_id = {s.candidate.candidate_id: s for s in scored}
    assert by_id["cand_banned"].composite_score == 0.0
    assert by_id["cand_banned"].scoring_mode == "campaign_banned_skip"
    assert by_id["cand_brief"].composite_score > by_id["cand_offtopic"].composite_score

    # 2. FreeLLMAPI mode also receives campaign brief/banned_keywords and skips banned locally
    freellm_cfg = FreeLLMConfig(
        api_key="dummy-key",
        base_url="https://api.example.com/v1",
        model="gpt-4o-mini",
    )
    captured_payload: dict[str, object] = {}

    def fake_post(url: str, **kwargs: object) -> MagicMock:
        captured_payload.update(json.loads(kwargs["json"]["messages"][1]["content"]))  # type: ignore[index]
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "scores": [
                                    {
                                        "candidate_id": "cand_brief",
                                        "score": 0.92,
                                        "hook_title": "Insane Voice Chat Clutch",
                                        "reason": "Matches gaming clutch brief",
                                        "tags": ["gaming"],
                                    },
                                    {
                                        "candidate_id": "cand_offtopic",
                                        "score": 0.25,
                                        "hook_title": "Grocery trip",
                                        "reason": "Off topic",
                                        "tags": ["vlog"],
                                    },
                                ]
                            }
                        )
                    }
                }
            ]
        }
        return resp

    with patch("clipforge.scanner.moment_extractor.requests.post", side_effect=fake_post):
        llm_scored = score_candidates_with_freellm(
            [cand_banned, cand_offtopic, cand_brief],
            freellm_cfg=freellm_cfg,
            campaign=campaign,
        )
    assert "campaign_brief" in captured_payload
    assert "sponsor" in captured_payload["banned_keywords"]  # type: ignore[operator]
    sent_ids = [c["candidate_id"] for c in captured_payload["candidates"]]  # type: ignore[index]
    assert "cand_banned" not in sent_ids
    llm_by_id = {s.candidate.candidate_id: s for s in llm_scored}
    assert llm_by_id["cand_banned"].composite_score == 0.0
    assert llm_by_id["cand_brief"].composite_score > 0.7

    # 3. Full extract_best_moments respects campaign duration + tags sidecars + skips banned segment
    chunk_mp4 = _make_dynamic_test_mp4(tmp_path / "camp_chunk.mp4", duration_s=24)
    moments_cfg = MomentsConfig(
        clips_dir=tmp_path / "aclips",
        min_clip_seconds=20.0,
        max_clip_seconds=60.0,
        target_clip_seconds=7.0,
        min_gap_seconds=3.0,
        energy_threshold_z=0.9,
        min_score_threshold=0.45,
        reencode_clips=True,
    )
    banned_campaign = _sample_campaign(
        min_seconds=5.0,
        max_seconds=10.0,
        banned_keywords=("happened",),  # Appears in first FakeWhisper segment (3-9s), NOT second (15-21s)
    )
    extracted = extract_best_moments(
        chunk_path=chunk_mp4,
        moments_cfg=moments_cfg,
        freellm_cfg=None,
        channel_name="MrBeast Gaming",
        video_id="vid_camp_1",
        whisper_model=_FakeWhisperModel(),
        campaign=banned_campaign,
    )
    assert len(extracted) == 1
    assert "clutch" in extracted[0].transcript.lower()
    assert extracted[0].campaign_id == banned_campaign.id
    assert 5.0 <= extracted[0].duration_seconds <= 10.0
    sidecar = json.loads(extracted[0].metadata_path.read_text(encoding="utf-8"))
    assert sidecar["campaign_id"] == banned_campaign.id
    assert "gaming" in sidecar["tags"]


def test_policy_judge_passes_compliant_and_blocks_violations() -> None:
    campaign = _sample_campaign()
    good_meta = {
        "title": "Insane Final Circle Clutch! #Shorts",
        "description": "[Gaming Clip] Watch this insane clutch reaction #gaming #shorts",
        "duration_seconds": 32.0,
        "tags": ["gaming", "shorts"],
        "platforms": ["youtube", "instagram"],
    }
    good_transcript = "Oh my god that gaming clutch reaction in voice chat was insane!"

    # 1. Compliant clip passes deterministic rule-checker
    pass_res = evaluate_clip_compliance(good_meta, good_transcript, campaign)
    assert pass_res["passed"] is True
    assert pass_res["score"] >= 70
    assert pass_res["violations"] == []

    # 2. Banned keyword blocks upload
    banned_res = evaluate_clip_compliance(
        good_meta,
        "Before the clutch, use my promo code on our sponsor page!",
        campaign,
    )
    assert banned_res["passed"] is False
    assert banned_res["score"] < 70
    assert any("Banned keyword" in v for v in banned_res["violations"])

    # 3. Wrong duration (too short and too long) blocks upload
    short_res = evaluate_clip_compliance({**good_meta, "duration_seconds": 8.5}, good_transcript, campaign)
    assert short_res["passed"] is False
    assert any("minimum" in v for v in short_res["violations"])

    long_res = evaluate_clip_compliance({**good_meta, "duration_seconds": 75.0}, good_transcript, campaign)
    assert long_res["passed"] is False
    assert any("exceeds" in v for v in long_res["violations"])

    # 4. Missing required hashtags blocks upload
    no_tags_meta = {
        "title": "Cool clip",
        "description": "Just a clip",
        "duration_seconds": 30.0,
        "tags": ["funny"],
        "platforms": ["youtube"],
    }
    tag_res = evaluate_clip_compliance(no_tags_meta, good_transcript, campaign)
    assert tag_res["passed"] is False
    assert any("Missing required hashtag" in v for v in tag_res["violations"])

    # 5. Ineligible platform blocks upload
    plat_res = evaluate_clip_compliance(
        {**good_meta, "platforms": ["facebook"]},
        good_transcript,
        campaign,
    )
    assert plat_res["passed"] is False
    assert any("Ineligible platform" in v for v in plat_res["violations"])

    # 6. FreeLLMAPI score < 70 blocks upload even if deterministic rules pass
    freellm_cfg = FreeLLMConfig(
        api_key="dummy-key",
        base_url="https://api.example.com/v1",
        model="gpt-4o-mini",
    )
    low_llm_resp = MagicMock()
    low_llm_resp.raise_for_status.return_value = None
    low_llm_resp.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "score": 52,
                            "passed": False,
                            "violations": ["Clip is off-topic relative to gaming clutch brief"],
                            "reason": "Off-topic conversation without clear gaming payoff.",
                        }
                    )
                }
            }
        ]
    }
    with patch("clipforge.campaigns.policy_judge.requests.post", return_value=low_llm_resp):
        llm_blocked = evaluate_clip_compliance(
            good_meta,
            good_transcript,
            campaign,
            freellm_cfg=freellm_cfg,
            min_compliance_score=70,
        )
    assert llm_blocked["passed"] is False
    assert llm_blocked["score"] == 52
    assert "Off-topic" in llm_blocked["reason"]


def test_scheduler_policy_gate_and_campaign_submissions_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = load_config(Path("config.json"))
    assert cfg.schedule is not None

    campaign = _sample_campaign()
    submissions_file = tmp_path / "temp" / "campaign_submissions.json"
    cfg_enabled = replace(
        cfg,
        schedule=replace(
            cfg.schedule,
            timezone="UTC",
            state_file=tmp_path / "scheduler_state.json",
            platforms=("youtube", "facebook"),  # campaign only allows youtube + instagram
        ),
        campaigns=CampaignsConfig(
            enabled=True,
            min_compliance_score=70,
            active_campaigns=[campaign],
            submissions_file=submissions_file,
        ),
    )

    cclips_dir = tmp_path / "cclips"
    now_utc = datetime(2026, 12, 14, 7, 0, tzinfo=timezone.utc)

    # First clip (older) violates banned keyword -> MUST be blocked before upload
    _write_edited_campaign_clip(
        cclips_dir,
        "clip_01_bad",
        now_utc,
        transcript="Check out our sponsor and use promo code SAVE10!",
        duration_seconds=30.0,
    )
    # Second clip (newer) is compliant -> MUST pass and log to campaign_submissions.json
    _write_edited_campaign_clip(
        cclips_dir,
        "clip_02_good",
        now_utc.replace(minute=5),
        transcript="What an insane gaming clutch reaction in voice chat!",
        duration_seconds=32.0,
    )

    fake_yt = MagicMock()
    fake_yt.videos.return_value.insert.return_value.next_chunk.side_effect = [
        (None, {"id": "yt_camp_ok_1"}),
    ]

    # Single slot on the first (non-compliant) clip blocks upload without calling YouTube
    blocked_report = run_next_upload_slot(
        cfg_enabled,
        source="local",
        local_cclips_dir=cclips_dir,
        local_pclips_dir=tmp_path / "pclips",
        now=now_utc,
        dry_run=False,
        youtube_service=fake_yt,
    )
    assert blocked_report.executed is False
    assert "Policy Judge blocked upload" in blocked_report.reason
    assert blocked_report.compliance is not None
    assert blocked_report.compliance["passed"] is False
    assert fake_yt.videos.return_value.insert.call_count == 0
    assert not submissions_file.exists()

    # Batch run across both clips: blocks clip_01_bad, uploads clip_02_good ONLY to youtube (campaign allowed)
    batch_report = run_daily_upload_batch(
        cfg_enabled,
        source="local",
        local_cclips_dir=cclips_dir,
        local_pclips_dir=tmp_path / "pclips",
        now=now_utc,
        dry_run=False,
        youtube_service=fake_yt,
    )
    assert len(batch_report.slot_reports) == 2
    assert batch_report.slot_reports[0].executed is False
    assert batch_report.slot_reports[1].executed is True
    assert fake_yt.videos.return_value.insert.call_count == 1

    # Verify required caption prefix & hashtags were injected on upload
    uploaded_body = fake_yt.videos.return_value.insert.call_args.kwargs["body"]
    assert uploaded_body["snippet"]["description"].startswith("[Gaming Clip]")
    assert "#gaming" in uploaded_body["snippet"]["description"].lower()

    # Verify temp/campaign_submissions.json record generation
    assert submissions_file.is_file()
    records = load_campaign_submissions(submissions_file)
    assert len(records) == 1
    rec = records[0]
    assert rec["clip_id"] == "clip_02_good"
    assert rec["campaign_name"] == "Whop Gaming Clutches"
    assert rec["published_url"] == "https://youtube.com/shorts/yt_camp_ok_1"
    assert rec["submission_page_url"] == "https://whop.com/content-rewards/viral-gaming-clutches/"
    assert rec["status"] == "ready_to_submit"
    assert rec["compliance_score"] >= 70

    # Mark submitted via helper & CLI
    updated = update_submission_status(submissions_file, rec["submission_id"], "submitted")
    assert updated is not None and updated["status"] == "submitted"

    cfg_path = tmp_path / "cli_cfg.json"
    cfg_path.write_text(
        json.dumps({"campaigns": {"submissions_file": str(submissions_file)}}),
        encoding="utf-8",
    )
    assert (
        cli_main(
            [
                "--config",
                str(cfg_path),
                "campaign-submissions",
                "--mark-ready",
                rec["submission_id"],
                "--json",
            ]
        )
        == 0
    )
    cli_subs = json.loads(capsys.readouterr().out)
    assert cli_subs[0]["status"] == "ready_to_submit"

    # CLI upload-clip --campaign blocks non-compliant clip before upload
    bad_clip = cclips_dir / "clip_01_bad_edited.mp4"
    cli_camp_cfg = tmp_path / "cli_camp_cfg.json"
    cli_camp_cfg.write_text(
        json.dumps(
            {
                "campaigns": {
                    "enabled": True,
                    "min_compliance_score": 70,
                    "submissions_file": str(submissions_file),
                    "active_campaigns": [campaign.to_dict()],
                }
            }
        ),
        encoding="utf-8",
    )
    assert (
        cli_main(
            [
                "--config",
                str(cli_camp_cfg),
                "upload-clip",
                str(bad_clip),
                "--campaign",
                campaign.id,
                "--dry-run",
            ]
        )
        == 1
    )
    blocked_cli_out = json.loads(capsys.readouterr().out)
    assert blocked_cli_out["blocked"] is True
    assert blocked_cli_out["compliance"]["passed"] is False
