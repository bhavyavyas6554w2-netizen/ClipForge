"""Cross-platform analytics aggregator & deterministic telemetry generator."""

from __future__ import annotations

import json
import math
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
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


def _pct_delta(curr: float, prev: float) -> float:
    if prev <= 0:
        return 0.0 if curr <= 0 else 100.0
    return round(((curr - prev) / prev) * 100.0, 1)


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


def _build_date_labels(range_key: str, days: int) -> list[tuple[str, str]]:
    if range_key == "24h":
        now_utc = datetime.now(timezone.utc)
        out: list[tuple[str, str]] = []
        for offset in range(23, -1, -1):
            dt = now_utc - timedelta(hours=offset)
            out.append((dt.strftime("%Y-%m-%dT%H:00Z"), dt.strftime("%H:00")))
        return out
    today = date.today()
    out = []
    for offset in range(days - 1, -1, -1):
        d = today - timedelta(days=offset)
        out.append((d.isoformat(), d.strftime("%b %d")))
    return out


def _generate_heatmap() -> list[list[int]]:
    """Generate a realistic 7x24 audience activity heatmap (Mon..Sun x 00..23)."""
    matrix: list[list[int]] = []
    for day_idx in range(7):
        weekend_boost = 1.15 if day_idx >= 4 else 1.0
        row: list[int] = []
        for hr in range(24):
            # Peak around 17:00 - 22:00 and secondary lunch spike at 12:00 - 14:00
            evening = math.exp(-((hr - 19.5) ** 2) / 14.0) * 78.0
            lunch = math.exp(-((hr - 13.0) ** 2) / 6.0) * 38.0
            base = 12.0
            val = min(100, max(6, round((base + evening + lunch) * weekend_boost)))
            row.append(val)
        matrix.append(row)
    return matrix


