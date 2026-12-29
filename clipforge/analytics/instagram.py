"""Instagram Professional Insights fetcher via Meta Graph API v21.0."""

from __future__ import annotations

import inspect
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from clipforge.analytics.models import ConnectedSourceStatus
from clipforge.config import UploaderConfig
from clipforge.security import redact_secrets

logger = logging.getLogger(__name__)

GRAPH_BASE_URL = "https://graph.facebook.com"


def _graph_get_kwargs(http: Any, token: str, params: dict[str, Any], timeout: int) -> dict[str, Any]:
    """Pass Meta token via Authorization header when the HTTP client accepts headers, avoiding URL query leaks."""
    clean_params = {k: v for k, v in params.items() if k != "access_token"}
    supports_headers = http is requests
    if not supports_headers:
        try:
            sig = inspect.signature(http.get)
            supports_headers = "headers" in sig.parameters or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
            )
        except (TypeError, ValueError):
            supports_headers = False
    if supports_headers:
        return {"params": clean_params, "headers": {"Authorization": f"Bearer {token}"}, "timeout": timeout}
    return {"params": {**clean_params, "access_token": token}, "timeout": timeout}


def _extract_meta_error_details(payload: Any) -> str:
    """Extract formatted Meta Graph API error details (code, subcode, type, message) from JSON."""
    if not isinstance(payload, dict):
        return ""
    err_obj = payload.get("error")
    if not isinstance(err_obj, dict):
        return ""

    meta_parts: list[str] = []
    err_code = err_obj.get("code")
    if isinstance(err_code, (int, str)) and not isinstance(err_code, bool) and str(err_code).strip():
        meta_parts.append(f"code={str(err_code).strip()}")
    err_subcode = err_obj.get("error_subcode")
    if isinstance(err_subcode, (int, str)) and not isinstance(err_subcode, bool) and str(err_subcode).strip():
        meta_parts.append(f"subcode={str(err_subcode).strip()}")
    err_type = err_obj.get("type")
    if isinstance(err_type, str) and err_type.strip():
        meta_parts.append(f"type={err_type.strip()}")

    err_msg = err_obj.get("message")
    msg_str = err_msg.strip() if isinstance(err_msg, str) and err_msg.strip() else ""
    if not meta_parts and not msg_str:
        return ""

    header = f"Meta Graph API ({', '.join(meta_parts)})" if meta_parts else "Meta Graph API"
    return f"{header}: {msg_str}" if msg_str else header


def _format_graph_error(
    exc: Exception,
    response: Any = None,
    token: str = "",
) -> str:
    """Format a Meta Graph API exception with redacted JSON error.message and error.code."""
    base_msg = str(exc).strip() or type(exc).__name__
    resp = getattr(exc, "response", None)
    if resp is None:
        resp = response

    detail = ""
    if resp is not None:
        payload: Any = None
        try:
            payload = resp.json()
        except Exception:
            raw_text = getattr(resp, "text", None)
            if isinstance(raw_text, str) and raw_text.strip():
                try:
                    payload = json.loads(raw_text)
                except Exception:
                    payload = None
        detail = _extract_meta_error_details(payload)

    combined = f"{base_msg} | {detail}" if detail else base_msg
    return redact_secrets(combined, [token])


def _safe_graph_get(
    http: Any,
    url: str,
    params: dict[str, Any],
    timeout: int,
    token: str = "",
    platform_label: str = "Instagram",
) -> dict[str, Any]:
    """Perform a Meta Graph API GET request, returning {} on non-fatal insight metric failures."""
    resp: Any = None
    try:
        kwargs = _graph_get_kwargs(http, token, params, timeout) if token else {"params": params, "timeout": timeout}
        resp = http.get(url, **kwargs)
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        safe_err = _format_graph_error(exc, response=resp, token=token)
        logger.debug("%s Graph API GET %s skipped: %s", platform_label, redact_secrets(url, [token]), safe_err)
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
                status="not_connected",
                error="INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_IG_USER_ID are not set in .env.",
            ),
            None,
        )

    http = http_session or requests
    api_ver = uploader_cfg.instagram_graph_api_version
    timeout = uploader_cfg.request_timeout_seconds
    base = f"{GRAPH_BASE_URL}/{api_ver}/{ig_id}"

    profile_resp: Any = None
    try:
        req_kwargs = _graph_get_kwargs(
            http,
            token,
            {"fields": "id,username,followers_count,media_count"},
            timeout,
        )
        profile_resp = http.get(base, **req_kwargs)
        profile_resp.raise_for_status()
        raw_profile = profile_resp.json()
        if not isinstance(raw_profile, dict):
            raise ValueError("Instagram Graph API profile payload is not a JSON object")
        if isinstance(raw_profile.get("error"), dict):
            raise ValueError("Instagram Graph API returned an error response")
        profile = raw_profile
    except Exception as exc:
        safe_err = _format_graph_error(exc, response=profile_resp, token=token)
        logger.warning("Instagram Analytics fetch failed for %s: %s", ig_id, safe_err)
        return (
            ConnectedSourceStatus(
                connected=False,
                status="sync_error",
                account_id=ig_id,
                error=safe_err,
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
        },
        timeout,
        token=token,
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
        },
        timeout,
        token=token,
    )
    demographics_raw = _safe_graph_get(
        http,
        f"{base}/insights",
        {
            "metric": "follower_demographics",
            "period": "lifetime",
            "metric_type": "total_value",
            "breakdown": "age,gender,country,city",
        },
        timeout,
        token=token,
    )

    media_list_raw = _safe_graph_get(
        http,
        f"{base}/media",
        {
            "fields": "id,caption,media_type,media_product_type,timestamp,like_count,comments_count,permalink",
            "limit": 20,
        },
        timeout,
        token=token,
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
            },
            timeout,
            token=token,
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

    try:
        followers_count = int(profile.get("followers_count") or 0)
    except (TypeError, ValueError):
        followers_count = 0
    try:
        media_count = int(profile.get("media_count") or 0)
    except (TypeError, ValueError):
        media_count = 0

    username = str(profile.get("username") or ig_id)
    status = ConnectedSourceStatus(
        connected=True,
        status="live",
        account_name=f"@{username.lstrip('@')}",
        account_id=str(profile.get("id") or ig_id),
    )
    payload = {
        "profile_summary": {
            "username": f"@{username.lstrip('@')}",
            "followers_count": followers_count,
            "media_count": media_count,
        },
        "account_daily": account_daily.get("data") or [],
        "account_totals": _extract_metric_total(account_totals),
        "demographics": demographics_raw.get("data") or [],
        "reels": reels_items,
    }
    return status, payload
