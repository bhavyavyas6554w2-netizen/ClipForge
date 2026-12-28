"""Generic plug-and-play custom platform uploader (multipart_file or json_video_url)."""

from __future__ import annotations

import inspect
import logging
import os
from pathlib import Path
from typing import Any

import requests

from clipforge.config import CustomPlatformConfig, is_valid_env_var_name
from clipforge.security import redact_secrets, validate_credentialed_url, validate_http_url
from clipforge.uploader.models import PlatformUploadResult, UploadMetadata

logger = logging.getLogger(__name__)


def _send_http_request(
    http_client: Any,
    method: str,
    url: str,
    **kwargs: Any,
) -> Any:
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
        raise RuntimeError(f"HTTP redirect ({status_code}) rejected to protect custom upload credentials.")
    return resp


def upload_to_custom_platform(
    video_path: Path,
    metadata: UploadMetadata,
    platform_cfg: CustomPlatformConfig,
    request_timeout_seconds: int = 120,
    session: Any | None = None,
    dry_run: bool = False,
) -> PlatformUploadResult:
    """Upload one edited clip to a user-configured custom HTTP/REST API destination."""
    plat_id = platform_cfg.id
    up = platform_cfg.upload

    if not platform_cfg.enabled or not up.enabled:
        return PlatformUploadResult(
            platform=plat_id,
            clip_id=metadata.clip_id,
            success=True,
            dry_run=dry_run,
            status="disabled",
            details={"platform_name": platform_cfg.name},
        )

    method = (up.method or "POST").strip().upper()
    if method not in {"POST", "PUT"}:
        method = "POST"

    auth_type = (up.auth_type or "bearer").strip().lower()
    env_var = (up.api_key_env_var or "").strip()
    headers = dict(up.extra_headers)
    token = ""

    if auth_type != "none":
        if env_var and not is_valid_env_var_name(env_var):
            return PlatformUploadResult(
                platform=plat_id,
                clip_id=metadata.clip_id,
                success=False,
                dry_run=dry_run,
                status="invalid_env_var",
                error=(
                    "Invalid api_key_env_var configuration: provide an environment variable "
                    "NAME only, never a raw secret token."
                ),
            )
        token = os.getenv(env_var, "").strip() if env_var else ""
        if not dry_run and not token:
            return PlatformUploadResult(
                platform=plat_id,
                clip_id=metadata.clip_id,
                success=False,
                dry_run=False,
                status="missing_credentials",
                error=f"Environment variable '{env_var}' is not set.",
            )
        if token:
            header_name = (up.auth_header_name or "Authorization").strip() or "Authorization"
            headers[header_name] = f"Bearer {token}" if auth_type == "bearer" else token

    if dry_run:
        return PlatformUploadResult(
            platform=plat_id,
            clip_id=metadata.clip_id,
            success=True,
            dry_run=True,
            status="dry_run",
            details={
                "platform_name": platform_cfg.name,
                "endpoint_url": up.endpoint_url,
                "method": method,
                "payload_mode": up.payload_mode,
                "api_key_env_var": env_var,
            },
        )

    if not up.endpoint_url:
        return PlatformUploadResult(
            platform=plat_id,
            clip_id=metadata.clip_id,
            success=False,
            dry_run=False,
            status="missing_endpoint",
            error=f"Custom platform '{plat_id}' is missing upload.endpoint_url.",
        )

    http = session or requests
    payload_mode = (up.payload_mode or "multipart_file").strip().lower()

    has_credentials = bool(token) or any(
        k.strip().lower() in {"authorization", "x-api-key", "api-key", "x-auth-token", "cookie"}
        for k in headers
    )
    try:
        endpoint_url = validate_credentialed_url(
            up.endpoint_url,
            has_credentials=has_credentials,
            allow_loopback_http=False,
        )
        if payload_mode == "json_video_url":
            if not metadata.video_url:
                return PlatformUploadResult(
                    platform=plat_id,
                    clip_id=metadata.clip_id,
                    success=False,
                    dry_run=False,
                    status="missing_video_url",
                    error="json_video_url mode requires metadata.video_url (or --video-url / PUBLIC_VIDEO_BASE_URL).",
                )
            safe_video_url = validate_http_url(metadata.video_url)
            json_body: dict[str, Any] = {
                "clip_id": metadata.clip_id,
                "title": metadata.title,
                "description": metadata.description,
                "tags": list(metadata.tags),
                "channel_name": metadata.channel_name,
                "video_url": safe_video_url,
                **up.extra_fields,
            }
            resp = _send_http_request(
                http,
                method,
                endpoint_url,
                json=json_body,
                headers=headers,
                timeout=request_timeout_seconds,
            )
        else:
            video_path = Path(video_path)
            if not video_path.is_file():
                return PlatformUploadResult(
                    platform=plat_id,
                    clip_id=metadata.clip_id,
                    success=False,
                    dry_run=False,
                    status="missing_file",
                    error=f"Video file not found: {video_path}",
                )
            form_data = {
                "clip_id": metadata.clip_id,
                "title": metadata.title,
                "description": metadata.description,
                "tags": ",".join(metadata.tags),
                "channel_name": metadata.channel_name,
                **{str(k): str(v) for k, v in up.extra_fields.items()},
            }
            field_name = (up.file_field_name or "video").strip() or "video"
            with video_path.open("rb") as fh:
                resp = _send_http_request(
                    http,
                    method,
                    endpoint_url,
                    data=form_data,
                    files={field_name: (video_path.name, fh, "video/mp4")},
                    headers=headers,
                    timeout=request_timeout_seconds,
                )

        resp.raise_for_status()
        resp_data: dict[str, Any] = {}
        try:
            parsed = resp.json()
            if isinstance(parsed, dict):
                resp_data = parsed
        except Exception:
            resp_data = {}

        nested = resp_data.get("data") if isinstance(resp_data.get("data"), dict) else {}
        remote_id = resp_data.get("id") or resp_data.get("video_id") or nested.get("id")
        remote_url = resp_data.get("url") or resp_data.get("share_url") or nested.get("url")

        return PlatformUploadResult(
            platform=plat_id,
            clip_id=metadata.clip_id,
            success=True,
            dry_run=False,
            remote_id=str(remote_id) if remote_id is not None else None,
            remote_url=str(remote_url) if remote_url is not None else None,
            status="uploaded",
            details={"platform_name": platform_cfg.name, "response": resp_data},
        )
    except Exception as exc:
        safe_err = redact_secrets(str(exc), [token])
        logger.error("Custom platform '%s' upload failed: %s", plat_id, safe_err)
        return PlatformUploadResult(
            platform=plat_id,
            clip_id=metadata.clip_id,
            success=False,
            dry_run=False,
            status="error",
            error=safe_err,
        )
