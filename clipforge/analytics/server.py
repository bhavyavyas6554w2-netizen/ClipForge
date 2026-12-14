"""Lightweight local HTTP bridge serving /api/analytics for the ClipForge web UI."""

from __future__ import annotations

import json
import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from clipforge.analytics.aggregator import collect_analytics_snapshot
from clipforge.campaigns import (
    discover_campaigns_report,
    load_campaign_submissions,
    update_submission_status,
)
from clipforge.config import DEFAULT_CONFIG_PATH, load_config

logger = logging.getLogger(__name__)


def build_analytics_handler(config_path: Path = DEFAULT_CONFIG_PATH) -> type[BaseHTTPRequestHandler]:
    """Create a request handler bound to config_path."""

    class AnalyticsRequestHandler(BaseHTTPRequestHandler):
        def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
            body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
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
                feed_override = (qs.get("feed") or [None])[0]
                cfg = load_config(config_path)
                report = discover_campaigns_report(
                    campaigns_cfg=cfg.campaigns,
                    feed_override=feed_override,
                    dry_run=dry_run_flag or not bool(cfg.campaigns.discovery_feed_url),
                )
                self._send_json(report)
                return

            if parsed.path == "/api/campaigns/submissions":
                cfg = load_config(config_path)
                records = load_campaign_submissions(cfg.campaigns.submissions_file)
                self._send_json(
                    {
                        "submissions_file": str(cfg.campaigns.submissions_file),
                        "count": len(records),
                        "submissions": records,
                    }
                )
                return

            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/api/analytics/sync":
                qs = parse_qs(parsed.query)
                date_range = (qs.get("range") or ["28d"])[0]
                cfg = load_config(config_path)
                snapshot = collect_analytics_snapshot(cfg=cfg, date_range=date_range, dry_run=False)
                self._send_json(snapshot)
                return

            if parsed.path == "/api/campaigns/submissions/status":
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                    body_bytes = self.rfile.read(length) if length > 0 else b"{}"
                    body = json.loads(body_bytes.decode("utf-8"))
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
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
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
