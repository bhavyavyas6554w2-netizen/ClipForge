"""Cross-platform live analytics aggregator & honest zero-state snapshot builder."""

from __future__ import annotations

import copy
import json
import logging
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from clipforge.analytics.custom_api import fetch_custom_platform_analytics
from clipforge.analytics.facebook import fetch_facebook_analytics
from clipforge.analytics.instagram import fetch_instagram_analytics
from clipforge.analytics.models import (
    ConnectedSourceStatus,
    SchedulerTelemetrySummary,
    resolve_range_days,
)
from clipforge.analytics.youtube import fetch_youtube_analytics
from clipforge.config import AppConfig
from clipforge.security import redact_secrets

logger = logging.getLogger(__name__)


def _pct_delta(curr: float, prev: float) -> float:
    if prev <= 0:
        return 0.0 if curr <= 0 else 100.0
    return round(((curr - prev) / prev) * 100.0, 1)


def _format_day_label(iso_day: str) -> str:
    try:
        return date.fromisoformat(iso_day[:10]).strftime("%b %d")
    except ValueError:
        return iso_day


def _read_scheduler_telemetry(state_file: Path | None) -> SchedulerTelemetrySummary:
    if state_file is None or not state_file.is_file():
        return SchedulerTelemetrySummary(found=False, total_logged_uploads=0)
    try:
        raw = json.loads(state_file.read_text(encoding="utf-8"))
        by_date = raw.get("uploads_by_date") or {}
        total = 0
        dates: list[str] = []
        platforms: set[str] = set()
        if isinstance(by_date, dict):
            for day_key, entries in by_date.items():
                if isinstance(entries, list) and entries:
                    dates.append(str(day_key))
                    total += len(entries)
                    for e in entries:
                        if isinstance(e, dict):
                            for p in e.get("platforms") or []:
                                platforms.add(str(p))
        last_date = max(dates) if dates else None
        return SchedulerTelemetrySummary(
            found=True,
            total_logged_uploads=total,
            last_upload_date=last_date,
            platforms_active=sorted(platforms),
        )
    except Exception:
        return SchedulerTelemetrySummary(found=False, total_logged_uploads=0)


def _empty_clip_youtube() -> dict[str, Any]:
    return {
        "views": 0,
        "engaged_views": 0,
        "watch_time_hours": 0.0,
        "avg_view_duration_sec": 0.0,
        "avg_pct_viewed": 0.0,
        "viewed_pct": 0.0,
        "swiped_away_pct": 0.0,
        "impressions": 0,
        "ctr_pct": 0.0,
        "likes": 0,
        "dislikes": 0,
        "comments": 0,
        "shares": 0,
        "subs_gained": 0,
        "remixes": 0,
        "retention_curve": [],
    }


def _empty_clip_instagram() -> dict[str, Any]:
    return {
        "views": 0,
        "initial_plays": 0,
        "replays": 0,
        "reach": 0,
        "accounts_engaged": 0,
        "followers_pct": 0.0,
        "non_followers_pct": 0.0,
        "avg_watch_sec": 0.0,
        "watch_time_hours": 0.0,
        "skip_rate_pct": 0.0,
        "likes": 0,
        "comments": 0,
        "shares": 0,
        "saves": 0,
        "profile_visits": 0,
        "follows_from_reel": 0,
    }


def _empty_clip_facebook() -> dict[str, Any]:
    return {
        "views": 0,
        "three_sec_views": 0,
        "one_min_views": 0,
        "reach": 0,
        "followers_reach_pct": 0.0,
        "non_followers_reach_pct": 0.0,
        "avg_watch_sec": 0.0,
        "minutes_viewed": 0.0,
        "reactions": {
            "like": 0,
            "love": 0,
            "haha": 0,
            "wow": 0,
            "sad": 0,
            "angry": 0,
        },
        "comments": 0,
        "shares": 0,
        "saves": 0,
        "net_follows": 0,
        "est_earnings_usd": None,
    }