def generate_demo_analytics_snapshot(
    cfg: AppConfig,
    date_range: str | int = "28d",
    scheduler_summary: SchedulerTelemetrySummary | None = None,
    connected_sources: dict[str, dict[str, Any]] | None = None,
    data_mode: str = "demo",
) -> dict[str, Any]:
    """Build a complete, mathematically consistent AnalyticsSnapshot matching the web schema."""
    range_key, days = resolve_range_days(date_range)
    dates = _build_date_labels(range_key, days)
    point_count = len(dates)
    brand = cfg.brand_name or "ClipForge"
    channels = [c for c in cfg.channels if c.enabled] or cfg.channels
    sched_platforms = list(cfg.schedule.platforms) if cfg.schedule else ["youtube", "instagram", "facebook"]
    daily_cap = cfg.schedule.daily_upload_cap if cfg.schedule else 6
    upload_start = cfg.schedule.upload_start_time if cfg.schedule else "07:00"
    interval_min = cfg.schedule.upload_interval_minutes if cfg.schedule else 10
    facecam_layout = cfg.editor.facecam.layout if cfg.editor else "round"
    subtitle_font = cfg.editor.subtitles.font if cfg.editor else "Montserrat Captions"

    # Build daily series with smooth deterministic growth curves
    yt_daily: list[dict[str, Any]] = []
    ig_daily: list[dict[str, Any]] = []
    fb_daily: list[dict[str, Any]] = []
    total_daily: list[dict[str, Any]] = []

    for idx, (iso_day, label) in enumerate(dates):
        phase = idx / max(1, point_count - 1)
        wave_a = math.sin(idx * 0.55) * 0.14 + math.cos(idx * 0.23) * 0.08
        wave_b = math.cos(idx * 0.48) * 0.16 + math.sin(idx * 0.31) * 0.09
        spike = 1.42 if (idx % 7 == 5) else (1.22 if idx % 5 == 3 else 1.0)
        trend = 0.85 + 0.32 * phase

        yt_views = max(1200, round(24800 * trend * (1.0 + wave_a) * spike))
        yt_typ_low = round(17500 * trend)
        yt_typ_high = round(31000 * trend)
        yt_engaged = round(yt_views * 0.742)
        yt_watch_hrs = round((yt_views * 26.8) / 3600.0, 1)
        yt_subs = max(12, round(yt_views * 0.0058))
        yt_impressions = round(yt_views * 1.48)
        yt_ctr = round(5.6 + math.sin(idx * 0.4) * 0.9, 1)
        yt_rev = round((yt_engaged / 1000.0) * 0.14, 2)

        ig_views = max(900, round(18900 * trend * (1.0 + wave_b) * (1.3 if idx % 6 == 4 else 1.0)))
        ig_reach = round(ig_views * 0.76)
        ig_engaged = round(ig_reach * 0.118)
        ig_follows = max(8, round(ig_reach * 0.0065))
        ig_unfollows = max(2, round(ig_follows * 0.16))
        ig_net_follows = ig_follows - ig_unfollows
        ig_profile_visits = round(ig_reach * 0.031)

        fb_views = max(750, round(14200 * trend * (1.0 - wave_a * 0.6) * (1.35 if idx % 7 == 6 else 1.0)))
        fb_3s = round(fb_views * 0.695)
        fb_reach = round(fb_views * 0.81)
        fb_interactions = round(fb_views * 0.062)
        fb_net_follows = max(5, round(fb_reach * 0.0044))

        yt_interactions = round(yt_views * 0.056)
        ig_watch_hrs = round((ig_views * 24.4) / 3600.0, 1)
        fb_watch_hrs = round((fb_views * 21.8) / 3600.0, 1)

        yt_daily.append(
            {
                "date": iso_day,
                "label": label,
                "views": yt_views,
                "typical_low": yt_typ_low,
                "typical_high": yt_typ_high,
                "watch_time_hours": yt_watch_hrs,
                "subscribers_net": yt_subs,
                "estimated_revenue_usd": yt_rev,
                "impressions": yt_impressions,
                "ctr_pct": yt_ctr,
                "engaged_views": yt_engaged,
                "uploads_count": daily_cap if "youtube" in sched_platforms else 0,
            }
        )
        ig_daily.append(
            {
                "date": iso_day,
                "label": label,
                "views": ig_views,
                "reach": ig_reach,
                "accounts_engaged": ig_engaged,
                "follows": ig_follows,
                "unfollows": ig_unfollows,
                "net_follows": ig_net_follows,
                "profile_visits": ig_profile_visits,
            }
        )
        fb_daily.append(
            {
                "date": iso_day,
                "label": label,
                "views": fb_views,
                "three_sec_views": fb_3s,
                "reach": fb_reach,
                "interactions": fb_interactions,
                "net_follows": fb_net_follows,
            }
        )
        total_daily.append(
            {
                "date": iso_day,
                "label": label,
                "total_views": yt_views + ig_views + fb_views,
                "youtube_views": yt_views,
                "instagram_views": ig_views,
                "facebook_views": fb_views,
                "total_reach": round(yt_views * 0.83) + ig_reach + fb_reach,
                "youtube_reach": round(yt_views * 0.83),
                "instagram_reach": ig_reach,
                "facebook_reach": fb_reach,
                "total_watch_hours": round(yt_watch_hrs + ig_watch_hrs + fb_watch_hrs, 1),
                "youtube_watch_hours": yt_watch_hrs,
                "instagram_watch_hours": ig_watch_hrs,
                "facebook_watch_hours": fb_watch_hrs,
                "total_interactions": yt_interactions + ig_engaged + fb_interactions,
                "youtube_interactions": yt_interactions,
                "instagram_interactions": ig_engaged,
                "facebook_interactions": fb_interactions,
                "total_followers_gained": yt_subs + ig_net_follows + fb_net_follows,
                "youtube_subs_gained": yt_subs,
                "instagram_followers_gained": ig_net_follows,
                "facebook_followers_gained": fb_net_follows,
            }
        )

    # Aggregate sums cleanly
    yt_views_sum = sum(d["views"] for d in yt_daily)
    yt_engaged_sum = sum(d["engaged_views"] for d in yt_daily)
    yt_watch_sum = round(sum(d["watch_time_hours"] for d in yt_daily), 1)
    yt_subs_sum = sum(d["subscribers_net"] for d in yt_daily)
    yt_impr_sum = sum(d["impressions"] for d in yt_daily)
    yt_rev_sum = round(sum(d["estimated_revenue_usd"] for d in yt_daily), 2)
    yt_reach_sum = sum(d["youtube_reach"] for d in total_daily)
    yt_inter_sum = sum(d["youtube_interactions"] for d in total_daily)

    ig_views_sum = sum(d["views"] for d in ig_daily)
    ig_reach_sum = sum(d["reach"] for d in ig_daily)
    ig_engaged_sum = sum(d["accounts_engaged"] for d in ig_daily)
    ig_follows_sum = sum(d["follows"] for d in ig_daily)
    ig_unfollows_sum = sum(d["unfollows"] for d in ig_daily)
    ig_net_sum = sum(d["net_follows"] for d in ig_daily)
    ig_visits_sum = sum(d["profile_visits"] for d in ig_daily)
    ig_watch_sum = round(sum(d["instagram_watch_hours"] for d in total_daily), 1)

    fb_views_sum = sum(d["views"] for d in fb_daily)
    fb_3s_sum = sum(d["three_sec_views"] for d in fb_daily)
    fb_reach_sum = sum(d["reach"] for d in fb_daily)
    fb_inter_sum = sum(d["interactions"] for d in fb_daily)
    fb_net_sum = sum(d["net_follows"] for d in fb_daily)
    fb_watch_sum = round(sum(d["facebook_watch_hours"] for d in total_daily), 1)
    fb_1m_sum = round(fb_3s_sum * 0.19)

    tot_views = yt_views_sum + ig_views_sum + fb_views_sum
    tot_reach = yt_reach_sum + ig_reach_sum + fb_reach_sum
    tot_watch = round(yt_watch_sum + ig_watch_sum + fb_watch_sum, 1)
    tot_inter = yt_inter_sum + ig_engaged_sum + fb_inter_sum
    tot_followers_gained = yt_subs_sum + ig_net_sum + fb_net_sum

    fb_est_rev = round((fb_views_sum / 1000.0) * 0.09, 2)
    tot_rev = round(yt_rev_sum + fb_est_rev, 2)

    # Top clips generated from configured source channels
    sample_hooks = [
        "Wait till the 0.01s clutch reaction 😱",
        "He actually broke the world record live!",
        "No way this happened at 3 AM 😂",
        "1v4 endgame nobody thought possible",
        "The rage reaction broke his mic 💀",
        "Secret trick every pro uses now",
        "Instant karma in 15 seconds flat",
        "Chat dared him and he actually did it",
    ]
    top_clips: list[dict[str, Any]] = []
    start_h, start_m = [int(x) for x in upload_start.split(":")] if ":" in upload_start else (7, 0)
    scale_factor = days / 28.0

    for i in range(10):
        ch = channels[i % len(channels)]
        hook = sample_hooks[i % len(sample_hooks)]
        slot_mins = start_h * 60 + start_m + (i % max(1, daily_cap)) * interval_min
        slot_str = f"{(slot_mins // 60) % 24:02d}:{slot_mins % 60:02d}"
        pool = "Cclips" if i % 2 == 0 else "Pclips"
        weight = max(0.32, 1.35 - i * 0.11) * scale_factor

        c_yt_views = max(850, round(68000 * weight))
        c_ig_views = max(650, round(51000 * weight * (1.12 if i % 3 == 1 else 0.92)))
        c_fb_views = max(450, round(39000 * weight * (1.25 if i % 4 == 2 else 0.88)))
        c_tot_views = c_yt_views + c_ig_views + c_fb_views

        c_yt_reach = round(c_yt_views * 0.82)
        c_ig_reach = round(c_ig_views * 0.77)
        c_fb_reach = round(c_fb_views * 0.81)

        c_yt_likes = round(c_yt_views * 0.049)
        c_yt_comments = round(c_yt_views * 0.0032)
        c_yt_shares = round(c_yt_views * 0.0068)

        c_ig_likes = round(c_ig_views * 0.064)
        c_ig_comments = round(c_ig_views * 0.0041)
        c_ig_shares = round(c_ig_views * 0.0155)
        c_ig_saves = round(c_ig_views * 0.0112)

        c_fb_like = round(c_fb_views * 0.029)
        c_fb_love = round(c_fb_views * 0.011)
        c_fb_haha = round(c_fb_views * 0.016)
        c_fb_wow = round(c_fb_views * 0.006)
        c_fb_sad = round(c_fb_views * 0.001)
        c_fb_angry = round(c_fb_views * 0.0005)
        c_fb_comments = round(c_fb_views * 0.0045)
        c_fb_shares = round(c_fb_views * 0.0128)
        c_fb_saves = round(c_fb_views * 0.0048)

        c_tot_inter = (
            c_yt_likes
            + c_yt_comments
            + c_yt_shares
            + c_ig_likes
            + c_ig_comments
            + c_ig_shares
            + c_ig_saves
            + c_fb_like
            + c_fb_love
            + c_fb_haha
            + c_fb_wow
            + c_fb_sad
            + c_fb_angry
            + c_fb_comments
            + c_fb_shares
            + c_fb_saves
        )

        best_plat = (
            "youtube"
            if c_yt_views >= max(c_ig_views, c_fb_views)
            else ("instagram" if c_ig_views >= c_fb_views else "facebook")
        )
        pub_dt = (date.today() - timedelta(days=min(max(1, days) - 1, i * 2))).isoformat()
        dur = 28 + (i % 5) * 6
        viewed_pct = round(min(84.0, max(58.0, 77.5 - i * 1.4)), 1)
        vis = "unlisted" if i == 9 else "public"

        top_clips.append(
            {
                "clip_id": f"{ch.name.lower().replace(' ', '_')}_m{i + 1:02d}",
                "title": f"{ch.name}: {hook}",
                "description": (
                    f"{ch.name} epic highlight clipped & edited by {brand} "
                    f"with {facecam_layout} facecam & {subtitle_font} captions. #shorts #gaming"
                ),
                "visibility": vis,
                "playlists": ["Best Gaming Clutches", "Daily Viral Shorts"] if i % 2 == 0 else ["Top Reactions"],
                "source_channel": ch.name,
                "published_at": f"{pub_dt} {slot_str}",
                "duration_seconds": dur,
                "upload_slot": slot_str,
                "source_pool": pool,
                "facecam_layout": facecam_layout,
                "subtitle_font": subtitle_font,
                "total_views": c_tot_views,
                "total_reach": c_yt_reach + c_ig_reach + c_fb_reach,
                "total_interactions": c_tot_inter,
                "best_platform": best_plat,
                "youtube": {
                    "views": c_yt_views,
                    "engaged_views": round(c_yt_views * 0.74),
                    "watch_time_hours": round((c_yt_views * (dur * 0.94)) / 3600.0, 1),
                    "avg_view_duration_sec": round(dur * 0.94, 1),
                    "avg_pct_viewed": round(94.0 + (i % 3) * 6.5, 1),
                    "viewed_pct": viewed_pct,
                    "swiped_away_pct": round(100.0 - viewed_pct, 1),
                    "impressions": round(c_yt_views * 1.44),
                    "ctr_pct": round(6.1 - i * 0.18, 1),
                    "likes": c_yt_likes,
                    "dislikes": max(1, round(c_yt_likes * 0.032)),
                    "comments": c_yt_comments,
                    "shares": c_yt_shares,
                    "subs_gained": round(c_yt_views * 0.0056),
                    "remixes": max(2, round(c_yt_views * 0.0004)),
                    "retention_curve": [100, 88, 82, 79, 77, 81, 76, 73, 70, 66, 61],
                },
                "instagram": {
                    "views": c_ig_views,
                    "initial_plays": round(c_ig_views * 0.81),
                    "replays": round(c_ig_views * 0.19),
                    "reach": c_ig_reach,
                    "accounts_engaged": round(c_ig_reach * 0.125),
                    "followers_pct": 18.4,
                    "non_followers_pct": 81.6,
                    "avg_watch_sec": round(dur * 0.89, 1),
                    "watch_time_hours": round((c_ig_views * (dur * 0.89)) / 3600.0, 1),
                    "skip_rate_pct": round(24.5 + i * 1.2, 1),
                    "likes": c_ig_likes,
                    "comments": c_ig_comments,
                    "shares": c_ig_shares,
                    "saves": c_ig_saves,
                    "profile_visits": round(c_ig_reach * 0.032),
                    "follows_from_reel": round(c_ig_reach * 0.0068),
                },
                "facebook": {
                    "views": c_fb_views,
                    "three_sec_views": round(c_fb_views * 0.71),
                    "one_min_views": round(c_fb_views * 0.12),
                    "reach": c_fb_reach,
                    "followers_reach_pct": 14.2,
                    "non_followers_reach_pct": 85.8,
                    "avg_watch_sec": round(dur * 0.78, 1),
                    "minutes_viewed": round((c_fb_views * (dur * 0.78)) / 60.0, 1),
                    "reactions": {
                        "like": c_fb_like,
                        "love": c_fb_love,
                        "haha": c_fb_haha,
                        "wow": c_fb_wow,
                        "sad": c_fb_sad,
                        "angry": c_fb_angry,
                    },
                    "comments": c_fb_comments,
                    "shares": c_fb_shares,
                    "saves": c_fb_saves,
                    "net_follows": round(c_fb_reach * 0.0046),
                    "est_earnings_usd": round((c_fb_views / 1000.0) * 0.09, 2),
                },
            }
        )

    # Channel attribution breakdown across all configured channels
    source_channels: list[dict[str, Any]] = []
    for idx, ch in enumerate(channels):
        ch_weight = max(0.45, 1.3 - idx * 0.1) * scale_factor
        ch_yt = round(92000 * ch_weight)
        ch_ig = round(71000 * ch_weight * (1.1 if idx % 2 == 1 else 0.95))
        ch_fb = round(54000 * ch_weight * (1.15 if idx % 3 == 2 else 0.9))
        best = "youtube" if ch_yt >= max(ch_ig, ch_fb) else ("instagram" if ch_ig >= ch_fb else "facebook")
        source_channels.append(
            {
                "channel_name": ch.name,
                "channel_id": ch.channel_id,
                "handle": ch.handle,
                "clips_published": max(2, round(12 * scale_factor) - idx),
                "total_views": ch_yt + ch_ig + ch_fb,
                "youtube_views": ch_yt,
                "instagram_views": ch_ig,
                "facebook_views": ch_fb,
                "avg_score": round(0.92 - idx * 0.03, 2),
                "avg_retention_pct": round(96.0 - idx * 2.2, 1),
                "engagement_rate_pct": round(7.9 - idx * 0.35, 1),
                "best_platform": best,
            }
        )

    # Upload slot cadence breakdown
    slot_performance: list[dict[str, Any]] = []
    for s_idx in range(min(8, max(1, daily_cap))):
        mins = start_h * 60 + start_m + s_idx * interval_min
        slot_label = f"{(mins // 60) % 24:02d}:{mins % 60:02d}"
        pool = "Cclips" if s_idx % 2 == 0 else "Pclips"
        slot_performance.append(
            {
                "slot_time": slot_label,
                "pool": pool,
                "uploads": max(1, days),
                "avg_views": round(46500 + (5 - abs(2 - s_idx)) * 4100),
                "avg_hook_pct": round(71.5 + (s_idx % 3) * 2.1, 1),
                "avg_shares": round(480 + (4 - abs(2 - s_idx)) * 65),
            }
        )

    # Realtime 48h & 60m bars for YouTube Studio
    hourly_48h = []
    for h_idx in range(48):
        hrs_ago = 47 - h_idx
        bar_val = max(180, round(640 + 420 * math.sin(h_idx * 0.42) + (380 if h_idx > 34 else 0)))
        hourly_48h.append(
            {
                "hour_label": f"-{hrs_ago}h" if hrs_ago > 0 else "Now",
                "views": bar_val,
            }
        )
    minute_60m = [
        {"minute_label": f"-{(11 - m) * 5}m" if m < 11 else "Now", "views": max(24, round(68 + 38 * math.cos(m * 0.6)))}
        for m in range(12)
    ]

    heatmap = _generate_heatmap()
    ig_active_days = {
        day_name: [heatmap[d_idx][b * 3 + 1] for b in range(8)]
        for d_idx, day_name in enumerate(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    }

    yt_share_pct = round((yt_views_sum / max(1, tot_views)) * 100.0, 1)
    ig_share_pct = round((ig_views_sum / max(1, tot_views)) * 100.0, 1)
    fb_share_pct = round(max(0.0, 100.0 - yt_share_pct - ig_share_pct), 1)

    default_sources = connected_sources or {
        "youtube": ConnectedSourceStatus(
            connected=False,
            status="demo_telemetry",
            account_name=f"{brand} Shorts",
        ).to_dict(),
        "instagram": ConnectedSourceStatus(
            connected=False,
            status="demo_telemetry",
            account_name=f"@{brand.lower().replace(' ', '')}",
        ).to_dict(),
        "facebook": ConnectedSourceStatus(
            connected=False,
            status="demo_telemetry",
            account_name=f"{brand} Gaming",
        ).to_dict(),
    }
    sched = scheduler_summary or _read_scheduler_telemetry(cfg.schedule.state_file if cfg.schedule else None)

    custom_entries: list[dict[str, Any]] = []
    for cp_idx, cp in enumerate(cfg.custom_platforms):
        if not cp.enabled:
            continue
        cp_scale = (0.45 + (cp_idx % 3) * 0.12) * scale_factor
        cp_daily: list[dict[str, Any]] = []
        for idx, (iso_day, label) in enumerate(dates):
            phase = idx / max(1, point_count - 1)
            wave = math.sin(idx * 0.49 + cp_idx) * 0.15
            v = max(400, round(9200 * (0.85 + 0.3 * phase) * (1.0 + wave) * max(0.3, cp_scale / max(0.1, scale_factor))))
            inter = round(v * 0.068)
            cp_daily.append({"date": iso_day, "label": label, "views": v, "interactions": inter})
        cp_views = sum(d["views"] for d in cp_daily)
        cp_likes = round(cp_views * 0.052)
        cp_comments = round(cp_views * 0.004)
        cp_shares = round(cp_views * 0.012)
        cp_inter = cp_likes + cp_comments + cp_shares
        cp_followers = round(8400 + cp_views * 0.0045)
        cp_fol_gain = max(5, round(cp_views * 0.0045))
        cp_status_dict = default_sources.get(cp.id) or ConnectedSourceStatus(
            connected=False,
            status="demo_telemetry",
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
                "status": str(cp_status_dict.get("status", "demo_telemetry")),
                "endpoint_url": cp.analytics.endpoint_url,
                "metrics_map": asdict(cp.analytics.metrics_map),
                "kpis": {
                    "views": {"value": cp_views, "previous": round(cp_views * 0.85), "delta_pct": 17.6},
                    "likes": {"value": cp_likes, "previous": round(cp_likes * 0.84), "delta_pct": 19.0},
                    "comments": {"value": cp_comments, "previous": round(cp_comments * 0.86), "delta_pct": 16.3},
                    "shares": {"value": cp_shares, "previous": round(cp_shares * 0.82), "delta_pct": 22.0},
                    "followers": {"value": cp_followers, "previous": max(0, cp_followers - cp_fol_gain), "delta_pct": 14.2},
                    "interactions": {"value": cp_inter, "previous": round(cp_inter * 0.84), "delta_pct": 19.0},
                },
                "followers_gained": cp_fol_gain,
                "daily_series": cp_daily,
            }
        )

    snapshot: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "date_range": range_key,
        "days": days,
        "data_mode": data_mode,
        "brand_name": brand,
        "connected_sources": default_sources,
        "scheduler_state": sched.to_dict(),
        "custom_platforms": custom_entries,
        "total": {
            "kpis": {
                "views": {
                    "value": tot_views,
                    "previous": round(tot_views * 0.84),
                    "delta_pct": 19.0,
                },
                "reach": {
                    "value": tot_reach,
                    "previous": round(tot_reach * 0.86),
                    "delta_pct": 16.3,
                },
                "watch_time_hours": {
                    "value": tot_watch,
                    "previous": round(tot_watch * 0.88, 1),
                    "delta_pct": 13.6,
                },
                "interactions": {
                    "value": tot_inter,
                    "previous": round(tot_inter * 0.81),
                    "delta_pct": 23.5,
                },
                "followers_gained": {
                    "value": tot_followers_gained,
                    "previous": round(tot_followers_gained * 0.85),
                    "delta_pct": 17.6,
                },
                "engagement_rate_pct": {
                    "value": round((tot_inter / max(1, tot_views)) * 100.0, 2),
                    "previous": 6.45,
                    "delta_pct": 11.2,
                },
                "estimated_revenue_usd": {
                    "value": tot_rev,
                    "previous": round(tot_rev * 0.83, 2),
                    "delta_pct": 20.5,
                },
            },
            "daily_series": total_daily,
            "platform_share": [
                {
                    "platform": "youtube",
                    "label": "YouTube Shorts",
                    "views": yt_views_sum,
                    "views_share_pct": yt_share_pct,
                    "reach": yt_reach_sum,
                    "watch_time_hours": yt_watch_sum,
                    "interactions": yt_inter_sum,
                    "followers_total": 42800 + yt_subs_sum,
                    "followers_gained": yt_subs_sum,
                    "engagement_rate_pct": round((yt_inter_sum / max(1, yt_views_sum)) * 100.0, 2),
                    "avg_watch_seconds": 26.8,
                    "hook_hold_pct": 74.2,
                    "shares_per_1k": 6.8,
                    "estimated_revenue_usd": yt_rev_sum,
                },
                {
                    "platform": "instagram",
                    "label": "Instagram Reels",
                    "views": ig_views_sum,
                    "views_share_pct": ig_share_pct,
                    "reach": ig_reach_sum,
                    "watch_time_hours": ig_watch_sum,
                    "interactions": ig_engaged_sum,
                    "followers_total": 31400 + ig_net_sum,
                    "followers_gained": ig_net_sum,
                    "engagement_rate_pct": round((ig_engaged_sum / max(1, ig_reach_sum)) * 100.0, 2),
                    "avg_watch_seconds": 24.4,
                    "hook_hold_pct": 72.8,
                    "shares_per_1k": 15.5,
                    "estimated_revenue_usd": 0.0,
                },
                {
                    "platform": "facebook",
                    "label": "Facebook Reels",
                    "views": fb_views_sum,
                    "views_share_pct": fb_share_pct,
                    "reach": fb_reach_sum,
                    "watch_time_hours": fb_watch_sum,
                    "interactions": fb_inter_sum,
                    "followers_total": 26900 + fb_net_sum,
                    "followers_gained": fb_net_sum,
                    "engagement_rate_pct": round((fb_inter_sum / max(1, fb_views_sum)) * 100.0, 2),
                    "avg_watch_seconds": 21.8,
                    "hook_hold_pct": 69.5,
                    "shares_per_1k": 12.8,
                    "estimated_revenue_usd": fb_est_rev,
                },
            ],
            "source_channels": source_channels,
            "slot_performance": slot_performance,
            "top_clips": top_clips,
        },
        "youtube": {
            "channel_summary": {
                "subscriber_count": 42800 + yt_subs_sum,
                "total_channel_views": 4820000 + yt_views_sum,
                "video_count": 184 + days * daily_cap,
            },
            "kpis": {
                "views": {
                    "value": yt_views_sum,
                    "previous": round(yt_views_sum * 0.83),
                    "delta_pct": 20.5,
                    "typical_low": sum(d["typical_low"] for d in yt_daily),
                    "typical_high": sum(d["typical_high"] for d in yt_daily),
                },
                "watch_time_hours": {
                    "value": yt_watch_sum,
                    "previous": round(yt_watch_sum * 0.86, 1),
                    "delta_pct": 16.3,
                    "typical_low": round(yt_watch_sum * 0.78, 1),
                    "typical_high": round(yt_watch_sum * 1.15, 1),
                },
                "subscribers_gained": {
                    "value": yt_subs_sum,
                    "previous": round(yt_subs_sum * 0.84),
                    "delta_pct": 19.0,
                    "gained": round(yt_subs_sum * 1.12),
                    "lost": round(yt_subs_sum * 0.12),
                    "typical_low": round(yt_subs_sum * 0.76),
                    "typical_high": round(yt_subs_sum * 1.18),
                },
                "estimated_revenue_usd": {
                    "value": yt_rev_sum,
                    "previous": round(yt_rev_sum * 0.81, 2),
                    "delta_pct": 23.5,
                    "rpm_usd": 0.14,
                    "cpm_usd": 2.42,
                },
                "impressions": {
                    "value": yt_impr_sum,
                    "previous": round(yt_impr_sum * 0.85),
                    "delta_pct": 17.6,
                },
                "ctr_pct": {"value": 5.8, "previous": 5.3, "delta_pct": 9.4},
            },
            "daily_series": yt_daily,
            "realtime": {
                "live_subscribers": 42800 + yt_subs_sum,
                "views_48h_total": sum(h["views"] for h in hourly_48h),
                "views_60m_total": sum(m["views"] for m in minute_60m),
                "hourly_48h": hourly_48h,
                "minute_60m": minute_60m,
                "top_48h_content": [
                    {
                        "clip_id": c["clip_id"],
                        "title": c["title"],
                        "views_48h": round(c["youtube"]["views"] * 0.24),
                        "views_60m": round(c["youtube"]["views"] * 0.012),
                        "duration_seconds": c["duration_seconds"],
                    }
                    for c in top_clips[:3]
                ],
            },
            "shorts_metrics": {
                "shown_in_feed": round(yt_views_sum * 1.35),
                "viewed_pct": 74.2,
                "swiped_away_pct": 25.8,
                "engaged_views": yt_engaged_sum,
                "avg_view_duration_sec": 26.8,
                "avg_percentage_viewed": 96.4,
                "likes": round(yt_views_sum * 0.047),
                "dislikes": round(yt_views_sum * 0.0016),
                "like_vs_dislike_pct": 96.7,
                "comments": round(yt_views_sum * 0.0031),
                "shares": round(yt_views_sum * 0.0068),
                "remixes": round(yt_views_sum * 0.0004),
            },
            "reach_funnel": {
                "impressions": yt_impr_sum,
                "ctr_pct": 5.8,
                "views_from_impressions": round(yt_impr_sum * 0.058),
                "engaged_views": yt_engaged_sum,
                "unique_viewers": yt_reach_sum,
                "avg_views_per_viewer": 1.21,
            },
            "traffic_sources": [
                {"source": "Shorts feed", "views": round(yt_views_sum * 0.792), "share_pct": 79.2, "avg_duration_sec": 27.1},
                {"source": "YouTube search", "views": round(yt_views_sum * 0.084), "share_pct": 8.4, "avg_duration_sec": 29.4},
                {"source": "Browse features", "views": round(yt_views_sum * 0.056), "share_pct": 5.6, "avg_duration_sec": 25.8},
                {"source": "Channel pages", "views": round(yt_views_sum * 0.038), "share_pct": 3.8, "avg_duration_sec": 24.5},
                {"source": "Suggested videos", "views": round(yt_views_sum * 0.019), "share_pct": 1.9, "avg_duration_sec": 26.2},
                {"source": "External", "views": round(yt_views_sum * 0.011), "share_pct": 1.1, "avg_duration_sec": 23.0},
            ],
            "search_terms": [
                {"term": "ishowspeed funny moments", "views": round(yt_views_sum * 0.028), "share_pct": 33.4},
                {"term": "mrbeast gaming challenge shorts", "views": round(yt_views_sum * 0.021), "share_pct": 25.1},
                {"term": "mikecrack trolling clips", "views": round(yt_views_sum * 0.014), "share_pct": 16.7},
                {"term": "juegagerman best reactions", "views": round(yt_views_sum * 0.011), "share_pct": 13.1},
                {"term": "gaming rage clutch shorts", "views": round(yt_views_sum * 0.009), "share_pct": 11.7},
            ],
            "external_sources": [
                {"app": "WhatsApp", "views": round(yt_views_sum * 0.0046), "share_pct": 42.0},
                {"app": "Discord", "views": round(yt_views_sum * 0.0028), "share_pct": 25.5},
                {"app": "Google Search", "views": round(yt_views_sum * 0.0019), "share_pct": 17.3},
                {"app": "Instagram", "views": round(yt_views_sum * 0.0017), "share_pct": 15.2},
            ],
            "playlists_featuring": [
                {"title": "Best Gaming Clutches", "views": round(yt_views_sum * 0.024), "share_pct": 54.0},
                {"title": "Daily Viral Shorts", "views": round(yt_views_sum * 0.015), "share_pct": 34.0},
                {"title": "Top Reactions", "views": round(yt_views_sum * 0.005), "share_pct": 12.0},
            ],
            "content_suggesting": [
                {"title": "IShowSpeed Reacts to Crazy GTA Mod", "views": round(yt_views_sum * 0.011), "share_pct": 41.2},
                {"title": "MrBeast Gaming $100,000 Challenge", "views": round(yt_views_sum * 0.008), "share_pct": 31.8},
                {"title": "Top 10 Streamer Rage Moments 2026", "views": round(yt_views_sum * 0.007), "share_pct": 27.0},
            ],
            "subscriber_notifications": {
                "bell_enabled_pct": 28.4,
                "notification_ctr_pct": 4.9,
                "views_from_notifications": round(yt_views_sum * 0.016),
            },
            "top_remixed": [
                {
                    "clip_id": c["clip_id"],
                    "title": c["title"],
                    "remixes": c["youtube"]["remixes"],
                    "views_from_remixes": round(c["youtube"]["remixes"] * 420),
                }
                for c in top_clips[:4]
            ],
            "device_types": [
                {"device": "Mobile phone", "watch_time_pct": 86.4, "views": round(yt_views_sum * 0.89)},
                {"device": "Computer", "watch_time_pct": 8.8, "views": round(yt_views_sum * 0.07)},
                {"device": "TV", "watch_time_pct": 3.6, "views": round(yt_views_sum * 0.03)},
                {"device": "Tablet", "watch_time_pct": 1.2, "views": round(yt_views_sum * 0.01)},
            ],
            "comments": [
                {
                    "id": "c_1",
                    "author": "@speedy_clips99",
                    "video_title": top_clips[0]["title"],
                    "text": "That 0.01s timing edit with the subtitles hit so hard!",
                    "published_at": "2 hours ago",
                    "likes": 142,
                    "responded": False,
                },
                {
                    "id": "c_2",
                    "author": "@gaming_central",
                    "video_title": top_clips[1]["title"],
                    "text": "Cleanest facecam layout on Shorts right now",
                    "published_at": "5 hours ago",
                    "likes": 89,
                    "responded": True,
                },
                {
                    "id": "c_3",
                    "author": "@lukas_xd",
                    "video_title": top_clips[2]["title"],
                    "text": "Watched this 5 times on loop 😂",
                    "published_at": "1 day ago",
                    "likes": 64,
                    "responded": False,
                },
                {
                    "id": "c_4",
                    "author": "@mr_clutcher",
                    "video_title": top_clips[0]["title"],
                    "text": "Drop part 2 tomorrow at 7 AM!",
                    "published_at": "1 day ago",
                    "likes": 37,
                    "responded": False,
                },
            ],
            "retention_curve": [
                {"pct_progress": 0, "retention_pct": 100, "typical_low": 95, "typical_high": 100},
                {"pct_progress": 10, "retention_pct": 89, "typical_low": 78, "typical_high": 88},
                {"pct_progress": 20, "retention_pct": 84, "typical_low": 70, "typical_high": 82},
                {"pct_progress": 30, "retention_pct": 81, "typical_low": 66, "typical_high": 79},
                {"pct_progress": 40, "retention_pct": 78, "typical_low": 63, "typical_high": 76},
                {"pct_progress": 50, "retention_pct": 82, "typical_low": 60, "typical_high": 75},
                {"pct_progress": 60, "retention_pct": 79, "typical_low": 57, "typical_high": 73},
                {"pct_progress": 70, "retention_pct": 75, "typical_low": 54, "typical_high": 70},
                {"pct_progress": 80, "retention_pct": 72, "typical_low": 50, "typical_high": 68},
                {"pct_progress": 90, "retention_pct": 68, "typical_low": 46, "typical_high": 64},
                {"pct_progress": 100, "retention_pct": 63, "typical_low": 40, "typical_high": 60},
            ],
            "retention_highlights": {
                "intro_3s_pct": 89.0,
                "top_moment_pct": 82.0,
                "top_moment_label": "0:14 Replay Spike (Climax Drop)",
                "drop_point_pct": 63.0,
            },
            "audience": {
                "unique_viewers": yt_reach_sum,
                "returning_viewers": round(yt_reach_sum * 0.29),
                "new_viewers": round(yt_reach_sum * 0.71),
                "returning_vs_new_series": [
                    {
                        "label": d["label"],
                        "returning": round(d["views"] * 0.24),
                        "new_viewers": round(d["views"] * 0.59),
                    }
                    for d in yt_daily
                ],
                "watch_time_subscription": {"subscribed_pct": 16.4, "not_subscribed_pct": 83.6},
                "watch_behavior_tiers": [
                    {"tier": "New viewers", "pct": 71.0, "description": "Discovered your Shorts for the first time"},
                    {"tier": "Casual viewers", "pct": 19.5, "description": "Watched 1–4 Shorts over the last few months"},
                    {"tier": "Regular viewers", "pct": 9.5, "description": "Consistently return for daily ClipForge drops"},
                ],
                "what_audience_watches": [
                    {"title": "IShowSpeed Plays Early GTA 6 Leak Mod", "channel": "IShowSpeed", "format": "Video", "affinity": "High overlap"},
                    {"title": "100 Days in Hardcore Minecraft Chaos", "channel": "MrBeast Gaming", "format": "Video", "affinity": "High overlap"},
                    {"title": "Mikecrack & Compas Giant Secret Base", "channel": "Mikecrack", "format": "Shorts", "affinity": "Rising"},
                ],
                "channels_audience_watches": [
                    {"channel_name": ch.name, "handle": ch.handle or f"@{ch.name.lower().replace(' ', '')}", "overlap_pct": max(18, 72 - idx * 7)}
                    for idx, ch in enumerate(channels[:6])
                ],
                "active_hours_heatmap": heatmap,
                "peak_window_label": "Fri–Sun • 18:00–22:00 UTC",
                "age_groups": [
                    {"bracket": "13–17", "pct": 18.4},
                    {"bracket": "18–24", "pct": 44.6},
                    {"bracket": "25–34", "pct": 24.8},
                    {"bracket": "35–44", "pct": 8.5},
                    {"bracket": "45–54", "pct": 2.6},
                    {"bracket": "55+", "pct": 1.1},
                ],
                "gender": [
                    {"label": "Male", "pct": 74.2},
                    {"label": "Female", "pct": 24.1},
                    {"label": "User-specified", "pct": 1.7},
                ],
                "top_geographies": [
                    {"country": "United States", "code": "US", "views_pct": 26.4, "watch_time_pct": 28.1},
                    {"country": "India", "code": "IN", "views_pct": 19.8, "watch_time_pct": 18.2},
                    {"country": "Indonesia", "code": "ID", "views_pct": 13.5, "watch_time_pct": 12.9},
                    {"country": "Mexico", "code": "MX", "views_pct": 10.6, "watch_time_pct": 10.8},
                    {"country": "Brazil", "code": "BR", "views_pct": 8.4, "watch_time_pct": 8.2},
                ],
                "subtitle_languages": [
                    {"language": "Burned-in English Captions (No CC)", "pct": 72.5},
                    {"language": "English", "pct": 14.2},
                    {"language": "Spanish", "pct": 8.6},
                    {"language": "Indonesian", "pct": 4.7},
                ],
            },
            "research_trends": [
                {
                    "topic": "IShowSpeed IRL Stream Clutches",
                    "niche_tag": "Live Highlights",
                    "search_volume": "High",
                    "growth_label": "+184% breakout",
                    "opportunity_note": "High replay velocity with top-half facecam + karaoke subtitles.",
                },
                {
                    "topic": "MrBeast Gaming 100-Player Challenges",
                    "niche_tag": "Gaming Challenge",
                    "search_volume": "High",
                    "growth_label": "+92% rising",
                    "opportunity_note": "Best CTR when hook question appears in frame 1.",
                },
                {
                    "topic": "Spanish Creator Troll Moments",
                    "niche_tag": "LATAM Gaming",
                    "search_volume": "Medium",
                    "growth_label": "+64% steady",
                    "opportunity_note": "Strong cross-platform shares on Facebook Reels & IG.",
                },
            ],
            "revenue": {
                "monetization_enabled": True,
                "estimated_revenue_usd": yt_rev_sum,
                "shorts_feed_ads_usd": round(yt_rev_sum * 0.78, 2),
                "youtube_premium_usd": round(yt_rev_sum * 0.16, 2),
                "watch_page_ads_usd": round(yt_rev_sum * 0.04, 2),
                "fan_funding_usd": round(yt_rev_sum * 0.02, 2),
                "rpm_usd": 0.14,
                "playback_cpm_usd": 2.42,
                "ypp_progress": {
                    "subscribers_current": 42800 + yt_subs_sum,
                    "subscribers_target": 1000,
                    "shorts_views_90d": round(yt_views_sum * (90 / max(1, days))),
                    "shorts_views_target": 10000000,
                },
            },
            "content_breakdown": {
                "all": {"count": days * daily_cap, "views": yt_views_sum, "watch_time_hours": yt_watch_sum, "subs_gained": yt_subs_sum},
                "shorts": {"count": max(1, days * daily_cap - 2), "views": round(yt_views_sum * 0.96), "watch_time_hours": round(yt_watch_sum * 0.92, 1), "subs_gained": round(yt_subs_sum * 0.95)},
                "videos": {"count": 2, "views": round(yt_views_sum * 0.04), "watch_time_hours": round(yt_watch_sum * 0.08, 1), "subs_gained": round(yt_subs_sum * 0.05)},
            },
        },
        "instagram": {
            "profile_summary": {
                "username": f"@{brand.lower().replace(' ', '')}",
                "followers_count": 31400 + ig_net_sum,
                "media_count": 212 + days * daily_cap,
            },
            "kpis": {
                "views": {"value": ig_views_sum, "previous": round(ig_views_sum * 0.85), "delta_pct": 17.6},
                "accounts_reached": {"value": ig_reach_sum, "previous": round(ig_reach_sum * 0.84), "delta_pct": 19.0},
                "accounts_engaged": {"value": ig_engaged_sum, "previous": round(ig_engaged_sum * 0.8), "delta_pct": 25.0},
                "profile_activity": {
                    "value": ig_visits_sum + round(ig_visits_sum * 0.18),
                    "previous": round((ig_visits_sum + round(ig_visits_sum * 0.18)) * 0.86),
                    "delta_pct": 16.3,
                    "profile_visits": ig_visits_sum,
                    "external_link_taps": round(ig_visits_sum * 0.18),
                },
                "followers_gained": {
                    "value": ig_net_sum,
                    "previous": round(ig_net_sum * 0.82),
                    "delta_pct": 22.0,
                    "follows": ig_follows_sum,
                    "unfollows": ig_unfollows_sum,
                },
            },
            "daily_series": ig_daily,
            "reach_split": {
                "followers_pct": 18.8,
                "non_followers_pct": 81.2,
                "views_followers_pct": 22.4,
                "views_non_followers_pct": 77.6,
            },
            "placement_breakdown": [
                {"placement": "Reels Tab", "views": round(ig_views_sum * 0.56), "share_pct": 56.0},
                {"placement": "Explore", "views": round(ig_views_sum * 0.21), "share_pct": 21.0},
                {"placement": "Feed", "views": round(ig_views_sum * 0.12), "share_pct": 12.0},
                {"placement": "Stories Reshares", "views": round(ig_views_sum * 0.06), "share_pct": 6.0},
                {"placement": "Profile", "views": round(ig_views_sum * 0.03), "share_pct": 3.0},
                {"placement": "Audio Page", "views": round(ig_views_sum * 0.02), "share_pct": 2.0},
            ],
            "reels_metrics": {
                "initial_plays": round(ig_views_sum * 0.81),
                "replays": round(ig_views_sum * 0.19),
                "total_views": ig_views_sum,
                "avg_watch_time_sec": 24.4,
                "total_watch_time_hours": ig_watch_sum,
                "reels_skip_rate_pct": 27.2,
                "likes": round(ig_views_sum * 0.062),
                "comments": round(ig_views_sum * 0.004),
                "shares_sends": round(ig_views_sum * 0.0155),
                "saves": round(ig_views_sum * 0.0112),
                "sends_per_reach_pct": 2.04,
                "saves_per_reach_pct": 1.47,
            },
            "profile_funnel": {
                "accounts_reached": ig_reach_sum,
                "profile_visits": ig_visits_sum,
                "external_link_taps": round(ig_visits_sum * 0.18),
                "follows_from_content": ig_follows_sum,
            },
            "audience": {
                "total_followers": 31400 + ig_net_sum,
                "top_cities": [
                    {"name": "Jakarta, Indonesia", "pct": 11.4},
                    {"name": "Mumbai, India", "pct": 9.8},
                    {"name": "Mexico City, Mexico", "pct": 8.2},
                    {"name": "São Paulo, Brazil", "pct": 7.1},
                    {"name": "Los Angeles, USA", "pct": 6.4},
                ],
                "top_countries": [
                    {"name": "United States", "code": "US", "pct": 23.5},
                    {"name": "India", "code": "IN", "pct": 21.2},
                    {"name": "Indonesia", "code": "ID", "pct": 15.6},
                    {"name": "Mexico", "code": "MX", "pct": 11.4},
                    {"name": "Brazil", "code": "BR", "pct": 9.3},
                ],
                "age_ranges": [
                    {"bracket": "13–17", "all_pct": 19.2, "men_pct": 20.5, "women_pct": 16.1},
                    {"bracket": "18–24", "all_pct": 46.8, "men_pct": 47.4, "women_pct": 45.2},
                    {"bracket": "25–34", "all_pct": 23.4, "men_pct": 22.1, "women_pct": 26.8},
                    {"bracket": "35–44", "all_pct": 7.6, "men_pct": 7.1, "women_pct": 8.9},
                    {"bracket": "45+", "all_pct": 3.0, "men_pct": 2.9, "women_pct": 3.0},
                ],
                "gender": [
                    {"label": "Men", "pct": 71.5},
                    {"label": "Women", "pct": 28.5},
                ],
                "active_hours_by_day": ig_active_days,
            },
        },
        "facebook": {
            "page_summary": {
                "page_name": f"{brand} Gaming",
                "followers_count": 26900 + fb_net_sum,
                "page_likes": 22100 + round(fb_net_sum * 0.8),
            },
            "kpis": {
                "views": {"value": fb_views_sum, "previous": round(fb_views_sum * 0.87), "delta_pct": 14.9},
                "reach": {"value": fb_reach_sum, "previous": round(fb_reach_sum * 0.86), "delta_pct": 16.3},
                "three_sec_views": {
                    "value": fb_3s_sum,
                    "previous": round(fb_3s_sum * 0.85),
                    "delta_pct": 17.6,
                    "rate_pct": 69.5,
                },
                "one_min_views": {
                    "value": fb_1m_sum,
                    "previous": round(fb_1m_sum * 0.88),
                    "delta_pct": 13.6,
                },
                "content_interactions": {
                    "value": fb_inter_sum,
                    "previous": round(fb_inter_sum * 0.82),
                    "delta_pct": 22.0,
                },
                "net_follows": {
                    "value": fb_net_sum,
                    "previous": round(fb_net_sum * 0.84),
                    "delta_pct": 19.0,
                    "follows": round(fb_net_sum * 1.14),
                    "unfollows": round(fb_net_sum * 0.14),
                },
                "link_clicks": {
                    "value": round(fb_reach_sum * 0.012),
                    "previous": round(fb_reach_sum * 0.01),
                    "delta_pct": 20.0,
                },
            },
            "daily_series": fb_daily,
            "distribution": {
                "followers_views_pct": 14.5,
                "non_followers_views_pct": 85.5,
                "organic_reach_pct": 94.2,
                "recommended_reels_pct": 78.6,
                "rewatch_ratio": 1.23,
            },
            "reactions_breakdown": {
                "like": round(fb_inter_sum * 0.36),
                "love": round(fb_inter_sum * 0.14),
                "haha": round(fb_inter_sum * 0.21),
                "wow": round(fb_inter_sum * 0.08),
                "sad": round(fb_inter_sum * 0.015),
                "angry": round(fb_inter_sum * 0.005),
                "comments": round(fb_inter_sum * 0.055),
                "shares": round(fb_inter_sum * 0.135),
                "saves": round(fb_inter_sum * 0.045),
            },
            "reels_metrics": {
                "total_views": fb_views_sum,
                "three_sec_views": fb_3s_sum,
                "three_sec_rate_pct": 69.5,
                "one_min_views": fb_1m_sum,
                "minutes_viewed": round(fb_watch_sum * 60.0, 1),
                "avg_watch_time_sec": 21.8,
                "share_rate_pct": 1.28,
                "like_rate_pct": 4.9,
                "comment_rate_pct": 0.45,
            },
            "audience": {
                "age_gender": [
                    {"bracket": "13–17", "men_pct": 10.2, "women_pct": 4.1, "total_pct": 14.3},
                    {"bracket": "18–24", "men_pct": 26.8, "women_pct": 11.4, "total_pct": 38.2},
                    {"bracket": "25–34", "men_pct": 19.5, "women_pct": 9.8, "total_pct": 29.3},
                    {"bracket": "35–44", "men_pct": 8.4, "women_pct": 4.5, "total_pct": 12.9},
                    {"bracket": "45–54", "men_pct": 2.4, "women_pct": 1.4, "total_pct": 3.8},
                    {"bracket": "55+", "men_pct": 0.9, "women_pct": 0.6, "total_pct": 1.5},
                ],
                "top_cities": [
                    {"name": "Manila, Philippines", "pct": 10.2},
                    {"name": "Jakarta, Indonesia", "pct": 9.6},
                    {"name": "Mexico City, Mexico", "pct": 8.8},
                    {"name": "Lima, Peru", "pct": 6.2},
                    {"name": "Bangkok, Thailand", "pct": 5.4},
                ],
                "top_countries": [
                    {"name": "Indonesia", "code": "ID", "pct": 22.4},
                    {"name": "Mexico", "code": "MX", "pct": 17.8},
                    {"name": "Philippines", "code": "PH", "pct": 15.1},
                    {"name": "India", "code": "IN", "pct": 13.6},
                    {"name": "United States", "code": "US", "pct": 11.4},
                ],
                "active_hours_heatmap": heatmap,
            },
            "monetization": {
                "estimated_earnings_usd": fb_est_rev,
                "ads_on_reels_usd": round(fb_est_rev * 0.68, 2),
                "in_stream_ads_usd": round(fb_est_rev * 0.14, 2),
                "stars_usd": round(fb_est_rev * 0.08, 2),
                "bonus_usd": round(fb_est_rev * 0.10, 2),
                "eligibility": {
                    "followers_current": 26900 + fb_net_sum,
                    "followers_target": 10000,
                    "minutes_viewed_60d": round(fb_watch_sum * 60.0 * (60 / max(1, days))),
                    "minutes_target": 600000,
                    "active_videos": 48,
                    "active_videos_target": 5,
                },
            },
        },
    }
    if custom_entries:
        _recompute_total_rollup(snapshot)
    return snapshot


