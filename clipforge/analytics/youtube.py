"""YouTube Studio Analytics fetcher via YouTube Data API v3 & YouTube Analytics API v2."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from googleapiclient.discovery import build

from clipforge.analytics.models import ConnectedSourceStatus
from clipforge.config import UploaderConfig
from clipforge.security import redact_secrets
from clipforge.uploader.youtube import load_youtube_credentials

logger = logging.getLogger(__name__)

YOUTUBE_ANALYTICS_SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def _parse_table_rows(response: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Convert YouTube Analytics API columnHeaders + rows response into list of dicts."""
    if not response:
        return []
    headers = [str(col.get("name", f"col_{idx}")) for idx, col in enumerate(response.get("columnHeaders") or [])]
    rows = response.get("rows") or []
    result: list[dict[str, Any]] = []
    for row in rows:
        item: dict[str, Any] = {}
        for idx, val in enumerate(row):
            key = headers[idx] if idx < len(headers) else f"col_{idx}"
            item[key] = val
        result.append(item)
    return result


def _safe_analytics_query(
    yt_analytics_service: Any,
    *,
    ids: str = "channel==MINE",
    start_date: str,
    end_date: str,
    metrics: str,
    dimensions: str | None = None,
    filters: str | None = None,
    sort: str | None = None,
    max_results: int | None = None,
) -> list[dict[str, Any]]:
    """Run a YouTube Analytics reports().query() call, returning [] if unsupported or forbidden."""
    params: dict[str, Any] = {
        "ids": ids,
        "startDate": start_date,
        "endDate": end_date,
        "metrics": metrics,
    }
    if dimensions:
        params["dimensions"] = dimensions
    if filters:
        params["filters"] = filters
    if sort:
        params["sort"] = sort
    if max_results is not None:
        params["maxResults"] = max_results

    try:
        resp = yt_analytics_service.reports().query(**params).execute()
        return _parse_table_rows(resp)
    except Exception as exc:
        logger.debug("YouTube Analytics query (%s / %s) skipped: %s", dimensions, metrics, exc)
        return []


