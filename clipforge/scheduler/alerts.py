"""Phase 4: 7-day Pclips/ backlog aging detection and Telegram Bot API alerts."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import requests

from clipforge.config import TelegramConfig

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"


@dataclass(frozen=True)
class AgedBacklogItem:
    """A clip that has remained in Pclips/ at or beyond the aging threshold."""

    clip_id: str
    filename: str
    queued_at: str
    age_days: float
    channel_name: str = ""
    hook_title: str = ""
    drive_file_id: str | None = None
    local_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TelegramAlertResult:
    """Result of checking backlog aging and sending a Telegram alert."""

    sent: bool
    dry_run: bool
    aged_count: int
    message: str
    status: str
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_iso_datetime(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp string into a UTC-aware datetime."""
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def find_aged_backlog_items(
    pclips_items: Sequence[Any],
    max_age_days: int = 7,
    now: datetime | None = None,
) -> list[AgedBacklogItem]:
    """Return Pclips items whose age in backlog is >= max_age_days."""
    ref_now = now.astimezone(timezone.utc) if now else datetime.now(timezone.utc)
    aged: list[AgedBacklogItem] = []

    for item in pclips_items:
        queued_dt: datetime | None = getattr(item, "queued_at", None) or getattr(item, "created_at", None)
        if queued_dt is None:
            continue
        if queued_dt.tzinfo is None:
            queued_dt = queued_dt.replace(tzinfo=timezone.utc)
        age_days = (ref_now - queued_dt.astimezone(timezone.utc)).total_seconds() / 86400.0
        if age_days >= float(max_age_days):
            sidecar = getattr(item, "sidecar", {}) or {}
            local_p: Path | None = getattr(item, "local_video_path", None)
            aged.append(
                AgedBacklogItem(
                    clip_id=str(getattr(item, "clip_id", "")),
                    filename=str(getattr(item, "filename", "")),
                    queued_at=queued_dt.astimezone(timezone.utc).isoformat(),
                    age_days=round(age_days, 2),
                    channel_name=str(sidecar.get("channel_name") or ""),
                    hook_title=str(sidecar.get("hook_title") or ""),
                    drive_file_id=getattr(item, "drive_video_file_id", None),
                    local_path=str(local_p) if local_p else None,
                )
            )

    aged.sort(key=lambda x: (-x.age_days, x.filename))
    return aged


def format_backlog_alert_message(
    aged_items: Sequence[AgedBacklogItem],
    max_age_days: int = 7,
    brand_name: str = "ClipForge",
) -> str:
    """Format a concise Telegram alert listing clips stuck in Pclips/ >= max_age_days."""
    lines = [
        f"⚠️ {brand_name} Backlog Alert: {len(aged_items)} clip(s) in Pclips/ for >= {max_age_days} days"
    ]
    for idx, item in enumerate(aged_items[:15], start=1):
        label = item.hook_title or item.filename
        channel_tag = f" [{item.channel_name}]" if item.channel_name else ""
        lines.append(f"{idx}. {item.clip_id}{channel_tag} — {item.age_days:.1f}d old ({label})")
    if len(aged_items) > 15:
        lines.append(f"...and {len(aged_items) - 15} more.")
    lines.append("Action: review Pclips/ or adjust daily_upload_cap / 50-50 backlog split.")
    return "\n".join(lines)


def send_telegram_alert(
    telegram_cfg: TelegramConfig | None,
    message: str,
    aged_count: int = 0,
    session: Any | None = None,
    dry_run: bool = False,
    timeout_seconds: int = 20,
) -> TelegramAlertResult:
    """Send a Telegram Bot API message (or simulate in dry-run mode)."""
    if dry_run:
        logger.info("[DRY-RUN] Telegram alert (%d aged items):\n%s", aged_count, message)
        return TelegramAlertResult(
            sent=False,
            dry_run=True,
            aged_count=aged_count,
            message=message,
            status="dry_run",
        )

    if telegram_cfg is None or not telegram_cfg.is_configured:
        return TelegramAlertResult(
            sent=False,
            dry_run=False,
            aged_count=aged_count,
            message=message,
            status="unconfigured",
            error="TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set in .env.",
        )

    http = session or requests
    url = f"{TELEGRAM_API_BASE}/bot{telegram_cfg.bot_token}/sendMessage"
    try:
        resp = http.post(
            url,
            json={
                "chat_id": telegram_cfg.chat_id,
                "text": message,
                "disable_web_page_preview": True,
            },
            timeout=timeout_seconds,
        )
        resp.raise_for_status()
        data = resp.json() or {}
        ok = bool(data.get("ok", True))
        return TelegramAlertResult(
            sent=ok,
            dry_run=False,
            aged_count=aged_count,
            message=message,
            status="sent" if ok else "api_error",
            error=None if ok else f"Telegram API returned ok=false: {data}",
        )
    except Exception as exc:
        logger.error("Failed to send Telegram alert: %s", exc)
        return TelegramAlertResult(
            sent=False,
            dry_run=False,
            aged_count=aged_count,
            message=message,
            status="failed",
            error=str(exc),
        )