def _merge_live_youtube(snapshot: dict[str, Any], yt_raw: dict[str, Any]) -> None:
    """Overlay live YouTube Analytics API v2 metrics onto snapshot['youtube']."""
    yt = snapshot["youtube"]
    ch_sum = yt_raw.get("channel_summary") or {}
    if ch_sum:
        yt["channel_summary"] = {
            "subscriber_count": int(ch_sum.get("subscriber_count") or yt["channel_summary"]["subscriber_count"]),
            "total_channel_views": int(ch_sum.get("total_channel_views") or yt["channel_summary"]["total_channel_views"]),
            "video_count": int(ch_sum.get("video_count") or yt["channel_summary"]["video_count"]),
        }
        yt["realtime"]["live_subscribers"] = yt["channel_summary"]["subscriber_count"]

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

        for row in daily_rows:
            day_str = str(row.get("day") or "")
            v = int(row.get("views") or 0)
            mins = float(row.get("estimatedMinutesWatched") or 0.0)
            sg = int(row.get("subscribersGained") or 0)
            sl = int(row.get("subscribersLost") or 0)
            total_views += v
            total_mins += mins
            total_subs_gained += sg
            total_subs_lost += sl
            total_likes += int(row.get("likes") or 0)
            total_dislikes += int(row.get("dislikes") or 0)
            total_comments += int(row.get("comments") or 0)
            total_shares += int(row.get("shares") or 0)

            try:
                label = date.fromisoformat(day_str).strftime("%b %d")
            except ValueError:
                label = day_str

            merged_daily.append(
                {
                    "date": day_str,
                    "label": label,
                    "views": v,
                    "typical_low": round(v * 0.72),
                    "typical_high": round(v * 1.24),
                    "watch_time_hours": round(mins / 60.0, 1),
                    "subscribers_net": sg - sl,
                    "estimated_revenue_usd": round((v / 1000.0) * 0.14, 2),
                    "impressions": round(v * 1.4),
                    "ctr_pct": 5.5,
                    "engaged_views": round(v * 0.74),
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
            "typical_low": round(total_views * 0.75),
            "typical_high": round(total_views * 1.2),
        }
        yt["kpis"]["watch_time_hours"] = {
            "value": watch_hrs,
            "previous": prev_watch,
            "delta_pct": _pct_delta(watch_hrs, prev_watch),
            "typical_low": round(watch_hrs * 0.75, 1),
            "typical_high": round(watch_hrs * 1.2, 1),
        }
        yt["kpis"]["subscribers_gained"] = {
            "value": net_subs,
            "previous": prev_subs,
            "delta_pct": _pct_delta(net_subs, prev_subs),
            "gained": total_subs_gained,
            "lost": total_subs_lost,
            "typical_low": round(net_subs * 0.7),
            "typical_high": round(net_subs * 1.25),
        }

        yt["shorts_metrics"]["likes"] = total_likes
        yt["shorts_metrics"]["dislikes"] = total_dislikes
        yt["shorts_metrics"]["like_vs_dislike_pct"] = round(
            (total_likes / max(1, total_likes + total_dislikes)) * 100.0, 1
        )
        yt["shorts_metrics"]["comments"] = total_comments
        yt["shorts_metrics"]["shares"] = total_shares

    traffic_rows = yt_raw.get("traffic_rows") or []
    if traffic_rows:
        tot_t = sum(int(r.get("views") or 0) for r in traffic_rows) or 1
        yt["traffic_sources"] = [
            {
                "source": str(r.get("insightTrafficSourceType") or "OTHER").replace("_", " ").title(),
                "views": int(r.get("views") or 0),
                "share_pct": round((int(r.get("views") or 0) / tot_t) * 100.0, 1),
                "avg_duration_sec": round(
                    (float(r.get("estimatedMinutesWatched") or 0.0) * 60.0) / max(1, int(r.get("views") or 0)),
                    1,
                ),
            }
            for r in traffic_rows[:6]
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
                "watch_time_pct": round((float(r.get("estimatedMinutesWatched") or 0.0) / tot_gm) * 100.0, 1),
            }
            for r in geo_rows[:6]
        ]

    rev_sum = yt_raw.get("revenue_summary") or {}
    if rev_sum and "estimatedRevenue" in rev_sum:
        rev_val = round(float(rev_sum.get("estimatedRevenue") or 0.0), 2)
        yt["revenue"]["estimated_revenue_usd"] = rev_val
        yt["kpis"]["estimated_revenue_usd"]["value"] = rev_val