def create_empty_analytics_snapshot(
    cfg: AppConfig,
    date_range: str | int = "28d",
    scheduler_summary: SchedulerTelemetrySummary | None = None,
    connected_sources: dict[str, dict[str, Any]] | None = None,
    data_mode: str = "not_connected",
) -> dict[str, Any]:
    """Build an honest zero/empty AnalyticsSnapshot with zero fabricated numbers."""
    range_key, days = resolve_range_days(date_range)
    brand = cfg.brand_name or "ClipForge"
    now_iso = datetime.now(timezone.utc).isoformat()

    default_sources = connected_sources or {
        "youtube": ConnectedSourceStatus(connected=False, status="not_connected").to_dict(),
        "instagram": ConnectedSourceStatus(connected=False, status="not_connected").to_dict(),
        "facebook": ConnectedSourceStatus(connected=False, status="not_connected").to_dict(),
    }
    sched = scheduler_summary or _read_scheduler_telemetry(
        cfg.schedule.state_file if cfg.schedule else None
    )

    custom_entries: list[dict[str, Any]] = []
    for cp in cfg.custom_platforms:
        if not cp.enabled:
            continue
        cp_status_dict = default_sources.get(cp.id) or ConnectedSourceStatus(
            connected=False,
            status="not_connected",
            account_name=cp.name,
            account_id=cp.id,
        ).to_dict()
        default_sources[cp.id] = cp_status_dict
        custom_entries.append(
            {
                "id": cp.id,
                "name": cp.name,
                "accent_color": cp.accent_color,
                "connected": bool(cp_status_dict.get("connected", False)),
                "status": str(cp_status_dict.get("status", "not_connected")),
                "error": cp_status_dict.get("error"),
                "endpoint_url": cp.analytics.endpoint_url,
                "metrics_map": asdict(cp.analytics.metrics_map),
                "kpis": {
                    "views": {"value": 0, "previous": 0, "delta_pct": 0.0},
                    "likes": {"value": 0, "previous": 0, "delta_pct": 0.0},
                    "comments": {"value": 0, "previous": 0, "delta_pct": 0.0},
                    "shares": {"value": 0, "previous": 0, "delta_pct": 0.0},
                    "followers": {"value": 0, "previous": 0, "delta_pct": 0.0},
                    "interactions": {"value": 0, "previous": 0, "delta_pct": 0.0},
                },
                "followers_gained": 0,
                "daily_series": [],
            }
        )

    platform_share: list[dict[str, Any]] = [
        {
            "platform": "youtube",
            "label": "YouTube Shorts",
            "views": 0,
            "views_share_pct": 0.0,
            "reach": 0,
            "watch_time_hours": 0.0,
            "interactions": 0,
            "followers_total": 0,
            "followers_gained": 0,
            "engagement_rate_pct": 0.0,
            "avg_watch_seconds": 0.0,
            "hook_hold_pct": 0.0,
            "shares_per_1k": 0.0,
            "estimated_revenue_usd": None,
        },
        {
            "platform": "instagram",
            "label": "Instagram Reels",
            "views": 0,
            "views_share_pct": 0.0,
            "reach": 0,
            "watch_time_hours": 0.0,
            "interactions": 0,
            "followers_total": 0,
            "followers_gained": 0,
            "engagement_rate_pct": 0.0,
            "avg_watch_seconds": 0.0,
            "hook_hold_pct": 0.0,
            "shares_per_1k": 0.0,
            "estimated_revenue_usd": None,
        },
        {
            "platform": "facebook",
            "label": "Facebook Reels",
            "views": 0,
            "views_share_pct": 0.0,
            "reach": 0,
            "watch_time_hours": 0.0,
            "interactions": 0,
            "followers_total": 0,
            "followers_gained": 0,
            "engagement_rate_pct": 0.0,
            "avg_watch_seconds": 0.0,
            "hook_hold_pct": 0.0,
            "shares_per_1k": 0.0,
            "estimated_revenue_usd": None,
        },
    ]
    for cp_entry in custom_entries:
        platform_share.append(
            {
                "platform": cp_entry["id"],
                "label": cp_entry["name"],
                "views": 0,
                "views_share_pct": 0.0,
                "reach": 0,
                "watch_time_hours": 0.0,
                "interactions": 0,
                "followers_total": 0,
                "followers_gained": 0,
                "engagement_rate_pct": 0.0,
                "avg_watch_seconds": 0.0,
                "hook_hold_pct": 0.0,
                "shares_per_1k": 0.0,
                "estimated_revenue_usd": None,
            }
        )

    return {
        "schema_version": "2.0",
        "mode": data_mode,
        "data_mode": data_mode,
        "updated_at": now_iso,
        "generated_at": now_iso,
        "date_range": range_key,
        "days": days,
        "brand_name": brand,
        "notes": [],
        "connected_sources": default_sources,
        "scheduler_state": sched.to_dict(),
        "custom_platforms": custom_entries,
        "total": {
            "kpis": {
                "views": {"value": 0, "previous": 0, "delta_pct": 0.0},
                "reach": {"value": 0, "previous": 0, "delta_pct": 0.0},
                "watch_time_hours": {"value": 0.0, "previous": 0.0, "delta_pct": 0.0},
                "interactions": {"value": 0, "previous": 0, "delta_pct": 0.0},
                "followers_gained": {"value": 0, "previous": 0, "delta_pct": 0.0},
                "engagement_rate_pct": {"value": 0.0, "previous": 0.0, "delta_pct": 0.0},
                "estimated_revenue_usd": {"value": None, "previous": None, "delta_pct": 0.0},
            },
            "daily_series": [],
            "platform_share": platform_share,
            "source_channels": [],
            "slot_performance": [],
            "top_clips": [],
        },
        "youtube": {
            "channel_summary": {
                "subscriber_count": 0,
                "total_channel_views": 0,
                "video_count": 0,
            },
            "kpis": {
                "views": {"value": 0, "previous": 0, "delta_pct": 0.0, "typical_low": 0, "typical_high": 0},
                "watch_time_hours": {"value": 0.0, "previous": 0.0, "delta_pct": 0.0, "typical_low": 0.0, "typical_high": 0.0},
                "subscribers_gained": {
                    "value": 0,
                    "previous": 0,
                    "delta_pct": 0.0,
                    "gained": 0,
                    "lost": 0,
                    "typical_low": 0,
                    "typical_high": 0,
                },
                "estimated_revenue_usd": {"value": None, "previous": None, "delta_pct": 0.0, "rpm_usd": None, "cpm_usd": None},
                "impressions": {"value": 0, "previous": 0, "delta_pct": 0.0},
                "ctr_pct": {"value": 0.0, "previous": 0.0, "delta_pct": 0.0},
            },
            "daily_series": [],
            "realtime": {
                "live_subscribers": 0,
                "views_48h_total": 0,
                "views_60m_total": 0,
                "hourly_48h": [],
                "minute_60m": [],
                "top_48h_content": [],
            },
            "shorts_metrics": {
                "shown_in_feed": 0,
                "viewed_pct": 0.0,
                "swiped_away_pct": 0.0,
                "engaged_views": 0,
                "avg_view_duration_sec": 0.0,
                "avg_percentage_viewed": 0.0,
                "likes": 0,
                "dislikes": 0,
                "like_vs_dislike_pct": 0.0,
                "comments": 0,
                "shares": 0,
                "remixes": 0,
            },
            "reach_funnel": {
                "impressions": 0,
                "ctr_pct": 0.0,
                "views_from_impressions": 0,
                "engaged_views": 0,
                "unique_viewers": 0,
                "avg_views_per_viewer": 0.0,
            },
            "traffic_sources": [],
            "search_terms": [],
            "external_sources": [],
            "playlists_featuring": [],
            "content_suggesting": [],
            "subscriber_notifications": {
                "bell_enabled_pct": 0.0,
                "notification_ctr_pct": 0.0,
                "views_from_notifications": 0,
            },
            "top_remixed": [],
            "device_types": [],
            "comments": [],
            "retention_curve": [],
            "retention_highlights": {
                "intro_3s_pct": 0.0,
                "top_moment_pct": 0.0,
                "top_moment_label": "",
                "drop_point_pct": 0.0,
            },
            "audience": {
                "unique_viewers": 0,
                "returning_viewers": 0,
                "new_viewers": 0,
                "returning_vs_new_series": [],
                "watch_time_subscription": {"subscribed_pct": 0.0, "not_subscribed_pct": 0.0},
                "watch_behavior_tiers": [],
                "what_audience_watches": [],
                "channels_audience_watches": [],
                "active_hours_heatmap": [],
                "peak_window_label": "",
                "age_groups": [],
                "gender": [],
                "top_geographies": [],
                "subtitle_languages": [],
            },
            "research_trends": [],
            "revenue": {
                "monetization_enabled": False,
                "estimated_revenue_usd": None,
                "shorts_feed_ads_usd": None,
                "youtube_premium_usd": None,
                "watch_page_ads_usd": None,
                "fan_funding_usd": None,
                "rpm_usd": None,
                "playback_cpm_usd": None,
                "ypp_progress": {
                    "subscribers_current": 0,
                    "subscribers_target": 1000,
                    "shorts_views_90d": 0,
                    "shorts_views_target": 10000000,
                },
            },
            "content_breakdown": {
                "all": {"count": 0, "views": 0, "watch_time_hours": 0.0, "subs_gained": 0},
                "shorts": {"count": 0, "views": 0, "watch_time_hours": 0.0, "subs_gained": 0},
                "videos": {"count": 0, "views": 0, "watch_time_hours": 0.0, "subs_gained": 0},
            },
        },
        "instagram": {
            "profile_summary": {
                "username": "",
                "followers_count": 0,
                "media_count": 0,
            },
            "kpis": {
                "views": {"value": 0, "previous": 0, "delta_pct": 0.0},
                "accounts_reached": {"value": 0, "previous": 0, "delta_pct": 0.0},
                "accounts_engaged": {"value": 0, "previous": 0, "delta_pct": 0.0},
                "profile_activity": {
                    "value": 0,
                    "previous": 0,
                    "delta_pct": 0.0,
                    "profile_visits": 0,
                    "external_link_taps": 0,
                },
                "followers_gained": {
                    "value": 0,
                    "previous": 0,
                    "delta_pct": 0.0,
                    "follows": 0,
                    "unfollows": 0,
                },
            },
            "daily_series": [],
            "reach_split": {
                "followers_pct": 0.0,
                "non_followers_pct": 0.0,
                "views_followers_pct": 0.0,
                "views_non_followers_pct": 0.0,
            },
            "placement_breakdown": [],
            "reels_metrics": {
                "initial_plays": 0,
                "replays": 0,
                "total_views": 0,
                "avg_watch_time_sec": 0.0,
                "total_watch_time_hours": 0.0,
                "reels_skip_rate_pct": 0.0,
                "likes": 0,
                "comments": 0,
                "shares_sends": 0,
                "saves": 0,
                "sends_per_reach_pct": 0.0,
                "saves_per_reach_pct": 0.0,
            },
            "profile_funnel": {
                "accounts_reached": 0,
                "profile_visits": 0,
                "external_link_taps": 0,
                "follows_from_content": 0,
            },
            "audience": {
                "total_followers": 0,
                "top_cities": [],
                "top_countries": [],
                "age_ranges": [],
                "gender": [],
                "active_hours_by_day": {},
            },
        },
        "facebook": {
            "page_summary": {
                "page_name": "",
                "followers_count": 0,
                "page_likes": 0,
            },
            "kpis": {
                "views": {"value": 0, "previous": 0, "delta_pct": 0.0},
                "reach": {"value": 0, "previous": 0, "delta_pct": 0.0},
                "three_sec_views": {"value": 0, "previous": 0, "delta_pct": 0.0, "rate_pct": 0.0},
                "one_min_views": {"value": 0, "previous": 0, "delta_pct": 0.0},
                "content_interactions": {"value": 0, "previous": 0, "delta_pct": 0.0},
                "net_follows": {
                    "value": 0,
                    "previous": 0,
                    "delta_pct": 0.0,
                    "follows": 0,
                    "unfollows": 0,
                },
                "link_clicks": {"value": 0, "previous": 0, "delta_pct": 0.0},
            },
            "daily_series": [],
            "distribution": {
                "followers_views_pct": 0.0,
                "non_followers_views_pct": 0.0,
                "organic_reach_pct": 0.0,
                "recommended_reels_pct": 0.0,
                "rewatch_ratio": 0.0,
            },
            "reactions_breakdown": {
                "like": 0,
                "love": 0,
                "haha": 0,
                "wow": 0,
                "sad": 0,
                "angry": 0,
                "comments": 0,
                "shares": 0,
                "saves": 0,
            },
            "reels_metrics": {
                "total_views": 0,
                "three_sec_views": 0,
                "three_sec_rate_pct": 0.0,
                "one_min_views": 0,
                "minutes_viewed": 0.0,
                "avg_watch_time_sec": 0.0,
                "share_rate_pct": 0.0,
                "like_rate_pct": 0.0,
                "comment_rate_pct": 0.0,
            },
            "audience": {
                "age_gender": [],
                "top_cities": [],
                "top_countries": [],
                "active_hours_heatmap": [],
            },
            "monetization": {
                "estimated_earnings_usd": None,
                "ads_on_reels_usd": None,
                "in_stream_ads_usd": None,
                "stars_usd": None,
                "bonus_usd": None,
                "eligibility": {
                    "followers_current": 0,
                    "followers_target": 10000,
                    "minutes_viewed_60d": 0,
                    "minutes_target": 600000,
                    "active_videos": 0,
                    "active_videos_target": 5,
                },
            },
        },
    }


