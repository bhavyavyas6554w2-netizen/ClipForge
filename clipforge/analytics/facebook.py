"""Facebook Page & Reels Insights fetcher via Meta Graph API v21.0."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from clipforge.analytics.instagram import (
    _format_graph_error,
    _graph_get_kwargs,
    _safe_graph_get as _shared_safe_graph_get,
)
from clipforge.analytics.models import ConnectedSourceStatus
from clipforge.config import UploaderConfig

logger = logging.getLogger(__name__)

GRAPH_BASE_URL = "https://graph.facebook.com"


def _safe_graph_get(
    http: Any,
    url: str,
    params: dict[str, Any],
    timeout: int,
    token: str = "",
) -> dict[str, Any]:
    return _shared_safe_graph_get(
        http,
        url,
        params,
        timeout,
        token=token,
        platform_label="Facebook",
    )


def _extract_video_insights(payload: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for entry in payload.get("data") or []:
        name = str(entry.get("name") or "")
        values = entry.get("values") or []
        if not name or not values:
            continue
        out[name] = values[0].get("value")
    return out


def fetch_facebook_analytics(
    uploader_cfg: UploaderConfig,
    days: int = 28,
    http_session: Any | None = None,
) -> tuple[ConnectedSourceStatus, dict[str, Any] | None]:
    """Fetch live Facebook Page & Reels insights via Meta Graph API v21.0."""
    token = uploader_cfg.facebook_access_token
    page_id = uploader_cfg.facebook_page_id
    if not token or not page_id:
        return (
            ConnectedSourceStatus(
                connected=False,
                status="not_connected",
                error="FACEBOOK_ACCESS_TOKEN and FACEBOOK_PAGE_ID are not set in .env.",
            ),
            None,
        )

    http = http_session or requests
    api_ver = uploader_cfg.facebook_graph_api_version
    timeout = uploader_cfg.request_timeout_seconds
    base = f"{GRAPH_BASE_URL}/{api_ver}/{page_id}"

    page_resp: Any = None
    try:
        req_kwargs = _graph_get_kwargs(
            http,
            token,
            {"fields": "id,name,followers_count,fan_count"},
            timeout,
        )
        page_resp = http.get(base, **req_kwargs)
        page_resp.raise_for_status()
        raw_page = page_resp.json()
        if not isinstance(raw_page, dict):
            raise ValueError("Facebook Graph API page payload is not a JSON object")
        if isinstance(raw_page.get("error"), dict):
            raise ValueError("Facebook Graph API returned an error response")
        page_info = raw_page
    except Exception as exc:
        safe_err = _format_graph_error(exc, response=page_resp, token=token)
        logger.warning("Facebook Analytics fetch failed for %s: %s", page_id, safe_err)
        return (
            ConnectedSourceStatus(
                connected=False,
                status="sync_error",
                account_id=page_id,
                error=safe_err,
            ),
            None,
        )

    now_utc = datetime.now(timezone.utc)
    since_ts = int((now_utc - timedelta(days=max(1, days))).timestamp())
    until_ts = int(now_utc.timestamp())

    page_insights = _safe_graph_get(
        http,
        f"{base}/insights",
        {
            "metric": (
                "page_views_total,page_impressions_unique,page_post_engagements,"
                "page_follows,page_video_views,page_actions_post_reactions_total"
            ),
            "period": "day",
            "since": since_ts,
            "until": until_ts,
        },
        timeout,
        token=token,
    )

    reels_resp = _safe_graph_get(
        http,
        f"{base}/video_reels",
        {
            "fields": "id,description,created_time,length,permalink_url",
            "limit": 20,
        },
        timeout,
        token=token,
    )

    reels_items: list[dict[str, Any]] = []
    for reel in (reels_resp.get("data") or [])[:15]:
        vid = str(reel.get("id") or "")
        if not vid:
            continue
        v_ins = _safe_graph_get(
            http,
            f"{GRAPH_BASE_URL}/{api_ver}/{vid}/video_insights",
            {
                "metric": (
                    "total_video_views,total_video_views_unique,total_video_3s_views,"
                    "total_video_60s_views,total_video_view_total_time,"
                    "total_video_avg_time_watched,total_video_reactions_by_type_total"
                ),
            },
            timeout,
            token=token,
        )
        reels_items.append(
            {
                "video_id": vid,
                "description": str(reel.get("description") or ""),
                "created_time": str(reel.get("created_time") or ""),
                "length": float(reel.get("length") or 0),
                "permalink_url": str(reel.get("permalink_url") or ""),
                "insights": _extract_video_insights(v_ins),
            }
        )

    try:
        followers_count = int(page_info.get("followers_count") or 0)
    except (TypeError, ValueError):
        followers_count = 0
    try:
        fan_count = int(page_info.get("fan_count") or 0)
    except (TypeError, ValueError):
        fan_count = 0

    page_name = str(page_info.get("name") or page_id)
    status = ConnectedSourceStatus(
        connected=True,
        status="live",
        account_name=page_name,
        account_id=str(page_info.get("id") or page_id),
    )
    payload = {
        "page_summary": {
            "page_name": page_name,
            "followers_count": followers_count,
            "page_likes": fan_count,
        },
        "page_insights": page_insights.get("data") or [],
        "reels": reels_items,
    }
    return status, payload