def _merge_live_instagram(snapshot: dict[str, Any], ig_raw: dict[str, Any]) -> None:
    """Overlay live Meta Graph API Instagram Insights onto snapshot['instagram']."""
    ig = snapshot["instagram"]
    prof = ig_raw.get("profile_summary") or {}
    if prof:
        ig["profile_summary"] = {
            "username": str(prof.get("username") or ig["profile_summary"]["username"]),
            "followers_count": int(prof.get("followers_count") or ig["profile_summary"]["followers_count"]),
            "media_count": int(prof.get("media_count") or ig["profile_summary"]["media_count"]),
        }
        ig["audience"]["total_followers"] = ig["profile_summary"]["followers_count"]

    totals = ig_raw.get("account_totals") or {}
    if totals:
        views = int(totals.get("views") or ig["kpis"]["views"]["value"])
        reach = int(totals.get("reach") or ig["kpis"]["accounts_reached"]["value"])
        engaged = int(totals.get("accounts_engaged") or ig["kpis"]["accounts_engaged"]["value"])
        p_visits = int(totals.get("profile_views") or ig["kpis"]["profile_activity"]["profile_visits"])
        link_taps = int(totals.get("website_clicks") or ig["kpis"]["profile_activity"]["external_link_taps"])

        ig["kpis"]["views"]["value"] = views
        ig["kpis"]["accounts_reached"]["value"] = reach
        ig["kpis"]["accounts_engaged"]["value"] = engaged
        ig["kpis"]["profile_activity"]["value"] = p_visits + link_taps
        ig["kpis"]["profile_activity"]["profile_visits"] = p_visits
        ig["kpis"]["profile_activity"]["external_link_taps"] = link_taps

    reels = ig_raw.get("reels") or []
    if reels:
        tot_likes = sum(int(r.get("like_count") or 0) for r in reels)
        tot_comments = sum(int(r.get("comments_count") or 0) for r in reels)
        tot_saves = sum(int((r.get("metrics") or {}).get("saved") or 0) for r in reels)
        tot_shares = sum(int((r.get("metrics") or {}).get("shares") or 0) for r in reels)
        skip_vals = [
            float((r.get("metrics") or {}).get("reels_skip_rate"))
            for r in reels
            if (r.get("metrics") or {}).get("reels_skip_rate") is not None
        ]
        ig["reels_metrics"]["likes"] = tot_likes
        ig["reels_metrics"]["comments"] = tot_comments
        if tot_saves > 0:
            ig["reels_metrics"]["saves"] = tot_saves
        if tot_shares > 0:
            ig["reels_metrics"]["shares_sends"] = tot_shares
        if skip_vals:
            ig["reels_metrics"]["reels_skip_rate_pct"] = round(sum(skip_vals) / len(skip_vals), 1)