def _merge_live_youtube(snapshot: dict[str, Any], yt_raw: dict[str, Any]) -> None:
    """Merge strictly real YouTube Data v3 & Analytics v2 metrics onto snapshot['youtube']."""
    yt = snapshot["youtube"]
    ch_sum = yt_raw.get("channel_summary") or {}
    ch_title = str(ch_sum.get("channel_title") or "YouTube")
    if ch_sum:
        sub_count = int(ch_sum.get("subscriber_count") or 0)
        tot_ch_views = int(ch_sum.get("total_channel_views") or 0)
        vid_count = int(ch_sum.get("video_count") or 0)
        yt["channel_summary"] = {
            "subscriber_count": sub_count,
            "total_channel_views": tot_ch_views,
            "video_count": vid_count,
        }
        yt["realtime"]["live_subscribers"] = sub_count
        yt["revenue"]["ypp_progress"]["subscribers_current"] = sub_count

    note = yt_raw.get("note")
    if note:
        snapshot["notes"].append(str(note))

    recent_videos = yt_raw.get("recent_videos") or []
    daily_rows = yt_raw.get("daily_rows") or []

    if daily_rows:
        merged_daily: list[dict[str, Any]] = []
        total_views = 0
        total_mins = 0.0
        total_subs_gained = 0
        total_subs_lost = 0
        total_likes = 0
        total_dislikes = 0
        total_comments = 0
        total_shares = 0
        dur_sum = 0.0
        dur_count = 0
        pct_sum = 0.0
        pct_count = 0

        for row in daily_rows:
            day_str = str(row.get("day") or "")
            v = int(row.get("views") or 0)
            mins = float(row.get("estimatedMinutesWatched") or 0.0)
            sg = int(row.get("subscribersGained") or 0)
            sl = int(row.get("subscribersLost") or 0)
            avd = float(row.get("averageViewDuration") or 0.0)
            avp = float(row.get("averageViewPercentage") or 0.0)
            if avd > 0:
                dur_sum += avd
                dur_count += 1
            if avp > 0:
                pct_sum += avp
                pct_count += 1

            total_views += v
            total_mins += mins
            total_subs_gained += sg
            total_subs_lost += sl
            total_likes += int(row.get("likes") or 0)
            total_dislikes += int(row.get("dislikes") or 0)
            total_comments += int(row.get("comments") or 0)
            total_shares += int(row.get("shares") or 0)

            merged_daily.append(
                {
                    "date": day_str,
                    "label": _format_day_label(day_str),
                    "views": v,
                    "typical_low": 0,
                    "typical_high": 0,
                    "watch_time_hours": round(mins / 60.0, 1),
                    "subscribers_net": sg - sl,
                    "estimated_revenue_usd": 0.0,
                    "impressions": 0,
                    "ctr_pct": 0.0,
                    "engaged_views": v,
                    "uploads_count": 0,
                }
            )

        prev = yt_raw.get("previous_summary") or {}
        prev_views = int(prev.get("views") or 0)
        prev_watch = round(float(prev.get("estimatedMinutesWatched") or 0.0) / 60.0, 1)
        prev_subs = int(prev.get("subscribersGained") or 0) - int(prev.get("subscribersLost") or 0)

        watch_hrs = round(total_mins / 60.0, 1)
        net_subs = total_subs_gained - total_subs_lost

        yt["daily_series"] = merged_daily
        yt["kpis"]["views"] = {
            "value": total_views,
            "previous": prev_views,
            "delta_pct": _pct_delta(total_views, prev_views),
            "typical_low": 0,
            "typical_high": 0,
        }
        yt["kpis"]["watch_time_hours"] = {
            "value": watch_hrs,
            "previous": prev_watch,
            "delta_pct": _pct_delta(watch_hrs, prev_watch),
            "typical_low": 0.0,
            "typical_high": 0.0,
        }
        yt["kpis"]["subscribers_gained"] = {
            "value": net_subs,
            "previous": prev_subs,
            "delta_pct": _pct_delta(net_subs, prev_subs),
            "gained": total_subs_gained,
            "lost": total_subs_lost,
            "typical_low": 0,
            "typical_high": 0,
        }

        yt["shorts_metrics"]["likes"] = total_likes
        yt["shorts_metrics"]["dislikes"] = total_dislikes
        yt["shorts_metrics"]["like_vs_dislike_pct"] = (
            round((total_likes / (total_likes + total_dislikes)) * 100.0, 1)
            if (total_likes + total_dislikes) > 0
            else 0.0
        )
        yt["shorts_metrics"]["comments"] = total_comments
        yt["shorts_metrics"]["shares"] = total_shares
        yt["shorts_metrics"]["engaged_views"] = total_views
        yt["shorts_metrics"]["avg_view_duration_sec"] = (
            round(dur_sum / dur_count, 1) if dur_count > 0 else 0.0
        )
        yt["shorts_metrics"]["avg_percentage_viewed"] = (
            round(pct_sum / pct_count, 1) if pct_count > 0 else 0.0
        )
    elif recent_videos:
        # Fallback to real YouTube Data API v3 per-video totals grouped by publish date
        by_day: dict[str, dict[str, Any]] = {}
        tot_v = 0
        tot_l = 0
        tot_c = 0
        for v in recent_videos:
            day_str = str(v.get("published_date") or str(v.get("published_at") or "")[:10])
            vv = int(v.get("views") or 0)
            vl = int(v.get("likes") or 0)
            vc = int(v.get("comments") or 0)
            tot_v += vv
            tot_l += vl
            tot_c += vc
            if day_str:
                bucket = by_day.setdefault(
                    day_str,
                    {
                        "date": day_str,
                        "label": _format_day_label(day_str),
                        "views": 0,
                        "typical_low": 0,
                        "typical_high": 0,
                        "watch_time_hours": 0.0,
                        "subscribers_net": 0,
                        "estimated_revenue_usd": 0.0,
                        "impressions": 0,
                        "ctr_pct": 0.0,
                        "engaged_views": 0,
                        "uploads_count": 0,
                    },
                )
                bucket["views"] += vv
                bucket["engaged_views"] += vv
                bucket["uploads_count"] += 1

        yt["daily_series"] = [by_day[k] for k in sorted(by_day)]
        yt["kpis"]["views"]["value"] = tot_v
        yt["shorts_metrics"]["likes"] = tot_l
        yt["shorts_metrics"]["comments"] = tot_c
        yt["shorts_metrics"]["engaged_views"] = tot_v
        yt["shorts_metrics"]["like_vs_dislike_pct"] = 100.0 if tot_l > 0 else 0.0

    # Real video list (Analytics v2 top_video_rows merged with Data API v3 recent_videos)
    video_meta_map: dict[str, dict[str, Any]] = yt_raw.get("video_meta_map") or {}
    top_video_rows = yt_raw.get("top_video_rows") or []
    seen_vids: set[str] = set()
    clip_list = snapshot["total"]["top_clips"]

    for row in top_video_rows:
        vid = str(row.get("video") or "").strip()
        if not vid:
            continue
        seen_vids.add(vid)
        meta = video_meta_map.get(vid, {})
        views = int(row.get("views") or meta.get("views") or 0)
        mins = float(row.get("estimatedMinutesWatched") or 0.0)
        likes = int(row.get("likes") or meta.get("likes") or 0)
        comments = int(row.get("comments") or meta.get("comments") or 0)
        shares = int(row.get("shares") or 0)
        subs_g = int(row.get("subscribersGained") or 0)
        clip_list.append(
            {
                "clip_id": vid,
                "title": str(meta.get("title") or vid),
                "description": str(meta.get("description") or ""),
                "visibility": str(meta.get("visibility") or "public"),
                "playlists": [],
                "source_channel": ch_title,
                "published_at": str(meta.get("published_at") or ""),
                "duration_seconds": int(meta.get("duration_seconds") or 0),
                "upload_slot": "",
                "source_pool": "Cclips",
                "facecam_layout": "",
                "subtitle_font": "",
                "total_views": views,
                "total_reach": 0,
                "total_interactions": likes + comments + shares,
                "best_platform": "youtube",
                "youtube": {
                    **_empty_clip_youtube(),
                    "views": views,
                    "engaged_views": views,
                    "watch_time_hours": round(mins / 60.0, 1),
                    "avg_view_duration_sec": round(float(row.get("averageViewDuration") or 0.0), 1),
                    "avg_pct_viewed": round(float(row.get("averageViewPercentage") or 0.0), 1),
                    "likes": likes,
                    "comments": comments,
                    "shares": shares,
                    "subs_gained": subs_g,
                },
                "instagram": _empty_clip_instagram(),
                "facebook": _empty_clip_facebook(),
            }
        )

    for v in recent_videos:
        vid = str(v.get("video_id") or "").strip()
        if not vid or vid in seen_vids:
            continue
        seen_vids.add(vid)
        views = int(v.get("views") or 0)
        likes = int(v.get("likes") or 0)
        comments = int(v.get("comments") or 0)
        clip_list.append(
            {
                "clip_id": vid,
                "title": str(v.get("title") or vid),
                "description": str(v.get("description") or ""),
                "visibility": str(v.get("visibility") or "public"),
                "playlists": [],
                "source_channel": ch_title,
                "published_at": str(v.get("published_at") or ""),
                "duration_seconds": int(v.get("duration_seconds") or 0),
                "upload_slot": "",
                "source_pool": "Cclips",
                "facecam_layout": "",
                "subtitle_font": "",
                "total_views": views,
                "total_reach": 0,
                "total_interactions": likes + comments,
                "best_platform": "youtube",
                "youtube": {
                    **_empty_clip_youtube(),
                    "views": views,
                    "engaged_views": views,
                    "likes": likes,
                    "comments": comments,
                },
                "instagram": _empty_clip_instagram(),
                "facebook": _empty_clip_facebook(),
            }
        )

    yt_video_count = len([c for c in clip_list if c["youtube"]["views"] > 0 or c["best_platform"] == "youtube"])
    yt["content_breakdown"]["all"] = {
        "count": yt_video_count,
        "views": int(yt["kpis"]["views"]["value"]),
        "watch_time_hours": float(yt["kpis"]["watch_time_hours"]["value"]),
        "subs_gained": int(yt["kpis"]["subscribers_gained"]["value"]),
    }
    shorts_count = len([c for c in clip_list if c["best_platform"] == "youtube" and 0 < c["duration_seconds"] <= 60])
    yt["content_breakdown"]["shorts"] = {
        "count": shorts_count,
        "views": int(yt["kpis"]["views"]["value"]) if shorts_count == yt_video_count else sum(
            c["youtube"]["views"] for c in clip_list if c["best_platform"] == "youtube" and 0 < c["duration_seconds"] <= 60
        ),
        "watch_time_hours": float(yt["kpis"]["watch_time_hours"]["value"]),
        "subs_gained": int(yt["kpis"]["subscribers_gained"]["value"]),
    }

    traffic_rows = yt_raw.get("traffic_rows") or []
    if traffic_rows:
        tot_t = sum(int(r.get("views") or 0) for r in traffic_rows) or 1
        yt["traffic_sources"] = [
            {
                "source": str(r.get("insightTrafficSourceType") or "OTHER").replace("_", " ").title(),
                "views": int(r.get("views") or 0),
                "share_pct": round((int(r.get("views") or 0) / tot_t) * 100.0, 1),
                "avg_duration_sec": round(
                    (float(r.get("estimatedMinutesWatched") or 0.0) * 60.0)
                    / max(1, int(r.get("views") or 0)),
                    1,
                ),
            }
            for r in traffic_rows[:6]
        ]

    search_rows = yt_raw.get("search_rows") or []
    if search_rows:
        tot_s = sum(int(r.get("views") or 0) for r in search_rows) or 1
        yt["search_terms"] = [
            {
                "term": str(r.get("insightTrafficSourceDetail") or ""),
                "views": int(r.get("views") or 0),
                "share_pct": round((int(r.get("views") or 0) / tot_s) * 100.0, 1),
            }
            for r in search_rows[:10]
            if r.get("insightTrafficSourceDetail")
        ]

    geo_rows = yt_raw.get("geography_rows") or []
    if geo_rows:
        tot_g = sum(int(r.get("views") or 0) for r in geo_rows) or 1
        tot_gm = sum(float(r.get("estimatedMinutesWatched") or 0.0) for r in geo_rows) or 1.0
        yt["audience"]["top_geographies"] = [
            {
                "country": str(r.get("country") or "XX"),
                "code": str(r.get("country") or "XX"),
                "views_pct": round((int(r.get("views") or 0) / tot_g) * 100.0, 1),
                "watch_time_pct": round(
                    (float(r.get("estimatedMinutesWatched") or 0.0) / tot_gm) * 100.0, 1
                ),
            }
            for r in geo_rows[:6]
        ]

    sub_rows = yt_raw.get("subscribed_status_rows") or []
    if sub_rows:
        sub_mins = 0.0
        unsub_mins = 0.0
        for sr in sub_rows:
            st = str(sr.get("subscribedStatus") or "").upper()
            mins = float(sr.get("estimatedMinutesWatched") or 0.0)
            if st == "SUBSCRIBED":
                sub_mins += mins
            elif st == "UNSUBSCRIBED":
                unsub_mins += mins
        tot_sm = sub_mins + unsub_mins
        if tot_sm > 0:
            sub_pct = round((sub_mins / tot_sm) * 100.0, 1)
            yt["audience"]["watch_time_subscription"] = {
                "subscribed_pct": sub_pct,
                "not_subscribed_pct": round(100.0 - sub_pct, 1),
            }

    rev_sum = yt_raw.get("revenue_summary") or {}
    if rev_sum and "estimatedRevenue" in rev_sum and rev_sum.get("estimatedRevenue") is not None:
        rev_val = round(float(rev_sum.get("estimatedRevenue") or 0.0), 2)
        cpm_val = (
            round(float(rev_sum["cpm"]), 2)
            if rev_sum.get("cpm") is not None
            else None
        )
        yt["revenue"]["monetization_enabled"] = True
        yt["revenue"]["estimated_revenue_usd"] = rev_val
        yt["revenue"]["playback_cpm_usd"] = cpm_val
        yt["kpis"]["estimated_revenue_usd"]["value"] = rev_val
        yt["kpis"]["estimated_revenue_usd"]["cpm_usd"] = cpm_val
        yt_v = int(yt["kpis"]["views"]["value"])
        if yt_v > 0:
            rpm = round((rev_val / yt_v) * 1000.0, 2)
            yt["revenue"]["rpm_usd"] = rpm
            yt["kpis"]["estimated_revenue_usd"]["rpm_usd"] = rpm


