"""Lightweight local HTTP bridge serving /api/analytics for the ClipForge web UI."""

from __future__ import annotations

import json
import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse, urlsplit

from clipforge.analytics.aggregator import collect_analytics_snapshot
from clipforge.campaigns import (
    discover_campaigns_report,
    load_campaign_submissions,
    update_submission_status,
)
from clipforge.config import DEFAULT_CONFIG_PATH, load_config
from clipforge.security import redact_secrets

logger = logging.getLogger(__name__)

MAX_POST_BODY_BYTES = 64 * 1024
_LOCAL_CORS_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def _allowed_cors_origin(origin: str | None) -> str | None:
    """Allow CORS strictly for single-line local loopback origins."""
    raw = str(origin or "").strip()
    if not raw or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return None
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return None
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"}:
        return None
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        return None
    if parsed.path not in {"", "/"}:
        return None
    raw_host = (parsed.hostname or "").strip().lower().strip("[]")
    host_map = {"localhost": "localhost", "127.0.0.1": "127.0.0.1", "::1": "[::1]"}
    safe_host = host_map.get(raw_host)
    if safe_host is None:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is not None:
        return f"{scheme}://{safe_host}:{int(port)}"
    return f"{scheme}://{safe_host}"


def build_analytics_handler(config_path: Path = DEFAULT_CONFIG_PATH) -> type[BaseHTTPRequestHandler]:
    """Create a request handler bound to config_path."""

    class AnalyticsRequestHandler(BaseHTTPRequestHandler):
        def _send_security_cors_headers(self) -> None:
            origin = _allowed_cors_origin(self.headers.get("Origin"))
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")

        def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
            body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._send_security_cors_headers()
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(HTTPStatus.NO_CONTENT)
            self._send_security_cors_headers()
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/api/health":
                self._send_json({"ok": True, "service": "clipforge-analytics"})
                return

            if parsed.path == "/api/analytics":
                qs = parse_qs(parsed.query)
                date_range = (qs.get("range") or ["28d"])[0]
                dry_run_flag = (qs.get("dry_run") or ["0"])[0] in {"1", "true", "yes"}
                cfg = load_config(config_path)
                snapshot = collect_analytics_snapshot(
                    cfg=cfg,
                    date_range=date_range,
                    dry_run=dry_run_flag,
                )
                self._send_json(snapshot)
                return

            if parsed.path == "/api/campaigns/discover":
                qs = parse_qs(parsed.query)
                dry_run_flag = (qs.get("dry_run") or ["0"])[0] in {"1", "true", "yes"}
                if (qs.get("feed") or [None])[0]:
                    self._send_json(
                        {
                            "error": (
                                "Arbitrary ?feed= overrides are disabled over HTTP for SSRF/file safety; "
                                "configure campaigns.discovery_feed_url in config.json."
                            )
                        },
                        status=HTTPStatus.BAD_REQUEST,
                    )
                    return
                cfg = load_config(config_path)
                report = discover_campaigns_report(
                    campaigns_cfg=cfg.campaigns,
                    feed_override=None,
                    dry_run=dry_run_flag,
                )
                self._send_json(report)
                return

            if parsed.path == "/api/campaigns/submissions":
                cfg = load_config(config_path)
                records = load_campaign_submissions(cfg.campaigns.submissions_file)
                self._send_json(
                    {
                        "submissions_file": cfg.campaigns.submissions_file.name,
                        "count": len(records),
                        "submissions": records,
                    }
                )
                return

            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

        def _drain_small_body(self) -> None:
            try:
                raw_len = self.headers.get("Content-Length") or "0"
                length = int(raw_len)
                if 0 < length <= MAX_POST_BODY_BYTES:
                    self.rfile.read(length)
            except Exception:
                pass

        def _validate_post_csrf(self, *, require_json_ct: bool = True) -> bool:
            origin = self.headers.get("Origin")
            if origin is not None and _allowed_cors_origin(origin) is None:
                self._drain_small_body()
                self._send_json({"error": "Forbidden cross-origin POST request"}, status=HTTPStatus.FORBIDDEN)
                return False
            referer = self.headers.get("Referer")
            if origin is None and referer is not None and _allowed_cors_origin(referer) is None:
                self._drain_small_body()
                self._send_json({"error": "Forbidden cross-origin Referer on POST request"}, status=HTTPStatus.FORBIDDEN)
                return False
            if require_json_ct:
                ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if ctype != "application/json":
                    self._drain_small_body()
                    self._send_json(
                        {"error": "Content-Type must be application/json"},
                        status=HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                    )
                    return False
            return True

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/api/analytics/sync":
                if not self._validate_post_csrf(require_json_ct=False):
                    return
                qs = parse_qs(parsed.query)
                date_range = (qs.get("range") or ["28d"])[0]
                cfg = load_config(config_path)
                snapshot = collect_analytics_snapshot(cfg=cfg, date_range=date_range, dry_run=False)
                self._send_json(snapshot)
                return

            if parsed.path == "/api/campaigns/submissions/status":
                if not self._validate_post_csrf(require_json_ct=True):
                    return
                try:
                    raw_len = self.headers.get("Content-Length") or "0"
                    length = int(raw_len)
                    if length < 0:
                        self._send_json({"error": "Invalid Content-Length"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    if length > MAX_POST_BODY_BYTES:
                        self._send_json(
                            {"error": f"Request body exceeds {MAX_POST_BODY_BYTES} byte limit"},
                            status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                        )
                        return
                    body_bytes = self.rfile.read(length) if length > 0 else b"{}"
                    body = json.loads(body_bytes.decode("utf-8"))
                    if not isinstance(body, dict):
                        raise ValueError("JSON request body must be an object.")
                    sub_id = str(body.get("submission_id") or "").strip()
                    status = str(body.get("status") or "").strip()
                    cfg = load_config(config_path)
                    updated = update_submission_status(
                        cfg.campaigns.submissions_file,
                        submission_id=sub_id,
                        status=status,
                    )
                    if updated is None:
                        self._send_json({"error": "Submission not found"}, status=HTTPStatus.NOT_FOUND)
                        return
                    self._send_json({"submission": updated})
                except Exception as exc:
                    self._send_json(
                        {"error": redact_secrets(str(exc))},
                        status=HTTPStatus.BAD_REQUEST,
                    )
                return

            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

        def log_message(self, format: str, *args: Any) -> None:
            logger.info("Analytics HTTP: " + format, *args)

    return AnalyticsRequestHandler


def serve_analytics_api(
    config_path: Path = DEFAULT_CONFIG_PATH,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> None:
    """Start blocking local HTTP server for ClipForge Analytics API."""
    handler_cls = build_analytics_handler(config_path=config_path)
    server = ThreadingHTTPServer((host, port), handler_cls)
    logger.info("Serving ClipForge Analytics API on http://%s:%d/api/analytics", host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down ClipForge Analytics server.")
    finally:
        server.server_close()
