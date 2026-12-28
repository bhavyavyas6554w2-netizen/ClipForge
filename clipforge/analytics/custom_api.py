"""Dynamic analytics collector for user-defined custom API platforms."""

from __future__ import annotations

import inspect
import logging
import os
from typing import Any

import requests

from clipforge.analytics.models import ConnectedSourceStatus
from clipforge.config import CustomPlatformConfig, is_valid_env_var_name
from clipforge.security import redact_secrets, validate_credentialed_url

logger = logging.getLogger(__name__)


def resolve_dot_path(payload: Any, path: str, default: Any = None) -> Any:
    """Resolve a dot-notation JSON path (e.g. 'data.stats.views' or 'items.0.count')."""
    if not path or payload is None:
        return default
    cur = payload
    for part in str(path).strip().split("."):
        if not part:
            continue
        if isinstance(cur, dict):
            if part not in cur:
                return default
            cur = cur[part]
        elif isinstance(cur, list):
            try:
                idx = int(part)
                cur = cur[idx]
            except (ValueError, IndexError):
                return default
        else:
            return default
    return cur


def _to_number(val: Any, fallback: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return fallback
    try:
        return max(0, int(round(float(val))))
    except (TypeError, ValueError):
        return fallback


def _send_analytics_request(http_client: Any, method: str, url: str, **kwargs: Any) -> Any:
    fn = http_client.request if hasattr(http_client, "request") else getattr(http_client, method.lower())
    call_kwargs = dict(kwargs)
    try:
        sig = inspect.signature(fn)
        if any(p.kind == inspect.Parameter.VAR_KEYWORD or p.name == "allow_redirects" for p in sig.parameters.values()):
            call_kwargs["allow_redirects"] = False
    except (TypeError, ValueError):
        pass
    resp = fn(method, url, **call_kwargs) if hasattr(http_client, "request") else fn(url, **call_kwargs)
    status_code = getattr(resp, "status_code", None)
    if isinstance(status_code, int) and 300 <= status_code < 400:
        raise RuntimeError(f"HTTP redirect ({status_code}) rejected to protect custom analytics credentials.")
    return resp


def fetch_custom_platform_analytics(
    platform_cfg: CustomPlatformConfig,
    days: int = 28,
    http_session: Any | None = None,
    dry_run: bool = False,
) -> tuple[ConnectedSourceStatus, dict[str, Any]]:
    """Fetch analytics for one custom platform via its configured REST endpoint and dot-paths."""
    an = platform_cfg.analytics
    if not platform_cfg.enabled or not an.enabled:
        return (
            ConnectedSourceStatus(
                connected=False,
                status="disabled",
                account_name=platform_cfg.name,
                account_id=platform_cfg.id,
            ),
            {},
        )

    if dry_run:
        return (
            ConnectedSourceStatus(
                connected=False,
                status="not_connected",
                account_name=platform_cfg.name,
                account_id=platform_cfg.id,
            ),
            {},
        )

    if not an.endpoint_url:
        return (
            ConnectedSourceStatus(
                connected=False,
                status="not_connected",
                account_name=platform_cfg.name,
                account_id=platform_cfg.id,
                error="Missing analytics.endpoint_url",
            ),
            {},
        )

    headers: dict[str, str] = {}
    auth_type = (an.auth_type or "bearer").strip().lower()
    env_var = (an.api_key_env_var or "").strip()
    token = ""
    if auth_type != "none":
        if env_var and not is_valid_env_var_name(env_var):
            return (
                ConnectedSourceStatus(
                    connected=False,
                    status="invalid_env_var",
                    account_name=platform_cfg.name,
                    account_id=platform_cfg.id,
                    error="Invalid api_key_env_var configuration: provide an env var NAME only.",
                ),
                {},
            )
        token = os.getenv(env_var, "").strip() if env_var else ""
        if not token:
            return (
                ConnectedSourceStatus(
                    connected=False,
                    status="not_connected",
                    account_name=platform_cfg.name,
                    account_id=platform_cfg.id,
                    error=f"Missing environment variable '{env_var}'",
                ),
                {},
            )
        header_name = (an.auth_header_name or "Authorization").strip() or "Authorization"
        headers[header_name] = f"Bearer {token}" if auth_type == "bearer" else token

    http = http_session or requests
    method = (an.method or "GET").strip().upper()
    if method not in {"GET", "POST"}:
        method = "GET"

    has_credentials = bool(token) or bool(headers)
    try:
        endpoint_url = validate_credentialed_url(
            an.endpoint_url,
            has_credentials=has_credentials,
            allow_loopback_http=False,
        )
        req_kwargs: dict[str, Any] = {"headers": headers, "timeout": 30}
        if method == "POST":
            req_kwargs["json"] = {"days": days}
        else:
            req_kwargs["params"] = {"days": days}
        resp = _send_analytics_request(http, method, endpoint_url, **req_kwargs)
        resp.raise_for_status()
        payload = resp.json()

        mmap = an.metrics_map
        views = _to_number(resolve_dot_path(payload, mmap.views_path, 0))
        likes = _to_number(resolve_dot_path(payload, mmap.likes_path, 0))
        comments = _to_number(resolve_dot_path(payload, mmap.comments_path, 0))
        shares = _to_number(resolve_dot_path(payload, mmap.shares_path, 0))
        followers = _to_number(resolve_dot_path(payload, mmap.followers_path, 0))

        return (
            ConnectedSourceStatus(
                connected=True,
                status="live",
                account_name=platform_cfg.name,
                account_id=platform_cfg.id,
            ),
            {
                "views": views,
                "likes": likes,
                "comments": comments,
                "shares": shares,
                "followers": followers,
                "interactions": likes + comments + shares,
                "raw": payload,
            },
        )
    except Exception as exc:
        safe_err = redact_secrets(str(exc), [token])
        logger.warning("Custom analytics fetch failed for '%s': %s", platform_cfg.id, safe_err)
        return (
            ConnectedSourceStatus(
                connected=False,
                status="sync_error",
                account_name=platform_cfg.name,
                account_id=platform_cfg.id,
                error=safe_err,
            ),
            {},
        )
