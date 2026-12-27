"""YouTube Studio Analytics fetcher via YouTube Data API v3 & YouTube Analytics API v2."""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from clipforge.analytics.models import ConnectedSourceStatus
from clipforge.config import UploaderConfig
from clipforge.security import redact_secrets, write_private_text
from clipforge.uploader.youtube import load_youtube_credentials

logger = logging.getLogger(__name__)

YOUTUBE_DATA_SCOPES = ["https://www.googleapis.com/auth/youtube.readonly"]
YOUTUBE_ANALYTICS_SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
_ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$"
)


def parse_iso8601_duration(raw: str | None) -> int:
    """Parse an ISO-8601 duration string (e.g. 'PT45S', 'PT1M12S') into integer seconds."""
    if not raw:
        return 0
    m = _ISO_DURATION_RE.match(str(raw).strip())
    if not m:
        return 0
    days = int(m.group("days") or 0)
    hours = int(m.group("hours") or 0)
    minutes = int(m.group("minutes") or 0)
    seconds = int(m.group("seconds") or 0)
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _load_youtube_creds_for_analytics(
    uploader_cfg: UploaderConfig,
    allow_interactive_oauth: bool = False,
) -> Credentials:
    """Load YouTube OAuth credentials without forcing extra scopes that invalidate existing tokens."""
    raw_token_env = os.getenv("YOUTUBE_TOKEN_JSON", "").strip()
    if raw_token_env and not uploader_cfg.youtube_token_file.is_file():
        info = json.loads(raw_token_env)
        token_scopes = info.get("scopes") if isinstance(info.get("scopes"), list) else None
        creds = Credentials.from_authorized_user_info(info, token_scopes or None)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
        return creds

    token_path = uploader_cfg.youtube_token_file
    if token_path.is_file():
        try:
            info = json.loads(token_path.read_text(encoding="utf-8"))
            token_scopes = info.get("scopes") if isinstance(info.get("scopes"), list) else None
            creds = Credentials.from_authorized_user_file(str(token_path), token_scopes or None)
            if creds and creds.valid:
                return creds
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
                write_private_text(token_path, creds.to_json())
                return creds
        except Exception:
            pass

    return load_youtube_credentials(
        uploader_cfg=uploader_cfg,
        scopes=YOUTUBE_ANALYTICS_SCOPES,
        allow_interactive_oauth=allow_interactive_oauth,
    )


def _is_missing_credentials_error(exc: Exception) -> bool:
    if isinstance(exc, FileNotFoundError):
        return True
    msg = str(exc).lower()
    return (
        "not found" in msg
        or "no valid youtube oauth token" in msg
        or "interactive oauth is disabled" in msg
        or "require oauth2 user credentials" in msg
    )