def _merge_live_instagram(snapshot: dict[str, Any], ig_raw: dict[str, Any]) -> None:
    """Merge strictly real Meta Graph API Instagram Insights onto snapshot['instagram']."""
    ig = snapshot["instagram"]
    prof = ig_raw.get("profile_summary") or {}
    username = str(prof.get("username") or "")
    if prof:
        followers = int(prof.get("followers_count") or 0)
        ig["profile_summary"] = {
            "username": username,
            "followers_count": followers,
            "media_count": int(prof.get("media_count") or 0),
        }
        ig["audience"]["total_followers"] = followers

    # Daily series from account_daily insights
    daily_by_date: dict[str, dict[str, Any]] = {}
    for entry in ig_raw.get("account_daily") or []:
        m_name = str(entry.get("name") or "")
        for val_obj in entry.get("values") or []:
            end_time = str(val_obj.get("end_time") or "")
            day_str = end_time[:10]
            if not day_str:
                continue
            bucket = daily_by_date.setdefault(
                day_str,
                {
                    "date": day_str,
                    "label": _format_day_label(day_str),
                    "views": 0,
                    "reach": 0,
                    "accounts_engaged": 0,
                    "follows": 0,
                    "unfollows": 0,
                    "net_follows": 0,
                    "profile_visits": 0,
                },
            )
            num_val = int(val_obj.get("value") or 0) if isinstance(val_obj.get("value"), (int, float)) else 0
            if m_name == "reach":
                bucket["reach"] = num_val
            elif m_name == "follower_count":
                bucket["follows"] = num_val
                bucket["net_follows"] = num_val
            elif m_name == "profile_views":
                bucket["profile_visits"] = num_val

    reels = ig_raw.get("reels") or []
    reels_views_sum = 0
    reels_reach_sum = 0
    tot_likes = 0
    tot_comments = 0
    tot_saves = 0
    tot_shares = 0
    total_watch_ms = 0.0
    avg_watch_ms_vals: list[float] = []
    skip_vals: list[float] = []

    for r in reels:
        m = r.get("metrics") or {}
        rv = int(m.get("views") or m.get("plays") or 0)
        rr = int(m.get("reach") or 0)
        rl = int(r.get("like_count") or m.get("likes") or 0)
        rc = int(r.get("comments_count") or m.get("comments") or 0)
        rsave = int(m.get("saved") or 0)
        rshare = int(m.get("shares") or 0)
        reels_views_sum += rv
        reels_reach_sum += rr
        tot_likes += rl
        tot_comments += rc
        tot_saves += rsave
        tot_shares += rshare
        if m.get("ig_reels_video_view_total_time") is not None:
            total_watch_ms += float(m["ig_reels_video_view_total_time"])
        if m.get("ig_reels_avg_watch_time") is not None:
            avg_watch_ms_vals.append(float(m["ig_reels_avg_watch_time"]))
        if m.get("reels_skip_rate") is not None:
            skip_vals.append(float(m["reels_skip_rate"]))

        ts = str(r.get("timestamp") or "")
        day_str = ts[:10]
        if day_str and rv > 0:
            bucket = daily_by_date.setdefault(
                day_str,
                {
                    "date": day_str,
                    "label": _format_day_label(day_str),
                    "views": 0,
                    "reach": 0,
                    "accounts_engaged": 0,
                    "follows": 0,
                    "unfollows": 0,
                    "net_follows": 0,
                    "profile_visits": 0,
                },
            )
            bucket["views"] += rv

        caption = str(r.get("caption") or "").strip()
        title_line = caption.splitlines()[0][:80] if caption else f"Instagram Reel {r.get('media_id', '')}"
        snapshot["total"]["top_clips"].append(
            {
                "clip_id": str(r.get("media_id") or ""),
                "title": title_line,
                "description": caption,
                "visibility": "public",
                "playlists": [],
                "source_channel": username or "Instagram",
                "published_at": ts,
                "duration_seconds": 0,
                "upload_slot": "",
                "source_pool": "Cclips",
                "facecam_layout": "",
                "subtitle_font": "",
                "total_views": rv,
                "total_reach": rr,
                "total_interactions": rl + rc + rsave + rshare,
                "best_platform": "instagram",
                "youtube": _empty_clip_youtube(),
                "instagram": {
                    **_empty_clip_instagram(),
                    "views": rv,
                    "initial_plays": rv,
                    "reach": rr,
                    "accounts_engaged": rl + rc + rsave + rshare,
                    "avg_watch_sec": round(float(m.get("ig_reels_avg_watch_time") or 0.0) / 1000.0, 1),
                    "skip_rate_pct": round(float(m.get("reels_skip_rate") or 0.0), 1),
                    "likes": rl,
                    "comments": rc,
                    "shares": rshare,
                    "saves": rsave,
                },
                "facebook": _empty_clip_facebook(),
            }
        )

    ig["daily_series"] = [daily_by_date[k] for k in sorted(daily_by_date)]

    totals = ig_raw.get("account_totals") or {}
    views = int(totals.get("views") or reels_views_sum or 0)
    reach = int(totals.get("reach") or reels_reach_sum or 0)
    engaged = int(totals.get("accounts_engaged") or (tot_likes + tot_comments + tot_saves + tot_shares))
    p_visits = int(totals.get("profile_views") or 0)
    link_taps = int(totals.get("website_clicks") or 0)
    follows = int(totals.get("follows_and_unfollows") or sum(d["follows"] for d in ig["daily_series"]))

    ig["kpis"]["views"]["value"] = views
    ig["kpis"]["accounts_reached"]["value"] = reach
    ig["kpis"]["accounts_engaged"]["value"] = engaged
    ig["kpis"]["profile_activity"]["value"] = p_visits + link_taps
    ig["kpis"]["profile_activity"]["profile_visits"] = p_visits
    ig["kpis"]["profile_activity"]["external_link_taps"] = link_taps
    ig["kpis"]["followers_gained"]["value"] = follows
    ig["kpis"]["followers_gained"]["follows"] = follows

    ig["profile_funnel"] = {
        "accounts_reached": reach,
        "profile_visits": p_visits,
        "external_link_taps": link_taps,
        "follows_from_content": follows,
    }

    ig["reels_metrics"]["total_views"] = views or reels_views_sum
    ig["reels_metrics"]["initial_plays"] = reels_views_sum
    ig["reels_metrics"]["likes"] = tot_likes
    ig["reels_metrics"]["comments"] = tot_comments
    ig["reels_metrics"]["saves"] = tot_saves
    ig["reels_metrics"]["shares_sends"] = tot_shares
    ig["reels_metrics"]["total_watch_time_hours"] = round(total_watch_ms / 3_600_000.0, 1)
    if avg_watch_ms_vals:
        ig["reels_metrics"]["avg_watch_time_sec"] = round(
            (sum(avg_watch_ms_vals) / len(avg_watch_ms_vals)) / 1000.0, 1
        )
    if skip_vals:
        ig["reels_metrics"]["reels_skip_rate_pct"] = round(sum(skip_vals) / len(skip_vals), 1)
    if reach > 0:
        ig["reels_metrics"]["sends_per_reach_pct"] = round((tot_shares / reach) * 100.0, 2)
        ig["reels_metrics"]["saves_per_reach_pct"] = round((tot_saves / reach) * 100.0, 2)


