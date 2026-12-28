"""Campaign linking helpers and temp/campaign_submissions.json tracker."""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence
from urllib.parse import urlparse

from clipforge.campaigns.models import (
    SUPPORTED_SUBMISSION_STATUSES,
    CampaignBrief,
    CampaignSubmissionRecord,
    CampaignsConfig,
)

logger = logging.getLogger(__name__)

DEFAULT_SUBMISSIONS_FILE = Path("temp/campaign_submissions.json")


def _normalize_url_key(url: str) -> str:
    raw = (url or "").strip().lower()
    if not raw:
        return ""
    parsed = urlparse(raw)
    host = parsed.netloc.lower().removeprefix("www.")
    path = parsed.path.rstrip("/")
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{host}{path}{query}" if host else raw.rstrip("/")


def match_campaign_for_source(
    campaigns_cfg: CampaignsConfig | None,
    source_url: str = "",
    channel_id: str = "",
    video_id: str = "",
) -> CampaignBrief | None:
    """Find the first enabled active campaign whose source_urls match a source URL/channel/video."""
    if campaigns_cfg is None or not campaigns_cfg.enabled:
        return None

    url_key = _normalize_url_key(source_url)
    ch_needle = (channel_id or "").strip().lower()
    vid_needle = (video_id or "").strip().lower()

    for camp in campaigns_cfg.active_campaigns:
        if not camp.enabled:
            continue
        for src in camp.source_urls:
            src_key = _normalize_url_key(src)
            if url_key and src_key and (
                url_key == src_key or url_key.startswith(src_key) or src_key in url_key
            ):
                return camp
            src_lower = src.strip().lower()
            if ch_needle and ch_needle in src_lower:
                return camp
            if vid_needle and vid_needle in src_lower:
                return camp
    return None


def resolve_campaign_for_clip(
    campaigns_cfg: CampaignsConfig | None,
    sidecar: dict[str, Any] | None = None,
    explicit_campaign: str | None = None,
) -> CampaignBrief | None:
    """Resolve an active campaign from an explicit ID/name or clip metadata sidecar."""
    if campaigns_cfg is None:
        return None

    if explicit_campaign:
        needle = explicit_campaign.strip().lower()
        for camp in campaigns_cfg.active_campaigns:
            if camp.id.lower() == needle or camp.name.strip().lower() == needle:
                return camp
        return None

    if not campaigns_cfg.enabled:
        return None

    meta = sidecar or {}
    camp_id = str(meta.get("campaign_id") or "").strip().lower()
    camp_name = str(meta.get("campaign_name") or "").strip().lower()
    if camp_id or camp_name:
        for camp in campaigns_cfg.active_campaigns:
            if not camp.enabled:
                continue
            if (camp_id and camp.id.lower() == camp_id) or (
                camp_name and camp.name.strip().lower() == camp_name
            ):
                return camp

    return match_campaign_for_source(
        campaigns_cfg=campaigns_cfg,
        source_url=str(meta.get("source_url") or ""),
        channel_id=str(meta.get("channel_id") or ""),
        video_id=str(meta.get("video_id") or ""),
    )


def load_campaign_submissions(submissions_file: Path | str = DEFAULT_SUBMISSIONS_FILE) -> list[dict[str, Any]]:
    """Load submission tracker entries from temp/campaign_submissions.json."""
    path = Path(submissions_file)
    if not path.is_file():
        return []
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed loading campaign submissions file %s: %s", path, exc)
        return []

    if isinstance(loaded, list):
        raw_items = loaded
    elif isinstance(loaded, dict) and isinstance(loaded.get("submissions"), list):
        raw_items = loaded["submissions"]
    else:
        return []

    return [CampaignSubmissionRecord.from_dict(item).to_dict() for item in raw_items if isinstance(item, dict)]


_SUBMISSIONS_LOCK_GUARD = threading.Lock()
_SUBMISSIONS_LOCKS: dict[Path, threading.RLock] = {}


def _get_submissions_lock(path: Path) -> threading.RLock:
    resolved = path.resolve()
    with _SUBMISSIONS_LOCK_GUARD:
        lock = _SUBMISSIONS_LOCKS.get(resolved)
        if lock is None:
            lock = threading.RLock()
            _SUBMISSIONS_LOCKS[resolved] = lock
        return lock


def save_campaign_submissions(
    submissions_file: Path | str,
    records: Sequence[dict[str, Any] | CampaignSubmissionRecord],
) -> Path:
    """Persist campaign submission records atomically to submissions_file."""
    path = Path(submissions_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = [
        r.to_dict() if isinstance(r, CampaignSubmissionRecord) else CampaignSubmissionRecord.from_dict(r).to_dict()
        for r in records
    ]
    payload_text = json.dumps(normalized, indent=2, ensure_ascii=False)
    with _get_submissions_lock(path):
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{path.stem}_",
            suffix=".tmp",
            dir=str(path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload_text)
            os.replace(tmp_name, path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
    return path


def append_campaign_submission(
    submissions_file: Path | str,
    clip_id: str,
    campaign: CampaignBrief,
    platform: str,
    published_url: str,
    remote_id: str | None = None,
    compliance_score: int | None = None,
    status: str = "ready_to_submit",
) -> dict[str, Any]:
    """Append (or update) a published campaign clip URL in temp/campaign_submissions.json."""
    clean_status = status if status in SUPPORTED_SUBMISSION_STATUSES else "ready_to_submit"
    now_iso = datetime.now(timezone.utc).isoformat()
    sub_id = f"{campaign.id}_{clip_id}_{platform.strip().lower()}"

    record = CampaignSubmissionRecord(
        submission_id=sub_id,
        clip_id=clip_id,
        campaign_id=campaign.id,
        campaign_name=campaign.name,
        marketplace=campaign.marketplace,
        platform=platform.strip().lower(),
        published_url=published_url.strip(),
        remote_id=remote_id,
        submission_page_url=campaign.submission_page_url,
        status=clean_status,
        compliance_score=compliance_score,
        created_at=now_iso,
    ).to_dict()

    with _get_submissions_lock(Path(submissions_file)):
        existing = load_campaign_submissions(submissions_file)
        updated = False
        for idx, item in enumerate(existing):
            same_key = (
                item.get("clip_id") == record["clip_id"]
                and item.get("campaign_id") == record["campaign_id"]
                and item.get("platform") == record["platform"]
                and item.get("published_url") == record["published_url"]
            )
            if same_key:
                existing[idx] = {**item, **record}
                updated = True
                break
        if not updated:
            existing.append(record)

        save_campaign_submissions(submissions_file, existing)
    return record


def update_submission_status(
    submissions_file: Path | str,
    submission_id: str,
    status: str,
) -> dict[str, Any] | None:
    """Update a submission record's status ('ready_to_submit' or 'submitted')."""
    if status not in SUPPORTED_SUBMISSION_STATUSES:
        raise ValueError(f"Unsupported submission status '{status}'. Expected: {SUPPORTED_SUBMISSION_STATUSES}")
    with _get_submissions_lock(Path(submissions_file)):
        records = load_campaign_submissions(submissions_file)
        for item in records:
            if item.get("submission_id") == submission_id:
                item["status"] = status
                save_campaign_submissions(submissions_file, records)
                return item
    return None
