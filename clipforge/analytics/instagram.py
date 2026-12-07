"""Instagram Professional Insights fetcher via Meta Graph API v21.0."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from clipforge.analytics.models import ConnectedSourceStatus
from clipforge.config import UploaderConfig

logger = logging.getLogger(__name__)

GRAPH_BASE_URL = "https://graph.facebook.com"


def _safe_graph_get(
    http: Any,
    url: str,
    params: dict[str, Any],
    timeout: int,
) -> dict[str, Any]:
    """Perform a Meta Graph API GET request, returning {} on non-fatal insight metric failures."""
    try:
        resp = http.get(url, params=params, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        logger.debug("Instagram Graph API GET %s skipped: %s", url, exc)
        return {}


def _extract_metric_total(insights_payload: dict[str, Any]) -> dict[str, float]:
    """Extract {metric_name: total_value_or_sum} from Graph API /insights payload."""
    out: dict[str, float] = {}
    for entry in insights_payload.get("data") or []:
        name = str(entry.get("name") or "")
        if not name:
            continue
        total_val = entry.get("total_value")
        if isinstance(total_val, dict) and "value" in total_val:
            try:
                out[name] = float(total_val["value"])
                continue
            except (TypeError, ValueError):
                pass
        values = entry.get("values") or []
        total = 0.0
        for v in values:
            raw = v.get("value")
            if isinstance(raw, (int, float)):
                total += float(raw)
        out[name] = total
    return out


def fetch_instagram_analytics(
    uploader_cfg: UploaderConfig,
    days: int = 28,
    http_session: Any | None = None,
) -> tuple[ConnectedSourceStatus, dict[str, Any] | None]:
    """Fetch live Instagram Professional Dashboard & Reels insights via Meta Graph API."""
    token = uploader_cfg.instagram_access_token
    ig_id = uploader_cfg.instagram_ig_user_id
    if not token or not ig_id:
        return (
            ConnectedSourceStatus(
                connected=False,
                status="not_configured",
                error="INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_IG_USER_ID are not set in .env.",
            ),
            None,
        )

    http = http_session or requests
    api_ver = uploader_cfg.instagram_graph_api_version
    timeout = uploader_cfg.request_timeout_seconds
    base = f"{GRAPH_BASE_URL}/{api_ver}/{ig_id}"

    try:
        profile_resp = http.get(
            base,
            params={
                "fields": "id,username,followers_count,media_count",
                "access_token": token,
            },
            timeout=timeout,
        )
        profile_resp.raise_for_status()
        profile = profile_resp.json() or {}
    except Exception as exc:
        return (
            ConnectedSourceStatus(
                connected=False,
                status="api_error",
                account_id=ig_id,
                error=str(exc),
            ),
            None,
        )

    now_utc = datetime.now(timezone.utc)
    since_ts = int((now_utc - timedelta(days=max(1, days))).timestamp())
    until_ts = int(now_utc.timestamp())

    # Account-level daily insights (Graph API v21+ unified views + reach + accounts_engaged)
    account_daily = _safe_graph_get(
        http,
        f"{base}/insights",
        {
            "metric": "reach,follower_count,profile_views",
            "period": "day",
            "since": since_ts,
            "until": until_ts,
            "access_token": token,
        },
        timeout,
    )
    account_totals = _safe_graph_get(
        http,
        f"{base}/insights",
        {
            "metric": "views,reach,accounts_engaged,profile_views,website_clicks,follows_and_unfollows",
            "period": "day",
            "metric_type": "total_value",
            "since": since_ts,
            "until": until_ts,
            "access_token": token,
        },
        timeout,
    )
    demographics_raw = _safe_graph_get(
        http,
        f"{base}/insights",
        {
            "metric": "follower_demographics",
            "period": "lifetime",
            "metric_type": "total_value",
            "breakdown": "age,gender,country,city",
            "access_token": token,
        },
        timeout,
    )

    media_list_raw = _safe_graph_get(
        http,
        f"{base}/media",
        {
            "fields": "id,caption,media_type,media_product_type,timestamp,like_count,comments_count,permalink",
            "limit": 20,
            "access_token": token,
        },
        timeout,
    )

    reels_items: list[dict[str, Any]] = []
    for item in (media_list_raw.get("data") or [])[:15]:
        media_id = str(item.get("id") or "")
        if not media_id:
            continue
        product_type = str(item.get("media_product_type") or "").upper()
        if product_type and product_type != "REELS":
            continue
        m_insights = _safe_graph_get(
            http,
            f"{GRAPH_BASE_URL}/{api_ver}/{media_id}/insights",
            {
                "metric": (
                    "views,reach,saved,shares,likes,comments,"
                    "ig_reels_avg_watch_time,ig_reels_video_view_total_time,reels_skip_rate"
                ),
                "access_token": token,
            },
            timeout,
        )
        metrics_map = _extract_metric_total(m_insights)
        reels_items.append(
            {
                "media_id": media_id,
                "caption": str(item.get("caption") or ""),
                "timestamp": str(item.get("timestamp") or ""),
                "permalink": str(item.get("permalink") or ""),
                "like_count": int(item.get("like_count") or metrics_map.get("likes") or 0),
                "comments_count": int(item.get("comments_count") or metrics_map.get("comments") or 0),
                "metrics": metrics_map,
            }
        )

    username = str(profile.get("username") or ig_id)
    status = ConnectedSourceStatus(
        connected=True,
        status="connected",
        account_name=f"@{username.lstrip('@')}",
        account_id=str(profile.get("id") or ig_id),
    )
    payload = {
        "profile_summary": {
            "username": f"@{username.lstrip('@')}",
            "followers_count": int(profile.get("followers_count") or 0),
            "media_count": int(profile.get("media_count") or 0),
        },
        "account_daily": account_daily.get("data") or [],
        "account_totals": _extract_metric_total(account_totals),
        "demographics": demographics_raw.get("data") or [],
        "reels": reels_items,
    }
    return status, payload