def _merge_live_facebook(snapshot: dict[str, Any], fb_raw: dict[str, Any]) -> None:
    """Overlay live Meta Graph API Facebook Page & Reels Insights onto snapshot['facebook']."""
    fb = snapshot["facebook"]
    ps = fb_raw.get("page_summary") or {}
    if ps:
        fb["page_summary"] = {
            "page_name": str(ps.get("page_name") or fb["page_summary"]["page_name"]),
            "followers_count": int(ps.get("followers_count") or fb["page_summary"]["followers_count"]),
            "page_likes": int(ps.get("page_likes") or fb["page_summary"]["page_likes"]),
        }

    reels = fb_raw.get("reels") or []
    if reels:
        tot_v = sum(int((r.get("insights") or {}).get("total_video_views") or 0) for r in reels)
        tot_u = sum(int((r.get("insights") or {}).get("total_video_views_unique") or 0) for r in reels)
        tot_3s = sum(int((r.get("insights") or {}).get("total_video_3s_views") or 0) for r in reels)
        tot_60s = sum(int((r.get("insights") or {}).get("total_video_60s_views") or 0) for r in reels)
        if tot_v > 0:
            fb["kpis"]["views"]["value"] = tot_v
            fb["reels_metrics"]["total_views"] = tot_v
        if tot_u > 0:
            fb["kpis"]["reach"]["value"] = tot_u
        if tot_3s > 0:
            fb["kpis"]["three_sec_views"]["value"] = tot_3s
            fb["reels_metrics"]["three_sec_views"] = tot_3s
            fb["reels_metrics"]["three_sec_rate_pct"] = round((tot_3s / max(1, tot_v)) * 100.0, 1)
        if tot_60s > 0:
            fb["kpis"]["one_min_views"]["value"] = tot_60s
            fb["reels_metrics"]["one_min_views"] = tot_60s


