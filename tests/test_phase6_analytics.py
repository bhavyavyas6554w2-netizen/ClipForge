"""Tests for Phase 6 multi-platform analytics (YouTube Studio, Instagram, Facebook, Total)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from clipforge.analytics import (
    collect_analytics_snapshot,
    fetch_custom_platform_analytics,
    generate_demo_analytics_snapshot,
    resolve_dot_path,
)
from clipforge.analytics.server import build_analytics_handler
from clipforge.cli import main as cli_main
from clipforge.config import (
    DEFAULT_CONFIG_PATH,
    CustomPlatformAnalyticsConfig,
    CustomPlatformConfig,
    CustomPlatformMetricsMap,
    load_config,
)


def _make_yt_services() -> tuple[Any, Any]:
    yt_service = MagicMock()
    yt_service.channels.return_value.list.return_value.execute.return_value = {
        "items": [
            {
                "id": "UC_LIVE_TEST",
                "snippet": {"title": "ClipForge Official"},
                "statistics": {
                    "subscriberCount": "51200",
                    "viewCount": "6400000",
                    "videoCount": "210",
                },
            }
        ]
    }
    yt_service.videos.return_value.list.return_value.execute.return_value = {
        "items": [
            {"id": "vid_001", "snippet": {"title": "IShowSpeed Crazy Clutch", "publishedAt": "2026-12-01T07:00:00Z"}}
        ]
    }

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
        elif "estimatedRevenue" in metrics:
            req.execute.return_value = {
                "columnHeaders": [{"name": "estimatedRevenue"}, {"name": "cpm"}, {"name": "monetizedPlaybacks"}],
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
            return _MockResponse({"id": "ig_user_123", "username": "clipforge_ig", "followers_count": 33500, "media_count": 240})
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
            return _MockResponse({"id": "fb_page_456", "name": "ClipForge FB", "followers_count": 28400, "fan_count": 24000})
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


def test_demo_analytics_snapshot_consistency_across_ranges() -> None:
    cfg = load_config(DEFAULT_CONFIG_PATH)
    for date_range, expected_points in [
        ("24h", 24),
        ("7d", 7),
        ("28d", 28),
        ("90d", 90),
        ("365d", 365),
        ("since_published", 180),
    ]:
        snap = generate_demo_analytics_snapshot(cfg=cfg, date_range=date_range)
        assert snap["date_range"] == date_range
        assert len(snap["total"]["daily_series"]) == expected_points
        assert len(snap["youtube"]["daily_series"]) == expected_points
        assert len(snap["instagram"]["daily_series"]) == expected_points
        assert len(snap["facebook"]["daily_series"]) == expected_points

        yt_v = snap["youtube"]["kpis"]["views"]["value"]
        ig_v = snap["instagram"]["kpis"]["views"]["value"]
        fb_v = snap["facebook"]["kpis"]["views"]["value"]
        assert snap["total"]["kpis"]["views"]["value"] == yt_v + ig_v + fb_v
        assert len(snap["youtube"]["realtime"]["hourly_48h"]) == 48
        assert len(snap["youtube"]["audience"]["active_hours_heatmap"]) == 7
        assert len(snap["youtube"]["audience"]["active_hours_heatmap"][0]) == 24
        assert len(snap["youtube"]["device_types"]) >= 3
        assert len(snap["youtube"]["external_sources"]) >= 3
        assert "bell_enabled_pct" in snap["youtube"]["subscriber_notifications"]
        assert len(snap["youtube"]["audience"]["watch_behavior_tiers"]) == 3
        assert len(snap["youtube"]["comments"]) >= 3
        assert len(snap["total"]["source_channels"]) == len([c for c in cfg.channels if c.enabled])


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
    yt_service, yt_analytics = _make_yt_services()
    mock_http = _MockGraphSession()

    snap = collect_analytics_snapshot(
        cfg=cfg,
        date_range="28d",
        dry_run=False,
        youtube_service=yt_service,
        yt_analytics_service=yt_analytics,
        http_session=mock_http,
    )

    assert snap["data_mode"] == "live_api"
    assert snap["connected_sources"]["youtube"]["connected"] is True
    assert snap["connected_sources"]["instagram"]["connected"] is True
    assert snap["connected_sources"]["facebook"]["connected"] is True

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
    out_file = tmp_path / "analytics.json"
    exit_code = cli_main(
        ["analytics-sync", "--range", "7d", "--output", str(out_file), "--dry-run"]
    )
    assert exit_code == 0
    assert out_file.is_file()
    loaded = json.loads(out_file.read_text(encoding="utf-8"))
    assert loaded["date_range"] == "7d"
    assert loaded["data_mode"] == "demo"
    assert loaded["total"]["kpis"]["views"]["value"] > 0

    handler_cls = build_analytics_handler(DEFAULT_CONFIG_PATH)
    assert callable(handler_cls)


def test_custom_platform_analytics_dot_path_and_rollup(tmp_path: Path, monkeypatch: Any) -> None:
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

    # 1. Dry-run returns demo status cleanly without network
    dry_status, dry_metrics = fetch_custom_platform_analytics(cp_cfg, days=28, dry_run=True)
    assert dry_status.connected is False
    assert dry_status.status == "demo"
    assert dry_metrics == {}

    # 2. Missing env var degrades gracefully
    monkeypatch.delenv("RUMBLE_TEST_TOKEN", raising=False)
    miss_status, _ = fetch_custom_platform_analytics(cp_cfg, days=28, dry_run=False)
    assert miss_status.connected is False
    assert miss_status.status == "missing_credentials"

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
    assert live_metrics["views"] == 12500
    assert live_metrics["likes"] == 820
    assert live_metrics["interactions"] == 1000
    assert live_metrics["followers"] == 4200

    cfg = load_config(DEFAULT_CONFIG_PATH)
    cfg_with_custom = replace(cfg, custom_platforms=[cp_cfg])
    yt_service, yt_analytics = _make_yt_services()

    class MultiFakeHttp:
        def request(self, method: str, url: str, **kwargs: object) -> MagicMock:
            return FakeHttp().request(method, url, **kwargs)

        def get(self, url: str, params: dict | None = None, headers: dict | None = None, timeout: int = 20) -> MagicMock:
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            if "graph.facebook.com" in url and "me/accounts" in url:
                resp.json.return_value = {"data": [{"id": "FB_PAGE", "name": "ClipForge Page", "followers_count": 29500, "fan_count": 28400}]}
            elif "graph.facebook.com" in url and "instagram_business_account" in str(params):
                resp.json.return_value = {"instagram_business_account": {"id": "IG_BIZ", "username": "clipforge", "followers_count": 34200, "media_count": 140}}
            elif "graph.facebook.com" in url:
                resp.json.return_value = {"data": []}
            else:
                resp.json.return_value = payload
            return resp

    monkeypatch.setenv("IG_ACCESS_TOKEN", "ig_token")
    monkeypatch.setenv("FB_PAGE_ACCESS_TOKEN", "fb_token")
    monkeypatch.setenv("FB_PAGE_ID", "FB_PAGE")
    monkeypatch.setenv("IG_USER_ID", "IG_BIZ")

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
