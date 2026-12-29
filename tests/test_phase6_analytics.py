"""Tests for real multi-platform analytics (YouTube, Instagram, Facebook, Custom, Total)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from clipforge.analytics import (
    collect_analytics_snapshot,
    create_empty_analytics_snapshot,
    fetch_custom_platform_analytics,
    fetch_facebook_analytics,
    fetch_instagram_analytics,
    fetch_youtube_analytics,
    resolve_dot_path,
)
from clipforge.analytics.server import build_analytics_handler
from clipforge.cli import main as cli_main
from clipforge.config import (
    DEFAULT_CONFIG_PATH,
    CustomPlatformAnalyticsConfig,
    CustomPlatformConfig,
    CustomPlatformMetricsMap,
    UploaderConfig,
    load_config,
)


def _make_yt_services(*, include_analytics: bool = True) -> tuple[Any, Any | None]:
    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT07:00:00Z")
    yt_service = MagicMock()
    yt_service.channels.return_value.list.return_value.execute.return_value = {
        "items": [
            {
                "id": "UC_LIVE_TEST",
                "snippet": {"title": "ClipForge Official"},
                "statistics": {
                    "subscriberCount": "512",
                    "viewCount": "64000",
                    "videoCount": "12",
                },
                "contentDetails": {"relatedPlaylists": {"uploads": "UU_LIVE_TEST"}},
            }
        ]
    }
    yt_service.playlistItems.return_value.list.return_value.execute.return_value = {
        "items": [
            {
                "contentDetails": {"videoId": "vid_001"},
                "snippet": {"resourceId": {"videoId": "vid_001"}},
            }
        ]
    }
    yt_service.videos.return_value.list.return_value.execute.return_value = {
        "items": [
            {
                "id": "vid_001",
                "snippet": {
                    "title": "Live Short #1",
                    "description": "Real upload",
                    "publishedAt": today_iso,
                },
                "statistics": {
                    "viewCount": "1450",
                    "likeCount": "95",
                    "commentCount": "11",
                },
                "contentDetails": {"duration": "PT42S"},
                "status": {"privacyStatus": "public"},
            }
        ]
    }

    if not include_analytics:
        return yt_service, None

    yt_analytics = MagicMock()

    def _query_side_effect(**kwargs: Any) -> MagicMock:
        req = MagicMock()
        dims = kwargs.get("dimensions", "")
        filters = kwargs.get("filters", "")
        metrics = kwargs.get("metrics", "")

        if dims == "day":
            req.execute.return_value = {
                "columnHeaders": [
                    {"name": "day"},
                    {"name": "views"},
                    {"name": "estimatedMinutesWatched"},
                    {"name": "averageViewDuration"},
                    {"name": "averageViewPercentage"},
                    {"name": "subscribersGained"},
                    {"name": "subscribersLost"},
                    {"name": "likes"},
                    {"name": "dislikes"},
                    {"name": "comments"},
                    {"name": "shares"},
                ],
                "rows": [
                    ["2026-12-05", 12000, 5400.0, 27.0, 95.0, 80, 5, 620, 12, 42, 95],
                    ["2026-12-06", 15000, 6900.0, 27.6, 97.5, 110, 8, 810, 15, 58, 120],
                ],
            }
        elif dims == "insightTrafficSourceType":
            req.execute.return_value = {
                "columnHeaders": [
                    {"name": "insightTrafficSourceType"},
                    {"name": "views"},
                    {"name": "estimatedMinutesWatched"},
                ],
                "rows": [
                    ["SHORTS", 22000, 9900.0],
                    ["YT_SEARCH", 5000, 2400.0],
                ],
            }
        elif dims == "country":
            req.execute.return_value = {
                "columnHeaders": [
                    {"name": "country"},
                    {"name": "views"},
                    {"name": "estimatedMinutesWatched"},
                ],
                "rows": [["US", 14000, 6500.0], ["IN", 13000, 5800.0]],
            }
        elif dims == "video":
            req.execute.return_value = {
                "columnHeaders": [
                    {"name": "video"},
                    {"name": "views"},
                    {"name": "estimatedMinutesWatched"},
                    {"name": "averageViewDuration"},
                    {"name": "averageViewPercentage"},
                    {"name": "likes"},
                    {"name": "comments"},
                    {"name": "shares"},
                    {"name": "subscribersGained"},
                ],
                "rows": [["vid_001", 27000, 12300.0, 27.3, 96.2, 1430, 100, 215, 190]],
            }
        elif "estimatedRevenue" in metrics:
            req.execute.return_value = {
                "columnHeaders": [
                    {"name": "estimatedRevenue"},
                    {"name": "cpm"},
                    {"name": "monetizedPlaybacks"},
                ],
                "rows": [[42.75, 2.5, 17100]],
            }
        elif not dims and not filters and "views" in metrics:
            req.execute.return_value = {
                "columnHeaders": [
                    {"name": "views"},
                    {"name": "estimatedMinutesWatched"},
                    {"name": "subscribersGained"},
                    {"name": "subscribersLost"},
                ],
                "rows": [[20000, 9000.0, 140, 10]],
            }
        else:
            req.execute.return_value = {"columnHeaders": [], "rows": []}
        return req

    yt_analytics.reports.return_value.query.side_effect = _query_side_effect
    return yt_service, yt_analytics


class _MockResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return self._payload


class _MockGraphSession:
    def get(self, url: str, params: dict[str, Any] | None = None, timeout: int = 30) -> _MockResponse:
        if url.endswith("/ig_user_123"):
            return _MockResponse(
                {
                    "id": "ig_user_123",
                    "username": "clipforge_ig",
                    "followers_count": 335,
                    "media_count": 24,
                }
            )
        if "/ig_user_123/insights" in url:
            if (params or {}).get("metric_type") == "total_value":
                return _MockResponse(
                    {
                        "data": [
                            {"name": "views", "total_value": {"value": 44000}},
                            {"name": "reach", "total_value": {"value": 34000}},
                            {"name": "accounts_engaged", "total_value": {"value": 4200}},
                            {"name": "profile_views", "total_value": {"value": 980}},
                            {"name": "website_clicks", "total_value": {"value": 160}},
                        ]
                    }
                )
            return _MockResponse({"data": []})
        if "/ig_user_123/media" in url:
            return _MockResponse(
                {
                    "data": [
                        {
                            "id": "ig_reel_1",
                            "caption": "Test Reel",
                            "media_product_type": "REELS",
                            "timestamp": "2026-12-06T07:10:00+0000",
                            "like_count": 1900,
                            "comments_count": 88,
                            "permalink": "https://instagram.com/reel/abc",
                        }
                    ]
                }
            )
        if "/ig_reel_1/insights" in url:
            return _MockResponse(
                {
                    "data": [
                        {"name": "views", "values": [{"value": 44000}]},
                        {"name": "reach", "values": [{"value": 34000}]},
                        {"name": "saved", "values": [{"value": 410}]},
                        {"name": "shares", "values": [{"value": 610}]},
                        {"name": "reels_skip_rate", "values": [{"value": 24.5}]},
                    ]
                }
            )
        if url.endswith("/fb_page_456"):
            return _MockResponse(
                {
                    "id": "fb_page_456",
                    "name": "ClipForge FB",
                    "followers_count": 284,
                    "fan_count": 240,
                }
            )
        if "/fb_page_456/insights" in url:
            return _MockResponse({"data": []})
        if "/fb_page_456/video_reels" in url:
            return _MockResponse(
                {
                    "data": [
                        {
                            "id": "fb_reel_1",
                            "description": "FB Reel",
                            "created_time": "2026-12-06T07:20:00+0000",
                            "length": 32.0,
                            "permalink_url": "https://facebook.com/reel/fb_reel_1",
                        }
                    ]
                }
            )
        if "/fb_reel_1/video_insights" in url:
            return _MockResponse(
                {
                    "data": [
                        {"name": "total_video_views", "values": [{"value": 31000}]},
                        {"name": "total_video_views_unique", "values": [{"value": 25000}]},
                        {"name": "total_video_3s_views", "values": [{"value": 22500}]},
                        {"name": "total_video_60s_views", "values": [{"value": 3100}]},
                    ]
                }
            )
        return _MockResponse({})


def test_empty_analytics_snapshot_has_zero_fabricated_metrics() -> None:
    cfg = load_config(DEFAULT_CONFIG_PATH)
    for date_range in ("24h", "7d", "28d", "90d", "365d", "since_published"):
        snap = create_empty_analytics_snapshot(cfg=cfg, date_range=date_range)
        assert snap["date_range"] == date_range
        assert snap["mode"] == "not_connected"
        assert snap["data_mode"] == "not_connected"
        assert snap["total"]["kpis"]["views"]["value"] == 0
        assert snap["total"]["kpis"]["reach"]["value"] == 0
        assert snap["total"]["kpis"]["watch_time_hours"]["value"] == 0.0
        assert snap["total"]["kpis"]["interactions"]["value"] == 0
        assert snap["total"]["kpis"]["followers_gained"]["value"] == 0
        assert snap["total"]["kpis"]["estimated_revenue_usd"]["value"] is None
        assert snap["total"]["daily_series"] == []
        assert snap["total"]["top_clips"] == []
        assert snap["total"]["source_channels"] == []
        assert snap["youtube"]["channel_summary"]["subscriber_count"] == 0
        assert snap["youtube"]["channel_summary"]["total_channel_views"] == 0
        assert snap["youtube"]["revenue"]["estimated_revenue_usd"] is None
        assert snap["instagram"]["profile_summary"]["followers_count"] == 0
        assert snap["facebook"]["page_summary"]["followers_count"] == 0
        for plat in ("youtube", "instagram", "facebook"):
            assert snap["connected_sources"][plat]["connected"] is False
            assert snap["connected_sources"][plat]["status"] == "not_connected"


def test_missing_tokens_return_not_connected_gracefully(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.delenv("YOUTUBE_TOKEN_JSON", raising=False)
    monkeypatch.delenv("INSTAGRAM_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("INSTAGRAM_IG_USER_ID", raising=False)
    monkeypatch.delenv("FACEBOOK_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("FACEBOOK_PAGE_ID", raising=False)

    uploader_cfg = UploaderConfig(
        youtube_client_secrets_file=tmp_path / "missing_secrets.json",
        youtube_token_file=tmp_path / "missing_token.json",
    )

    yt_st, yt_data = fetch_youtube_analytics(uploader_cfg, days=28)
    ig_st, ig_data = fetch_instagram_analytics(uploader_cfg, days=28)
    fb_st, fb_data = fetch_facebook_analytics(uploader_cfg, days=28)

    assert yt_st.connected is False and yt_st.status == "not_connected" and yt_data is None
    assert ig_st.connected is False and ig_st.status == "not_connected" and ig_data is None
    assert fb_st.connected is False and fb_st.status == "not_connected" and fb_data is None

    cfg = replace(load_config(DEFAULT_CONFIG_PATH), uploader=uploader_cfg)
    snap = collect_analytics_snapshot(cfg=cfg, date_range="28d", dry_run=False)
    assert snap["mode"] == "not_connected"
    assert snap["total"]["kpis"]["views"]["value"] == 0
    assert snap["total"]["kpis"]["estimated_revenue_usd"]["value"] is None


def test_youtube_data_api_only_fetches_real_videos_without_inventing_watch_time_or_revenue(
    tmp_path: Path,
) -> None:
    yt_service, _ = _make_yt_services(include_analytics=False)
    cfg = replace(
        load_config(DEFAULT_CONFIG_PATH),
        uploader=UploaderConfig(
            youtube_client_secrets_file=tmp_path / "missing.json",
            youtube_token_file=tmp_path / "missing_tok.json",
        ),
    )

    snap = collect_analytics_snapshot(
        cfg=cfg,
        date_range="28d",
        dry_run=False,
        youtube_service=yt_service,
        yt_analytics_service=None,
    )
    assert snap["mode"] == "partial"
    assert snap["connected_sources"]["youtube"]["connected"] is True
    assert snap["connected_sources"]["youtube"]["status"] == "live"
    assert snap["connected_sources"]["instagram"]["status"] == "not_connected"
    assert snap["connected_sources"]["facebook"]["status"] == "not_connected"

    # Real Data API v3 stats + recent video metrics
    assert snap["youtube"]["channel_summary"]["subscriber_count"] == 512
    assert snap["youtube"]["channel_summary"]["total_channel_views"] == 64000
    assert snap["youtube"]["channel_summary"]["video_count"] == 12
    assert snap["youtube"]["kpis"]["views"]["value"] == 1450
    assert snap["youtube"]["shorts_metrics"]["likes"] == 95
    assert snap["youtube"]["shorts_metrics"]["comments"] == 11

    # Never invents watch time or revenue when Analytics v2 scope is unavailable
    assert snap["youtube"]["kpis"]["watch_time_hours"]["value"] == 0.0
    assert snap["youtube"]["kpis"]["estimated_revenue_usd"]["value"] is None
    assert snap["total"]["kpis"]["estimated_revenue_usd"]["value"] is None
    assert len(snap["notes"]) >= 1
    assert any(c["clip_id"] == "vid_001" and c["youtube"]["views"] == 1450 for c in snap["total"]["top_clips"])


def test_brand_new_zero_channel_stays_zero() -> None:
    yt_service = MagicMock()
    yt_service.channels.return_value.list.return_value.execute.return_value = {
        "items": [
            {
                "id": "UC_NEW",
                "snippet": {"title": "Brand New Channel"},
                "statistics": {"subscriberCount": "0", "viewCount": "0", "videoCount": "0"},
                "contentDetails": {"relatedPlaylists": {"uploads": "UU_NEW"}},
            }
        ]
    }
    yt_service.playlistItems.return_value.list.return_value.execute.return_value = {"items": []}

    st, raw = fetch_youtube_analytics(
        UploaderConfig(),
        days=7,
        youtube_service=yt_service,
        yt_analytics_service=None,
    )
    assert st.connected is True
    assert st.status == "live"
    assert raw is not None
    assert raw["channel_summary"]["subscriber_count"] == 0
    assert raw["channel_summary"]["total_channel_views"] == 0
    assert raw["recent_videos"] == []


def test_live_analytics_fetch_and_cross_platform_merge() -> None:
    cfg = load_config(DEFAULT_CONFIG_PATH)
    assert cfg.uploader is not None
    cfg = replace(
        cfg,
        uploader=replace(
            cfg.uploader,
            instagram_access_token="ig_tok",
            instagram_ig_user_id="ig_user_123",
            facebook_access_token="fb_tok",
            facebook_page_id="fb_page_456",
        ),
    )
    yt_service, yt_analytics = _make_yt_services(include_analytics=True)
    mock_http = _MockGraphSession()

    snap = collect_analytics_snapshot(
        cfg=cfg,
        date_range="28d",
        dry_run=False,
        youtube_service=yt_service,
        yt_analytics_service=yt_analytics,
        http_session=mock_http,
    )

    assert snap["mode"] == "live"
    assert snap["data_mode"] == "live"
    assert snap["connected_sources"]["youtube"]["connected"] is True
    assert snap["connected_sources"]["youtube"]["status"] == "live"
    assert snap["connected_sources"]["instagram"]["connected"] is True
    assert snap["connected_sources"]["instagram"]["status"] == "live"
    assert snap["connected_sources"]["facebook"]["connected"] is True
    assert snap["connected_sources"]["facebook"]["status"] == "live"

    # Merged YouTube metrics (12000 + 15000 = 27000)
    assert snap["youtube"]["kpis"]["views"]["value"] == 27000
    assert snap["youtube"]["kpis"]["subscribers_gained"]["value"] == 177
    assert snap["youtube"]["revenue"]["estimated_revenue_usd"] == 42.75

    # Merged Instagram metrics
    assert snap["instagram"]["kpis"]["views"]["value"] == 44000
    assert snap["instagram"]["kpis"]["accounts_reached"]["value"] == 34000
    assert snap["instagram"]["reels_metrics"]["saves"] == 410
    assert snap["instagram"]["reels_metrics"]["reels_skip_rate_pct"] == 24.5

    # Merged Facebook metrics
    assert snap["facebook"]["kpis"]["views"]["value"] == 31000
    assert snap["facebook"]["kpis"]["reach"]["value"] == 25000
    assert snap["facebook"]["kpis"]["three_sec_views"]["value"] == 22500

    # Total rollup matches live platform sum
    assert snap["total"]["kpis"]["views"]["value"] == 27000 + 44000 + 31000


def test_cli_analytics_sync_dry_run_and_server_handler(tmp_path: Path) -> None:
    out_file = tmp_path / "analytics_snapshot.json"
    exit_code = cli_main(
        ["analytics", "sync", "--range", "7d", "--output", str(out_file), "--dry-run"]
    )
    assert exit_code == 0
    assert out_file.is_file()
    loaded = json.loads(out_file.read_text(encoding="utf-8"))
    assert loaded["date_range"] == "7d"
    assert loaded["mode"] == "not_connected"
    assert loaded["data_mode"] == "not_connected"
    assert loaded["total"]["kpis"]["views"]["value"] == 0
    assert loaded["total"]["kpis"]["estimated_revenue_usd"]["value"] is None

    handler_cls = build_analytics_handler(DEFAULT_CONFIG_PATH)
    assert callable(handler_cls)


def test_custom_platform_analytics_dot_path_and_rollup(monkeypatch: Any) -> None:
    payload = {
        "data": {
            "stats": [
                {"views": 12500, "likes": 820, "comments": 45, "shares": 135},
            ],
            "profile": {"followers": 4200},
        }
    }
    assert resolve_dot_path(payload, "data.stats.0.views") == 12500
    assert resolve_dot_path(payload, "data.profile.followers") == 4200
    assert resolve_dot_path(payload, "data.missing.field") is None

    cp_cfg = CustomPlatformConfig(
        id="rumble_api",
        name="Rumble API",
        enabled=True,
        accent_color="#22c55e",
        analytics=CustomPlatformAnalyticsConfig(
            enabled=True,
            endpoint_url="https://api.rumble.test/v1/analytics",
            method="GET",
            auth_type="bearer",
            api_key_env_var="RUMBLE_TEST_TOKEN",
            metrics_map=CustomPlatformMetricsMap(
                views_path="data.stats.0.views",
                likes_path="data.stats.0.likes",
                comments_path="data.stats.0.comments",
                shares_path="data.stats.0.shares",
                followers_path="data.profile.followers",
            ),
        ),
    )

    # 1. Dry-run returns not_connected cleanly without network
    dry_status, dry_metrics = fetch_custom_platform_analytics(cp_cfg, days=28, dry_run=True)
    assert dry_status.connected is False
    assert dry_status.status == "not_connected"
    assert dry_metrics == {}

    # 2. Missing env var degrades gracefully
    monkeypatch.delenv("RUMBLE_TEST_TOKEN", raising=False)
    miss_status, _ = fetch_custom_platform_analytics(cp_cfg, days=28, dry_run=False)
    assert miss_status.connected is False
    assert miss_status.status == "not_connected"

    # 3. Live endpoint call extracts dot-paths and rolls up into Total
    monkeypatch.setenv("RUMBLE_TEST_TOKEN", "rumble-secret-token")

    class FakeHttp:
        def request(self, method: str, url: str, **kwargs: object) -> MagicMock:
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            if "rumble.test" in url:
                resp.json.return_value = payload
            else:
                resp.json.return_value = {}
            return resp

    live_status, live_metrics = fetch_custom_platform_analytics(
        cp_cfg, days=28, http_session=FakeHttp(), dry_run=False
    )
    assert live_status.connected is True
    assert live_status.status == "live"
    assert live_metrics["views"] == 12500
    assert live_metrics["likes"] == 820
    assert live_metrics["interactions"] == 1000
    assert live_metrics["followers"] == 4200

    cfg = load_config(DEFAULT_CONFIG_PATH)
    cfg_with_custom = replace(cfg, custom_platforms=[cp_cfg])
    yt_service, yt_analytics = _make_yt_services(include_analytics=True)

    class MultiFakeHttp:
        def request(self, method: str, url: str, **kwargs: object) -> MagicMock:
            return FakeHttp().request(method, url, **kwargs)

        def get(self, url: str, params: dict | None = None, headers: dict | None = None, timeout: int = 20) -> MagicMock:
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            resp.json.return_value = {}
            return resp

    snap = collect_analytics_snapshot(
        cfg_with_custom,
        date_range="28d",
        dry_run=False,
        youtube_service=yt_service,
        yt_analytics_service=yt_analytics,
        http_session=MultiFakeHttp(),
    )
    assert len(snap["custom_platforms"]) == 1
    assert snap["custom_platforms"][0]["id"] == "rumble_api"
    assert snap["custom_platforms"][0]["kpis"]["views"]["value"] == 12500
    assert any(p["platform"] == "rumble_api" for p in snap["total"]["platform_share"])
    assert (
        snap["total"]["kpis"]["views"]["value"]
        == snap["youtube"]["kpis"]["views"]["value"]
        + snap["instagram"]["kpis"]["views"]["value"]
        + snap["facebook"]["kpis"]["views"]["value"]
        + 12500
    )


def test_meta_4xx_error_includes_code_and_message_without_token_leak(caplog: Any) -> None:
    import logging
    import requests as req_lib

    secret_ig = "EAA" + "SecretIGMetaToken1234567890"
    secret_fb = "EAA" + "SecretFBMetaToken0987654321"

    def _make_400_resp(url: str, payload: dict[str, Any]) -> req_lib.Response:
        resp = req_lib.Response()
        resp.status_code = 400
        resp.reason = "Bad Request"
        resp.url = url
        resp._content = json.dumps(payload).encode("utf-8")
        return resp

    ig_http = MagicMock()
    ig_http.get.return_value = _make_400_resp(
        f"https://graph.facebook.com/v21.0/ig_123?access_token={secret_ig}",
        {
            "error": {
                "message": f"Invalid OAuth access token {secret_ig} for account",
                "type": "OAuthException",
                "code": 190,
                "error_subcode": 463,
            }
        },
    )

    fb_http = MagicMock()
    fb_mock_resp = MagicMock()
    fb_mock_resp.status_code = 400
    fb_mock_resp.json.return_value = {
        "error": {
            "message": "(#100) Tried accessing nonexisting field (fan_count)",
            "type": "OAuthException",
            "code": 100,
        }
    }
    fb_mock_resp.raise_for_status.side_effect = req_lib.HTTPError("400 Client Error: Bad Request")
    fb_http.get.return_value = fb_mock_resp

    with caplog.at_level(logging.DEBUG):
        ig_st, ig_data = fetch_instagram_analytics(
            UploaderConfig(instagram_access_token=secret_ig, instagram_ig_user_id="ig_123"),
            http_session=ig_http,
        )
        fb_st, fb_data = fetch_facebook_analytics(
            UploaderConfig(facebook_access_token=secret_fb, facebook_page_id="fb_456"),
            http_session=fb_http,
        )

    assert ig_data is None
    assert ig_st.connected is False
    assert ig_st.status == "sync_error"
    assert ig_st.error is not None
    assert "code=190" in ig_st.error
    assert "subcode=463" in ig_st.error
    assert "Invalid OAuth access token" in ig_st.error
    assert secret_ig not in ig_st.error

    assert fb_data is None
    assert fb_st.connected is False
    assert fb_st.status == "sync_error"
    assert fb_st.error is not None
    assert "code=100" in fb_st.error
    assert "Tried accessing nonexisting field (fan_count)" in fb_st.error
    assert secret_fb not in fb_st.error

    assert secret_ig not in caplog.text
    assert secret_fb not in caplog.text

