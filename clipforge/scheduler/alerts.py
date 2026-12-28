"""Phase 4: 7-day Pclips/ backlog aging detection and Gmail email alerts."""

from __future__ import annotations

import logging
import smtplib
import ssl
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Callable, Sequence

from clipforge.config import GmailAlertConfig
from clipforge.security import redact_secrets

logger = logging.getLogger(__name__)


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
class GmailAlertResult:
    """Result of checking backlog aging and sending a Gmail alert."""

    sent: bool
    dry_run: bool
    aged_count: int
    message: str
    status: str
    recipient: str | None = None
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
    """Format a concise Gmail alert listing clips stuck in Pclips/ >= max_age_days."""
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


def send_gmail_alert(
    gmail_cfg: GmailAlertConfig | None,
    message: str,
    aged_count: int = 0,
    brand_name: str = "ClipForge",
    smtp_factory: Callable[..., Any] | None = None,
    dry_run: bool = False,
    timeout_seconds: int = 20,
    subject: str | None = None,
) -> GmailAlertResult:
    """Send a Gmail SMTP email alert (or simulate in dry-run mode)."""
    recipient = gmail_cfg.recipient_email if gmail_cfg else None
    if dry_run:
        logger.info("[DRY-RUN] Gmail alert (%d aged items):\n%s", aged_count, message)
        return GmailAlertResult(
            sent=False,
            dry_run=True,
            aged_count=aged_count,
            message=message,
            status="dry_run",
            recipient=recipient,
        )

    if gmail_cfg is None or not gmail_cfg.is_configured:
        return GmailAlertResult(
            sent=False,
            dry_run=False,
            aged_count=aged_count,
            message=message,
            status="unconfigured",
            recipient=recipient,
            error="GMAIL_ALERT_EMAIL and GMAIL_APP_PASSWORD must be set in .env.",
        )

    assert gmail_cfg.email is not None
    assert gmail_cfg.app_password is not None
    to_addr = gmail_cfg.recipient_email or gmail_cfg.email

    email_msg = EmailMessage()
    email_msg["Subject"] = subject or f"[{brand_name}] Backlog Alert: {aged_count} aged clip(s) in Pclips/"
    email_msg["From"] = gmail_cfg.email
    email_msg["To"] = to_addr
    email_msg.set_content(message)

    connector = smtp_factory or smtplib.SMTP_SSL
    tls_context = ssl.create_default_context()
    try:
        with connector(
            gmail_cfg.smtp_host,
            gmail_cfg.smtp_port,
            timeout=timeout_seconds,
            context=tls_context,
        ) as server:
            server.login(gmail_cfg.email, gmail_cfg.app_password)
            server.send_message(email_msg)
        return GmailAlertResult(
            sent=True,
            dry_run=False,
            aged_count=aged_count,
            message=message,
            status="sent",
            recipient=to_addr,
        )
    except Exception as exc:
        safe_err = redact_secrets(str(exc), [gmail_cfg.app_password, gmail_cfg.email])
        logger.error("Failed to send Gmail alert: %s", safe_err)
        return GmailAlertResult(
            sent=False,
            dry_run=False,
            aged_count=aged_count,
            message=message,
            status="failed",
            recipient=to_addr,
            error=safe_err,
        )