def _merge_live_facebook(snapshot: dict[str, Any], fb_raw: dict[str, Any]) -> None:
    """Merge strictly real Meta Graph API Facebook Page & Reels Insights onto snapshot['facebook']."""
    fb = snapshot["facebook"]
    ps = fb_raw.get("page_summary") or {}
    page_name = str(ps.get("page_name") or "")
    if ps:
        followers = int(ps.get("followers_count") or 0)
        fb["page_summary"] = {
            "page_name": page_name,
            "followers_count": followers,
            "page_likes": int(ps.get("page_likes") or 0),
        }
        fb["monetization"]["eligibility"]["followers_current"] = followers

    daily_by_date: dict[str, dict[str, Any]] = {}
    for entry in fb_raw.get("page_insights") or []:
        m_name = str(entry.get("name") or "")
        for val_obj in entry.get("values") or []:
            day_str = str(val_obj.get("end_time") or "")[:10]
            if not day_str:
                continue
            bucket = daily_by_date.setdefault(
                day_str,
                {
                    "date": day_str,
                    "label": _format_day_label(day_str),
                    "views": 0,
                    "three_sec_views": 0,
                    "reach": 0,
                    "interactions": 0,
                    "net_follows": 0,
                },
            )
            raw_v = val_obj.get("value")
            num_val = int(raw_v) if isinstance(raw_v, (int, float)) else 0
            if m_name == "page_video_views":
                bucket["views"] = num_val
            elif m_name == "page_impressions_unique":
                bucket["reach"] = num_val
            elif m_name == "page_post_engagements":
                bucket["interactions"] = num_val
            elif m_name == "page_follows":
                bucket["net_follows"] = num_val

    reels = fb_raw.get("reels") or []
    tot_v = 0
    tot_u = 0
    tot_3s = 0
    tot_60s = 0
    tot_watch_ms = 0.0
    rx_totals = {"like": 0, "love": 0, "haha": 0, "wow": 0, "sad": 0, "angry": 0}

    for reel in reels:
        ins = reel.get("insights") or {}
        rv = int(ins.get("total_video_views") or 0)
        ru = int(ins.get("total_video_views_unique") or 0)
        r3s = int(ins.get("total_video_3s_views") or 0)
        r60s = int(ins.get("total_video_60s_views") or 0)
        rt_ms = float(ins.get("total_video_view_total_time") or 0.0)
        r_avg_ms = float(ins.get("total_video_avg_time_watched") or 0.0)

        tot_v += rv
        tot_u += ru
        tot_3s += r3s
        tot_60s += r60s
        tot_watch_ms += rt_ms

        raw_rx = ins.get("total_video_reactions_by_type_total")
        reel_rx = {"like": 0, "love": 0, "haha": 0, "wow": 0, "sad": 0, "angry": 0}
        if isinstance(raw_rx, dict):
            for k in reel_rx:
                cnt = int(raw_rx.get(k) or 0)
                reel_rx[k] = cnt
                rx_totals[k] += cnt

        created = str(reel.get("created_time") or "")
        day_str = created[:10]
        if day_str and rv > 0:
            bucket = daily_by_date.setdefault(
                day_str,
                {
                    "date": day_str,
                    "label": _format_day_label(day_str),
                    "views": 0,
                    "three_sec_views": 0,
                    "reach": 0,
                    "interactions": 0,
                    "net_follows": 0,
                },
            )
            if bucket["views"] == 0:
                bucket["views"] += rv
            bucket["three_sec_views"] += r3s

        desc = str(reel.get("description") or "").strip()
        title_line = desc.splitlines()[0][:80] if desc else f"Facebook Reel {reel.get('video_id', '')}"
        rx_sum = sum(reel_rx.values())
        snapshot["total"]["top_clips"].append(
            {
                "clip_id": str(reel.get("video_id") or ""),
                "title": title_line,
                "description": desc,
                "visibility": "public",
                "playlists": [],
                "source_channel": page_name or "Facebook",
                "published_at": created,
                "duration_seconds": int(round(float(reel.get("length") or 0))),
                "upload_slot": "",
                "source_pool": "Cclips",
                "facecam_layout": "",
                "subtitle_font": "",
                "total_views": rv,
                "total_reach": ru,
                "total_interactions": rx_sum,
                "best_platform": "facebook",
                "youtube": _empty_clip_youtube(),
                "instagram": _empty_clip_instagram(),
                "facebook": {
                    **_empty_clip_facebook(),
                    "views": rv,
                    "three_sec_views": r3s,
                    "one_min_views": r60s,
                    "reach": ru,
                    "avg_watch_sec": round(r_avg_ms / 1000.0, 1),
                    "minutes_viewed": round(rt_ms / 60_000.0, 1),
                    "reactions": reel_rx,
                },
            }
        )

    fb["daily_series"] = [daily_by_date[k] for k in sorted(daily_by_date)]
    daily_views = sum(d["views"] for d in fb["daily_series"])
    daily_reach = sum(d["reach"] for d in fb["daily_series"])
    daily_inter = sum(d["interactions"] for d in fb["daily_series"])
    daily_follows = sum(d["net_follows"] for d in fb["daily_series"])

    eff_views = tot_v or daily_views
    eff_reach = tot_u or daily_reach
    rx_total_sum = sum(rx_totals.values())
    eff_inter = daily_inter or rx_total_sum

    fb["kpis"]["views"]["value"] = eff_views
    fb["kpis"]["reach"]["value"] = eff_reach
    fb["kpis"]["three_sec_views"]["value"] = tot_3s
    fb["kpis"]["three_sec_views"]["rate_pct"] = (
        round((tot_3s / eff_views) * 100.0, 1) if eff_views > 0 else 0.0
    )
    fb["kpis"]["one_min_views"]["value"] = tot_60s
    fb["kpis"]["content_interactions"]["value"] = eff_inter
    fb["kpis"]["net_follows"]["value"] = daily_follows
    fb["kpis"]["net_follows"]["follows"] = max(0, daily_follows)

    fb["reactions_breakdown"].update(rx_totals)
    fb["reels_metrics"]["total_views"] = eff_views
    fb["reels_metrics"]["three_sec_views"] = tot_3s
    fb["reels_metrics"]["three_sec_rate_pct"] = fb["kpis"]["three_sec_views"]["rate_pct"]
    fb["reels_metrics"]["one_min_views"] = tot_60s
    mins_viewed = round(tot_watch_ms / 60_000.0, 1)
    fb["reels_metrics"]["minutes_viewed"] = mins_viewed
    fb["monetization"]["eligibility"]["minutes_viewed_60d"] = int(round(mins_viewed))
    fb["monetization"]["eligibility"]["active_videos"] = len(reels)