def _recompute_total_rollup(snapshot: dict[str, Any]) -> None:
    """Recompute Total KPIs & platform_share consistently after any live or custom merges."""
    yt = snapshot["youtube"]
    ig = snapshot["instagram"]
    fb = snapshot["facebook"]
    total = snapshot["total"]
    custom_list = snapshot.get("custom_platforms") or []

    yt_views = int(yt["kpis"]["views"]["value"])
    ig_views = int(ig["kpis"]["views"]["value"])
    fb_views = int(fb["kpis"]["views"]["value"])
    custom_views = sum(int((c.get("kpis") or {}).get("views", {}).get("value") or 0) for c in custom_list)
    tot_views = yt_views + ig_views + fb_views + custom_views

    yt_reach = int(yt["reach_funnel"]["unique_viewers"])
    ig_reach = int(ig["kpis"]["accounts_reached"]["value"])
    fb_reach = int(fb["kpis"]["reach"]["value"])
    custom_reach = sum(int(round(((c.get("kpis") or {}).get("views", {}).get("value") or 0) * 0.8)) for c in custom_list)
    tot_reach = yt_reach + ig_reach + fb_reach + custom_reach

    yt_watch = float(yt["kpis"]["watch_time_hours"]["value"])
    ig_watch = float(ig["reels_metrics"]["total_watch_time_hours"])
    fb_watch = round(float(fb["reels_metrics"]["minutes_viewed"]) / 60.0, 1)
    tot_watch = round(yt_watch + ig_watch + fb_watch, 1)

    yt_inter = int(yt["shorts_metrics"]["likes"]) + int(yt["shorts_metrics"]["comments"]) + int(yt["shorts_metrics"]["shares"])
    ig_inter = int(ig["kpis"]["accounts_engaged"]["value"])
    fb_inter = int(fb["kpis"]["content_interactions"]["value"])
    custom_inter = sum(int((c.get("kpis") or {}).get("interactions", {}).get("value") or 0) for c in custom_list)
    tot_inter = yt_inter + ig_inter + fb_inter + custom_inter

    yt_sub_gain = int(yt["kpis"]["subscribers_gained"]["value"])
    ig_fol_gain = int(ig["kpis"]["followers_gained"]["value"])
    fb_fol_gain = int(fb["kpis"]["net_follows"]["value"])
    custom_fol_gain = sum(int(c.get("followers_gained") or 0) for c in custom_list)
    tot_fol_gain = yt_sub_gain + ig_fol_gain + fb_fol_gain + custom_fol_gain

    tot_rev = round(
        float(yt["kpis"]["estimated_revenue_usd"]["value"]) + float(fb["monetization"]["estimated_earnings_usd"]),
        2,
    )

    total["kpis"]["views"]["value"] = tot_views
    total["kpis"]["reach"]["value"] = tot_reach
    total["kpis"]["watch_time_hours"]["value"] = tot_watch
    total["kpis"]["interactions"]["value"] = tot_inter
    total["kpis"]["followers_gained"]["value"] = tot_fol_gain
    total["kpis"]["engagement_rate_pct"]["value"] = round((tot_inter / max(1, tot_views)) * 100.0, 2)
    total["kpis"]["estimated_revenue_usd"]["value"] = tot_rev

    yt_pct = round((yt_views / max(1, tot_views)) * 100.0, 1)
    ig_pct = round((ig_views / max(1, tot_views)) * 100.0, 1)
    fb_pct = round((fb_views / max(1, tot_views)) * 100.0, 1)

    base_shares = []
    for entry in total["platform_share"]:
        if entry["platform"] == "youtube":
            entry["views"] = yt_views
            entry["views_share_pct"] = yt_pct if custom_list else yt_pct
            entry["reach"] = yt_reach
            entry["watch_time_hours"] = yt_watch
            entry["interactions"] = yt_inter
            entry["followers_total"] = yt["channel_summary"]["subscriber_count"]
            entry["followers_gained"] = yt_sub_gain
            base_shares.append(entry)
        elif entry["platform"] == "instagram":
            entry["views"] = ig_views
            entry["views_share_pct"] = ig_pct
            entry["reach"] = ig_reach
            entry["watch_time_hours"] = ig_watch
            entry["interactions"] = ig_inter
            entry["followers_total"] = ig["profile_summary"]["followers_count"]
            entry["followers_gained"] = ig_fol_gain
            base_shares.append(entry)
        elif entry["platform"] == "facebook":
            entry["views"] = fb_views
            entry["views_share_pct"] = fb_pct if custom_list else round(max(0.0, 100.0 - yt_pct - ig_pct), 1)
            entry["reach"] = fb_reach
            entry["watch_time_hours"] = fb_watch
            entry["interactions"] = fb_inter
            entry["followers_total"] = fb["page_summary"]["followers_count"]
            entry["followers_gained"] = fb_fol_gain
            base_shares.append(entry)

    for cp in custom_list:
        cp_kpis = cp.get("kpis") or {}
        cv = int((cp_kpis.get("views") or {}).get("value") or 0)
        ci = int((cp_kpis.get("interactions") or {}).get("value") or 0)
        cf = int((cp_kpis.get("followers") or {}).get("value") or 0)
        base_shares.append(
            {
                "platform": cp["id"],
                "label": cp["name"],
                "views": cv,
                "views_share_pct": round((cv / max(1, tot_views)) * 100.0, 1),
                "reach": round(cv * 0.8),
                "watch_time_hours": 0.0,
                "interactions": ci,
                "followers_total": cf,
                "followers_gained": int(cp.get("followers_gained") or 0),
                "engagement_rate_pct": round((ci / max(1, cv)) * 100.0, 2),
                "avg_watch_seconds": 22.0,
                "hook_hold_pct": 70.0,
                "shares_per_1k": round((int((cp_kpis.get("shares") or {}).get("value") or 0) / max(1, cv)) * 1000.0, 1),
                "estimated_revenue_usd": 0.0,
            }
        )

    total["platform_share"] = base_shares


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