def _parse_table_rows(response: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Convert YouTube Analytics API columnHeaders + rows response into list of dicts."""
    if not response:
        return []
    headers = [
        str(col.get("name", f"col_{idx}"))
        for idx, col in enumerate(response.get("columnHeaders") or [])
    ]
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
) -> tuple[list[dict[str, Any]], bool]:
    """Run a YouTube Analytics reports().query() call, returning (rows, succeeded)."""
    if yt_analytics_service is None:
        return [], False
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
        return _parse_table_rows(resp), True
    except Exception as exc:
        logger.debug("YouTube Analytics query (%s / %s) skipped: %s", dimensions, metrics, exc)
        return [], False


def _fetch_recent_channel_videos(
    youtube_service: Any,
    uploads_playlist_id: str | None,
    start_dt: date,
    limit: int = 50,
    include_all_dates: bool = False,
) -> list[dict[str, Any]]:
    """Fetch recent uploads and real per-video statistics via YouTube Data API v3."""
    if not uploads_playlist_id:
        return []

    video_ids: list[str] = []
    try:
        pl_resp = (
            youtube_service.playlistItems()
            .list(
                part="snippet,contentDetails",
                playlistId=uploads_playlist_id,
                maxResults=min(50, max(1, limit)),
            )
            .execute()
        )
        for item in pl_resp.get("items") or []:
            c_det = item.get("contentDetails") or {}
            snip = item.get("snippet") or {}
            res_id = snip.get("resourceId") or {}
            vid = str(c_det.get("videoId") or res_id.get("videoId") or "").strip()
            if vid:
                video_ids.append(vid)
    except Exception as exc:
        logger.debug("Could not list uploads playlist items: %s", exc)
        return []

    if not video_ids:
        return []

    videos_out: list[dict[str, Any]] = []
    try:
        v_resp = (
            youtube_service.videos()
            .list(part="snippet,statistics,contentDetails,status", id=",".join(video_ids[:50]))
            .execute()
        )
        for v_item in v_resp.get("items") or []:
            vid = str(v_item.get("id") or "").strip()
            if not vid:
                continue
            snip = v_item.get("snippet") or {}
            stats = v_item.get("statistics") or {}
            cdet = v_item.get("contentDetails") or {}
            status_obj = v_item.get("status") or {}

            pub_raw = str(snip.get("publishedAt") or "").strip()
            pub_date: date | None = None
            if pub_raw:
                try:
                    pub_date = datetime.fromisoformat(pub_raw.replace("Z", "+00:00")).date()
                except ValueError:
                    pub_date = None

            if not include_all_dates and pub_date is not None and pub_date < start_dt:
                continue

            videos_out.append(
                {
                    "video_id": vid,
                    "title": str(snip.get("title") or vid),
                    "description": str(snip.get("description") or ""),
                    "published_at": pub_raw,
                    "published_date": pub_date.isoformat() if pub_date else "",
                    "duration_seconds": parse_iso8601_duration(cdet.get("duration")),
                    "visibility": str(status_obj.get("privacyStatus") or "public").lower(),
                    "views": int(stats.get("viewCount") or 0),
                    "likes": int(stats.get("likeCount") or 0),
                    "comments": int(stats.get("commentCount") or 0),
                }
            )
    except Exception as exc:
        logger.debug("Could not hydrate YouTube video statistics: %s", exc)
        return []

    return videos_out


def fetch_youtube_analytics(
    uploader_cfg: UploaderConfig,
    days: int = 28,
    youtube_service: Any | None = None,
    yt_analytics_service: Any | None = None,
    allow_interactive_oauth: bool = False,
    date_range: str = "28d",
) -> tuple[ConnectedSourceStatus, dict[str, Any] | None]:
    """Fetch real YouTube Data v3 (+ Analytics v2 if scope is granted) metrics."""
    token_scopes: list[str] = []
    injected_services = youtube_service is not None

    try:
        if youtube_service is None:
            creds = _load_youtube_creds_for_analytics(
                uploader_cfg=uploader_cfg,
                allow_interactive_oauth=allow_interactive_oauth,
            )
            token_scopes = list(getattr(creds, "scopes", None) or [])
            youtube_service = build("youtube", "v3", credentials=creds, cache_discovery=False)
            if yt_analytics_service is None and (
                not token_scopes
                or "https://www.googleapis.com/auth/yt-analytics.readonly" in token_scopes
            ):
                try:
                    yt_analytics_service = build(
                        "youtubeAnalytics", "v2", credentials=creds, cache_discovery=False
                    )
                except Exception as exc:
                    logger.debug("YouTube Analytics v2 client skipped: %s", exc)
                    yt_analytics_service = None
    except Exception as exc:
        status_code = "not_connected" if _is_missing_credentials_error(exc) else "sync_error"
        return (
            ConnectedSourceStatus(
                connected=False,
                status=status_code,
                scopes=token_scopes,
                error=redact_secrets(str(exc)),
            ),
            None,
        )

    try:
        ch_resp = (
            youtube_service.channels()
            .list(part="snippet,statistics,contentDetails", mine=True)
            .execute()
        )
        items = ch_resp.get("items") or []
        if not items:
            return (
                ConnectedSourceStatus(
                    connected=False,
                    status="sync_error",
                    scopes=token_scopes,
                    error="No YouTube channel found for authenticated account.",
                ),
                None,
            )

        ch = items[0]
        channel_id = str(ch.get("id") or "")
        snippet = ch.get("snippet") or {}
        stats = ch.get("statistics") or {}
        related_playlists = (ch.get("contentDetails") or {}).get("relatedPlaylists") or {}
        uploads_playlist_id = related_playlists.get("uploads")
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

        recent_videos = _fetch_recent_channel_videos(
            youtube_service=youtube_service,
            uploads_playlist_id=uploads_playlist_id,
            start_dt=start_dt,
            include_all_dates=(date_range == "since_published"),
        )

        daily_rows, daily_ok = _safe_analytics_query(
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
        prev_rows, _ = _safe_analytics_query(
            yt_analytics_service,
            start_date=prev_start.isoformat(),
            end_date=prev_end.isoformat(),
            metrics="views,estimatedMinutesWatched,subscribersGained,subscribersLost",
        )
        traffic_rows, _ = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            dimensions="insightTrafficSourceType",
            metrics="views,estimatedMinutesWatched",
            sort="-views",
        )
        search_rows, _ = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            dimensions="insightTrafficSourceDetail",
            metrics="views",
            filters="insightTrafficSourceType==YT_SEARCH",
            sort="-views",
            max_results=10,
        )
        demo_rows, _ = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            dimensions="ageGroup,gender",
            metrics="viewerPercentage",
        )
        geo_rows, _ = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            dimensions="country",
            metrics="views,estimatedMinutesWatched",
            sort="-views",
            max_results=8,
        )
        sub_status_rows, _ = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            dimensions="subscribedStatus",
            metrics="views,estimatedMinutesWatched",
        )
        top_video_rows, _ = _safe_analytics_query(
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
        revenue_rows, revenue_ok = _safe_analytics_query(
            yt_analytics_service,
            start_date=s_str,
            end_date=e_str,
            metrics="estimatedRevenue,cpm,monetizedPlaybacks",
        )

        # Hydrate video titles/statistics for any videos returned by Analytics v2
        video_meta_map: dict[str, dict[str, Any]] = {
            v["video_id"]: v for v in recent_videos
        }
        missing_video_ids = [
            str(r.get("video"))
            for r in top_video_rows
            if r.get("video") and str(r.get("video")) not in video_meta_map
        ]
        if missing_video_ids:
            try:
                v_resp = (
                    youtube_service.videos()
                    .list(part="snippet,statistics,contentDetails,status", id=",".join(missing_video_ids[:50]))
                    .execute()
                )
                for v_item in v_resp.get("items") or []:
                    vid = str(v_item.get("id") or "")
                    if not vid:
                        continue
                    v_snip = v_item.get("snippet") or {}
                    v_stats = v_item.get("statistics") or {}
                    v_cdet = v_item.get("contentDetails") or {}
                    v_stat = v_item.get("status") or {}
                    video_meta_map[vid] = {
                        "video_id": vid,
                        "title": str(v_snip.get("title") or vid),
                        "description": str(v_snip.get("description") or ""),
                        "published_at": str(v_snip.get("publishedAt") or ""),
                        "duration_seconds": parse_iso8601_duration(v_cdet.get("duration")),
                        "visibility": str(v_stat.get("privacyStatus") or "public").lower(),
                        "views": int(v_stats.get("viewCount") or 0),
                        "likes": int(v_stats.get("likeCount") or 0),
                        "comments": int(v_stats.get("commentCount") or 0),
                    }
            except Exception as exc:
                logger.debug("Could not hydrate YouTube video snippets: %s", exc)

        analytics_available = bool(
            daily_ok
            or (injected_services and yt_analytics_service is not None and (daily_rows or revenue_rows or traffic_rows or geo_rows))
        )
        note: str | None = None
        if not analytics_available:
            note = (
                "Fetched YouTube Data API v3 channel & recent video metrics. "
                "Watch time, retention, and revenue are unavailable without yt-analytics.readonly scope."
            )
        elif not revenue_ok or not revenue_rows:
            note = "YouTube Analytics connected; revenue metrics unavailable or channel not monetized."

        status = ConnectedSourceStatus(
            connected=True,
            status="live",
            account_name=channel_title,
            account_id=channel_id,
            scopes=token_scopes or list(YOUTUBE_ANALYTICS_SCOPES if analytics_available else YOUTUBE_DATA_SCOPES),
            note=note,
        )
        payload = {
            "channel_summary": {
                "subscriber_count": sub_count,
                "total_channel_views": total_channel_views,
                "video_count": video_count,
                "channel_title": channel_title,
                "channel_id": channel_id,
            },
            "analytics_available": analytics_available,
            "note": note,
            "recent_videos": recent_videos,
            "daily_rows": daily_rows,
            "previous_summary": prev_rows[0] if prev_rows else {},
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
                status="sync_error",
                scopes=token_scopes,
                error=safe_err,
            ),
            None,
        )