def _merge_live_custom_platforms(
    snapshot: dict[str, Any],
    custom_results: list[tuple[str, ConnectedSourceStatus, dict[str, Any]]],
) -> None:
    """Overlay live custom API metrics onto snapshot['custom_platforms'] and connected_sources."""
    by_id = {c["id"]: c for c in (snapshot.get("custom_platforms") or [])}
    for cp_id, status_obj, metrics in custom_results:
        snapshot["connected_sources"][cp_id] = status_obj.to_dict()
        entry = by_id.get(cp_id)
        if not entry:
            continue
        entry["connected"] = status_obj.connected
        entry["status"] = status_obj.status
        entry["error"] = status_obj.error
        if metrics:
            views = int(metrics.get("views") or 0)
            likes = int(metrics.get("likes") or 0)
            comments = int(metrics.get("comments") or 0)
            shares = int(metrics.get("shares") or 0)
            followers = int(metrics.get("followers") or 0)
            inter = int(metrics.get("interactions") or (likes + comments + shares))
            entry["kpis"]["views"]["value"] = views
            entry["kpis"]["likes"]["value"] = likes
            entry["kpis"]["comments"]["value"] = comments
            entry["kpis"]["shares"]["value"] = shares
            entry["kpis"]["followers"]["value"] = followers
            entry["kpis"]["interactions"]["value"] = inter