def fetch_youtube_analytics(
    uploader_cfg: UploaderConfig,
    days: int = 28,
    youtube_service: Any | None = None,
    yt_analytics_service: Any | None = None,
    allow_interactive_oauth: bool = False,
) -> tuple[ConnectedSourceStatus, dict[str, Any] | None]:
    """Fetch live YouTube Data v3 + Analytics v2 metrics for the connected channel."""
    try:
        if youtube_service is None or yt_analytics_service is None:
            creds = load_youtube_credentials(
                uploader_cfg=uploader_cfg,
                scopes=YOUTUBE_ANALYTICS_SCOPES,
                allow_interactive_oauth=allow_interactive_oauth,
            )
            youtube_service = youtube_service or build("youtube", "v3", credentials=creds)
            yt_analytics_service = yt_analytics_service or build(
                "youtubeAnalytics", "v2", credentials=creds
            )
    except Exception as exc:
        return (
            ConnectedSourceStatus(
                connected=False,
                status="not_configured",
                scopes=list(YOUTUBE_ANALYTICS_SCOPES),
                error=redact_secrets(str(exc)),
            ),
            None,
        )

    try:
        ch_resp = youtube_service.channels().list(part="snippet,statistics", mine=True).execute()
        items = ch_resp.get("items") or []
        if not items:
            return (
                ConnectedSourceStatus(
                    connected=False,
                    status="no_channel",
                    scopes=list(YOUTUBE_ANALYTICS_SCOPES),
                    error="No YouTube channel found for authenticated account.",
                ),
                None,
            )

        ch = items[0]
        channel_id = str(ch.get("id") or "")
        snippet = ch.get("snippet") or {}
        stats = ch.get("statistics") or {}
        channel_title = str(snippet.get("title") or "YouTube Channel")
        sub_count = int(stats.get("subscriberCount") or 0)
        total_channel_views = int(stats.get("viewCount") or 0)
        video_count = int(stats.get("videoCount") or 0)

        end_dt = date.today()
        start_dt = end_dt - timedelta(days=max(1, days) - 1)
        prev_end = start_dt - timedelta(days=1)
        prev_start = prev_end - timedelta(days=max(1, days) - 1)

        s_str = start_dt.isoformat()
        e_str = end_dt.isoformat()

        daily_rows = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            dimensions="day",
            metrics=(
                "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,"
                "subscribersGained,subscribersLost,likes,dislikes,comments,shares"
            ),
            sort="day",
        )
        prev_rows = _safe_analytics_query(
            yt_analytics_service,
            start_date=prev_start.isoformat(),
            end_date=prev_end.isoformat(),
            metrics="views,estimatedMinutesWatched,subscribersGained,subscribersLost",
        )
        shorts_rows = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            metrics="views,estimatedMinutesWatched,subscribersGained,likes,comments,shares",
            filters="creatorContentType==SHORTS",
        )
        traffic_rows = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            dimensions="insightTrafficSourceType",
            metrics="views,estimatedMinutesWatched",
            sort="-views",
        )
        search_rows = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            dimensions="insightTrafficSourceDetail",
            metrics="views",
            filters="insightTrafficSourceType==YT_SEARCH",
            sort="-views",
            max_results=10,
        )
        demo_rows = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            dimensions="ageGroup,gender",
            metrics="viewerPercentage",
        )
        geo_rows = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            dimensions="country",
            metrics="views,estimatedMinutesWatched",
            sort="-views",
            max_results=8,
        )
        sub_status_rows = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            dimensions="subscribedStatus",
            metrics="views,estimatedMinutesWatched",
        )
        top_video_rows = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            dimensions="video",
            metrics=(
                "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,"
                "likes,comments,shares,subscribersGained"
            ),
            sort="-views",
            max_results=15,
        )
        revenue_rows = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            metrics="estimatedRevenue,cpm,monetizedPlaybacks",
        )

        # Hydrate video titles from YouTube Data API v3
        video_meta_map: dict[str, dict[str, Any]] = {}
        video_ids = [str(r.get("video")) for r in top_video_rows if r.get("video")]
        if video_ids:
            try:
                v_resp = (
                    youtube_service.videos()
                    .list(part="snippet,contentDetails", id=",".join(video_ids[:50]))
                    .execute()
                )
                for v_item in v_resp.get("items") or []:
                    vid = str(v_item.get("id") or "")
                    v_snip = v_item.get("snippet") or {}
                    video_meta_map[vid] = {
                        "title": str(v_snip.get("title") or vid),
                        "published_at": str(v_snip.get("publishedAt") or ""),
                    }
            except Exception as exc:
                logger.debug("Could not hydrate YouTube video snippets: %s", exc)

        status = ConnectedSourceStatus(
            connected=True,
            status="connected",
            account_name=channel_title,
            account_id=channel_id,
            scopes=list(YOUTUBE_ANALYTICS_SCOPES),
        )
        payload = {
            "channel_summary": {
                "subscriber_count": sub_count,
                "total_channel_views": total_channel_views,
                "video_count": video_count,
                "channel_title": channel_title,
                "channel_id": channel_id,
            },
            "daily_rows": daily_rows,
            "previous_summary": prev_rows[0] if prev_rows else {},
            "shorts_summary": shorts_rows[0] if shorts_rows else {},
            "traffic_rows": traffic_rows,
            "search_rows": search_rows,
            "demographic_rows": demo_rows,
            "geography_rows": geo_rows,
            "subscribed_status_rows": sub_status_rows,
            "top_video_rows": top_video_rows,
            "video_meta_map": video_meta_map,
            "revenue_summary": revenue_rows[0] if revenue_rows else {},
        }
        return status, payload
    except Exception as exc:
        safe_err = redact_secrets(str(exc))
        logger.warning("YouTube Analytics fetch failed: %s", safe_err)
        return (
            ConnectedSourceStatus(
                connected=False,
                status="api_error",
                scopes=list(YOUTUBE_ANALYTICS_SCOPES),
                error=safe_err,
            ),
            None,
        )