def collect_analytics_snapshot(
    cfg: AppConfig,
    date_range: str | int = "28d",
    dry_run: bool = False,
    youtube_service: Any | None = None,
    yt_analytics_service: Any | None = None,
    http_session: Any | None = None,
    allow_interactive_oauth: bool = False,
) -> dict[str, Any]:
    """Collect multi-platform analytics (live APIs when available, deterministic fallback otherwise)."""
    range_key, days = resolve_range_days(date_range)
    sched_summary = _read_scheduler_telemetry(cfg.schedule.state_file if cfg.schedule else None)

    if dry_run or cfg.uploader is None:
        return generate_demo_analytics_snapshot(
            cfg=cfg,
            date_range=range_key,
            scheduler_summary=sched_summary,
            data_mode="demo",
        )

    yt_status, yt_raw = fetch_youtube_analytics(
        uploader_cfg=cfg.uploader,
        days=days,
        youtube_service=youtube_service,
        yt_analytics_service=yt_analytics_service,
        allow_interactive_oauth=allow_interactive_oauth,
    )
    ig_status, ig_raw = fetch_instagram_analytics(
        uploader_cfg=cfg.uploader,
        days=days,
        http_session=http_session,
    )
    fb_status, fb_raw = fetch_facebook_analytics(
        uploader_cfg=cfg.uploader,
        days=days,
        http_session=http_session,
    )

    custom_results: list[tuple[str, ConnectedSourceStatus, dict[str, Any]]] = []
    for cp in cfg.custom_platforms:
        if not cp.enabled:
            continue
        if cp.analytics.enabled:
            c_status, c_raw = fetch_custom_platform_analytics(
                platform_cfg=cp,
                days=days,
                http_session=http_session,
                dry_run=dry_run,
            )
        else:
            c_status = ConnectedSourceStatus(
                connected=False,
                status="analytics_disabled",
                account_name=cp.name,
                account_id=cp.id,
            )
            c_raw = {}
        custom_results.append((cp.id, c_status, c_raw))

    connected_count = sum(1 for s in (yt_status, ig_status, fb_status) if s.connected) + sum(
        1 for _, s, _ in custom_results if s.connected
    )
    total_expected = 3 + len([c for c in cfg.custom_platforms if c.enabled and c.analytics.enabled])
    data_mode = (
        "live_api"
        if connected_count == total_expected
        else ("hybrid" if connected_count > 0 else "demo")
    )

    connected_map: dict[str, dict[str, Any]] = {
        "youtube": yt_status.to_dict(),
        "instagram": ig_status.to_dict(),
        "facebook": fb_status.to_dict(),
    }
    for cp_id, c_status, _ in custom_results:
        connected_map[cp_id] = c_status.to_dict()

    snapshot = generate_demo_analytics_snapshot(
        cfg=cfg,
        date_range=range_key,
        scheduler_summary=sched_summary,
        connected_sources=connected_map,
        data_mode=data_mode,
    )

    if yt_raw:
        _merge_live_youtube(snapshot, yt_raw)
    if ig_raw:
        _merge_live_instagram(snapshot, ig_raw)
    if fb_raw:
        _merge_live_facebook(snapshot, fb_raw)
    if custom_results:
        _merge_live_custom_platforms(snapshot, custom_results)

    if connected_count > 0 or snapshot.get("custom_platforms"):
        _recompute_total_rollup(snapshot)

    return snapshot