def _recompute_total_rollup(snapshot: dict[str, Any]) -> None:
    """Recompute Total KPIs, daily_series & platform_share strictly from real merged platform data."""
    yt = snapshot["youtube"]
    ig = snapshot["instagram"]
    fb = snapshot["facebook"]
    total = snapshot["total"]
    custom_list = snapshot.get("custom_platforms") or []

    # Sort top_clips by total_views descending
    total["top_clips"].sort(key=lambda c: int(c.get("total_views") or 0), reverse=True)

    # Merge daily_series across YouTube, Instagram, Facebook
    yt_by_d = {d["date"]: d for d in yt.get("daily_series") or [] if d.get("date")}
    ig_by_d = {d["date"]: d for d in ig.get("daily_series") or [] if d.get("date")}
    fb_by_d = {d["date"]: d for d in fb.get("daily_series") or [] if d.get("date")}
    all_dates = sorted(set(yt_by_d) | set(ig_by_d) | set(fb_by_d))
    total["daily_series"] = [
        {
            "date": d,
            "label": _format_day_label(d),
            "total_views": int(yt_by_d.get(d, {}).get("views", 0))
            + int(ig_by_d.get(d, {}).get("views", 0))
            + int(fb_by_d.get(d, {}).get("views", 0)),
            "youtube_views": int(yt_by_d.get(d, {}).get("views", 0)),
            "instagram_views": int(ig_by_d.get(d, {}).get("views", 0)),
            "facebook_views": int(fb_by_d.get(d, {}).get("views", 0)),
            "total_reach": int(ig_by_d.get(d, {}).get("reach", 0))
            + int(fb_by_d.get(d, {}).get("reach", 0)),
            "youtube_reach": 0,
            "instagram_reach": int(ig_by_d.get(d, {}).get("reach", 0)),
            "facebook_reach": int(fb_by_d.get(d, {}).get("reach", 0)),
            "total_watch_hours": round(float(yt_by_d.get(d, {}).get("watch_time_hours", 0.0)), 1),
            "youtube_watch_hours": round(float(yt_by_d.get(d, {}).get("watch_time_hours", 0.0)), 1),
            "instagram_watch_hours": 0.0,
            "facebook_watch_hours": 0.0,
            "total_interactions": int(ig_by_d.get(d, {}).get("accounts_engaged", 0))
            + int(fb_by_d.get(d, {}).get("interactions", 0)),
            "youtube_interactions": 0,
            "instagram_interactions": int(ig_by_d.get(d, {}).get("accounts_engaged", 0)),
            "facebook_interactions": int(fb_by_d.get(d, {}).get("interactions", 0)),
            "total_followers_gained": int(yt_by_d.get(d, {}).get("subscribers_net", 0))
            + int(ig_by_d.get(d, {}).get("net_follows", 0))
            + int(fb_by_d.get(d, {}).get("net_follows", 0)),
            "youtube_subs_gained": int(yt_by_d.get(d, {}).get("subscribers_net", 0)),
            "instagram_followers_gained": int(ig_by_d.get(d, {}).get("net_follows", 0)),
            "facebook_followers_gained": int(fb_by_d.get(d, {}).get("net_follows", 0)),
        }
        for d in all_dates
    ]

    yt_views = int(yt["kpis"]["views"]["value"])
    ig_views = int(ig["kpis"]["views"]["value"])
    fb_views = int(fb["kpis"]["views"]["value"])
    custom_views = sum(int((c.get("kpis") or {}).get("views", {}).get("value") or 0) for c in custom_list)
    tot_views = yt_views + ig_views + fb_views + custom_views

    yt_reach = int(yt["reach_funnel"]["unique_viewers"])
    ig_reach = int(ig["kpis"]["accounts_reached"]["value"])
    fb_reach = int(fb["kpis"]["reach"]["value"])
    tot_reach = yt_reach + ig_reach + fb_reach

    yt_watch = float(yt["kpis"]["watch_time_hours"]["value"])
    ig_watch = float(ig["reels_metrics"]["total_watch_time_hours"])
    fb_watch = round(float(fb["reels_metrics"]["minutes_viewed"]) / 60.0, 1)
    tot_watch = round(yt_watch + ig_watch + fb_watch, 1)

    yt_inter = (
        int(yt["shorts_metrics"]["likes"])
        + int(yt["shorts_metrics"]["comments"])
        + int(yt["shorts_metrics"]["shares"])
    )
    ig_inter = int(ig["kpis"]["accounts_engaged"]["value"])
    fb_inter = int(fb["kpis"]["content_interactions"]["value"])
    custom_inter = sum(
        int((c.get("kpis") or {}).get("interactions", {}).get("value") or 0) for c in custom_list
    )
    tot_inter = yt_inter + ig_inter + fb_inter + custom_inter

    yt_sub_gain = int(yt["kpis"]["subscribers_gained"]["value"])
    ig_fol_gain = int(ig["kpis"]["followers_gained"]["value"])
    fb_fol_gain = int(fb["kpis"]["net_follows"]["value"])
    custom_fol_gain = sum(int(c.get("followers_gained") or 0) for c in custom_list)
    tot_fol_gain = yt_sub_gain + ig_fol_gain + fb_fol_gain + custom_fol_gain

    yt_rev = yt["kpis"]["estimated_revenue_usd"]["value"]
    fb_rev = fb["monetization"]["estimated_earnings_usd"]
    has_rev = yt_rev is not None or fb_rev is not None
    tot_rev = round(float(yt_rev or 0.0) + float(fb_rev or 0.0), 2) if has_rev else None

    total["kpis"]["views"]["value"] = tot_views
    total["kpis"]["reach"]["value"] = tot_reach
    total["kpis"]["watch_time_hours"]["value"] = tot_watch
    total["kpis"]["interactions"]["value"] = tot_inter
    total["kpis"]["followers_gained"]["value"] = tot_fol_gain
    total["kpis"]["engagement_rate_pct"]["value"] = (
        round((tot_inter / tot_views) * 100.0, 2) if tot_views > 0 else 0.0
    )
    total["kpis"]["estimated_revenue_usd"]["value"] = tot_rev

    base_shares = []
    for entry in total["platform_share"]:
        if entry["platform"] == "youtube":
            entry["views"] = yt_views
            entry["views_share_pct"] = round((yt_views / tot_views) * 100.0, 1) if tot_views > 0 else 0.0
            entry["reach"] = yt_reach
            entry["watch_time_hours"] = yt_watch
            entry["interactions"] = yt_inter
            entry["followers_total"] = yt["channel_summary"]["subscriber_count"]
            entry["followers_gained"] = yt_sub_gain
            entry["engagement_rate_pct"] = round((yt_inter / yt_views) * 100.0, 2) if yt_views > 0 else 0.0
            entry["avg_watch_seconds"] = float(yt["shorts_metrics"]["avg_view_duration_sec"])
            entry["shares_per_1k"] = (
                round((int(yt["shorts_metrics"]["shares"]) / yt_views) * 1000.0, 1)
                if yt_views > 0
                else 0.0
            )
            entry["estimated_revenue_usd"] = yt_rev
            base_shares.append(entry)
        elif entry["platform"] == "instagram":
            entry["views"] = ig_views
            entry["views_share_pct"] = round((ig_views / tot_views) * 100.0, 1) if tot_views > 0 else 0.0
            entry["reach"] = ig_reach
            entry["watch_time_hours"] = ig_watch
            entry["interactions"] = ig_inter
            entry["followers_total"] = ig["profile_summary"]["followers_count"]
            entry["followers_gained"] = ig_fol_gain
            entry["engagement_rate_pct"] = (
                round((ig_inter / ig_reach) * 100.0, 2) if ig_reach > 0 else 0.0
            )
            entry["avg_watch_seconds"] = float(ig["reels_metrics"]["avg_watch_time_sec"])
            entry["shares_per_1k"] = (
                round((int(ig["reels_metrics"]["shares_sends"]) / ig_views) * 1000.0, 1)
                if ig_views > 0
                else 0.0
            )
            base_shares.append(entry)
        elif entry["platform"] == "facebook":
            entry["views"] = fb_views
            entry["views_share_pct"] = round((fb_views / tot_views) * 100.0, 1) if tot_views > 0 else 0.0
            entry["reach"] = fb_reach
            entry["watch_time_hours"] = fb_watch
            entry["interactions"] = fb_inter
            entry["followers_total"] = fb["page_summary"]["followers_count"]
            entry["followers_gained"] = fb_fol_gain
            entry["engagement_rate_pct"] = (
                round((fb_inter / fb_views) * 100.0, 2) if fb_views > 0 else 0.0
            )
            entry["hook_hold_pct"] = float(fb["reels_metrics"]["three_sec_rate_pct"])
            entry["estimated_revenue_usd"] = fb_rev
            base_shares.append(entry)

    for cp in custom_list:
        cp_kpis = cp.get("kpis") or {}
        cv = int((cp_kpis.get("views") or {}).get("value") or 0)
        ci = int((cp_kpis.get("interactions") or {}).get("value") or 0)
        cf = int((cp_kpis.get("followers") or {}).get("value") or 0)
        cs = int((cp_kpis.get("shares") or {}).get("value") or 0)
        base_shares.append(
            {
                "platform": cp["id"],
                "label": cp["name"],
                "views": cv,
                "views_share_pct": round((cv / tot_views) * 100.0, 1) if tot_views > 0 else 0.0,
                "reach": 0,
                "watch_time_hours": 0.0,
                "interactions": ci,
                "followers_total": cf,
                "followers_gained": int(cp.get("followers_gained") or 0),
                "engagement_rate_pct": round((ci / cv) * 100.0, 2) if cv > 0 else 0.0,
                "avg_watch_seconds": 0.0,
                "hook_hold_pct": 0.0,
                "shares_per_1k": round((cs / cv) * 1000.0, 1) if cv > 0 else 0.0,
                "estimated_revenue_usd": None,
            }
        )

    total["platform_share"] = base_shares


def collect_analytics_snapshot(
    cfg: AppConfig,
    date_range: str | int = "28d",
    dry_run: bool = False,
    youtube_service: Any | None = None,
    yt_analytics_service: Any | None = None,
    http_session: Any | None = None,
    allow_interactive_oauth: bool = False,
) -> dict[str, Any]:
    """Collect 100% real multi-platform analytics (or honest empty zero-state when unconfigured)."""
    range_key, days = resolve_range_days(date_range)
    sched_summary = _read_scheduler_telemetry(cfg.schedule.state_file if cfg.schedule else None)

    if dry_run or cfg.uploader is None:
        return create_empty_analytics_snapshot(
            cfg=cfg,
            date_range=range_key,
            scheduler_summary=sched_summary,
            data_mode="not_connected",
        )

    def _safe_fetch_platform(label: str, fn: Any, *f_args: Any, **f_kwargs: Any) -> tuple[ConnectedSourceStatus, dict[str, Any] | None]:
        try:
            return fn(*f_args, **f_kwargs)
        except Exception as exc:
            logger.warning("%s analytics fetch crashed safely: %s", label, redact_secrets(str(exc)))
            return (
                ConnectedSourceStatus(
                    connected=False,
                    status="sync_error",
                    error=redact_secrets(str(exc)),
                ),
                None,
            )

    yt_status, yt_raw = _safe_fetch_platform(
        "YouTube",
        fetch_youtube_analytics,
        uploader_cfg=cfg.uploader,
        days=days,
        youtube_service=youtube_service,
        yt_analytics_service=yt_analytics_service,
        allow_interactive_oauth=allow_interactive_oauth,
        date_range=range_key,
    )
    ig_status, ig_raw = _safe_fetch_platform(
        "Instagram",
        fetch_instagram_analytics,
        uploader_cfg=cfg.uploader,
        days=days,
        http_session=http_session,
    )
    fb_status, fb_raw = _safe_fetch_platform(
        "Facebook",
        fetch_facebook_analytics,
        uploader_cfg=cfg.uploader,
        days=days,
        http_session=http_session,
    )

    custom_results: list[tuple[str, ConnectedSourceStatus, dict[str, Any]]] = []
    for cp in cfg.custom_platforms:
        if not cp.enabled:
            continue
        if cp.analytics.enabled:
            c_status, c_raw = _safe_fetch_platform(
                cp.name,
                fetch_custom_platform_analytics,
                platform_cfg=cp,
                days=days,
                http_session=http_session,
                dry_run=dry_run,
            )
        else:
            c_status = ConnectedSourceStatus(
                connected=False,
                status="disabled",
                account_name=cp.name,
                account_id=cp.id,
            )
            c_raw = {}
        custom_results.append((cp.id, c_status, c_raw or {}))

    connected_count = sum(1 for s in (yt_status, ig_status, fb_status) if s.connected) + sum(
        1 for _, s, _ in custom_results if s.connected
    )
    total_expected = 3 + len([c for c in cfg.custom_platforms if c.enabled and c.analytics.enabled])
    data_mode = (
        "live"
        if connected_count == total_expected and total_expected > 0
        else ("partial" if connected_count > 0 else "not_connected")
    )

    connected_map: dict[str, dict[str, Any]] = {
        "youtube": yt_status.to_dict(),
        "instagram": ig_status.to_dict(),
        "facebook": fb_status.to_dict(),
    }
    for cp_id, c_status, _ in custom_results:
        connected_map[cp_id] = c_status.to_dict()

    snapshot = create_empty_analytics_snapshot(
        cfg=cfg,
        date_range=range_key,
        scheduler_summary=sched_summary,
        connected_sources=connected_map,
        data_mode=data_mode,
    )

    def _safe_merge(plat_key: str, label: str, merge_fn: Any, raw_data: Any) -> None:
        baseline_section = copy.deepcopy(snapshot.get(plat_key))
        baseline_share = copy.deepcopy(snapshot["total"]["platform_share"])
        baseline_notes = list(snapshot["notes"])
        baseline_custom = copy.deepcopy(snapshot.get("custom_platforms"))
        try:
            merge_fn(snapshot, raw_data)
        except Exception as exc:
            safe_err = redact_secrets(str(exc))
            logger.warning("%s analytics normalization failed safely: %s", label, safe_err)
            if plat_key in snapshot and baseline_section is not None:
                snapshot[plat_key] = baseline_section
            snapshot["total"]["platform_share"] = baseline_share
            snapshot["notes"] = baseline_notes
            if baseline_custom is not None:
                snapshot["custom_platforms"] = baseline_custom
            if plat_key in snapshot["connected_sources"]:
                snapshot["connected_sources"][plat_key] = ConnectedSourceStatus(
                    connected=False,
                    status="sync_error",
                    error=safe_err,
                ).to_dict()
            elif plat_key == "custom_platforms":
                for cp_id, _, _ in custom_results:
                    if cp_id in snapshot["connected_sources"]:
                        snapshot["connected_sources"][cp_id] = ConnectedSourceStatus(
                            connected=False,
                            status="sync_error",
                            error=safe_err,
                        ).to_dict()

    if yt_raw:
        _safe_merge("youtube", "YouTube", _merge_live_youtube, yt_raw)
    if ig_raw:
        _safe_merge("instagram", "Instagram", _merge_live_instagram, ig_raw)
    if fb_raw:
        _safe_merge("facebook", "Facebook", _merge_live_facebook, fb_raw)
    if custom_results:
        _safe_merge("custom_platforms", "Custom Platforms", _merge_live_custom_platforms, custom_results)

    connected_after = sum(
        1 for entry in snapshot["connected_sources"].values() if isinstance(entry, dict) and entry.get("connected")
    )
    eff_mode = (
        "live"
        if connected_after == total_expected and total_expected > 0
        else ("partial" if connected_after > 0 else "not_connected")
    )
    snapshot["mode"] = eff_mode
    snapshot["data_mode"] = eff_mode

    if connected_after > 0 or snapshot.get("custom_platforms"):
        _recompute_total_rollup(snapshot)

    return snapshot
