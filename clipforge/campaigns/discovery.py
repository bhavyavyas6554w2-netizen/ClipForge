"""Campaign discovery, normalization, filtering, and opportunity ranking."""

from __future__ import annotations

import json
import logging
import math
import os
import re
from pathlib import Path
from typing import Any, Sequence

import requests

from clipforge.campaigns.models import (
    CampaignDiscoveryFilters,
    CampaignsConfig,
    DiscoveredCampaign,
    is_clean_env_var_name,
    normalize_hashtags,
    normalize_marketplace,
    normalize_platform_list,
    normalize_string_list,
    slugify_campaign_id,
)
from clipforge.security import redact_secrets, validate_credentialed_url, validate_http_url

logger = logging.getLogger(__name__)

SAMPLE_CAMPAIGN_FIXTURES: list[dict[str, Any]] = [
    {
        "id": "whop_creator_clash_2026",
        "title": "Whop Content Rewards — Viral Gaming Clutches",
        "marketplace": "whop",
        "cpm_usd": 3.50,
        "budget_remaining_usd": 14500.0,
        "platforms": ["youtube", "instagram"],
        "open_only": True,
        "brief_text": (
            "Clip high-energy gaming clutches, insane reactions, and funny voice-chat moments. "
            "Must show clear subtitles and no sponsor reads or gambling promos."
        ),
        "campaign_url": "https://whop.com/content-rewards/viral-gaming-clutches/",
        "source_urls": ["https://www.youtube.com/@MrBeastGaming"],
        "required_hashtags": ["#gaming", "#shorts"],
        "required_caption_prefix": "[Gaming Clip]",
        "min_seconds": 15,
        "max_seconds": 58,
        "banned_keywords": ["sponsor", "promo code", "gambling"],
        "watermark_text": "ClipForge",
    },
    {
        "id": "vyro_podcast_insights_q4",
        "title": "Vyro Creator Insights & Founder Stories",
        "marketplace": "vyro",
        "cpm_usd": 4.25,
        "budget_remaining_usd": 8200.0,
        "platforms": ["youtube", "instagram", "tiktok"],
        "open_only": True,
        "brief_text": (
            "Extract sharp 20-50s storytelling hooks, mindset breakthroughs, and founder lessons. "
            "No political drama, no profanity, and keep subtitles centered."
        ),
        "campaign_url": "https://app.vyro.io/campaigns/creator-insights-q4",
        "source_urls": [],
        "required_hashtags": ["#creator", "#podcast"],
        "min_seconds": 20,
        "max_seconds": 55,
        "banned_keywords": ["drama", "politics", "crypto scam"],
    },
    {
        "id": "whop_stream_highlights_open",
        "title": "Whop Streamer Reactions & Comedy Shorts",
        "marketplace": "whop",
        "cpm_usd": 1.85,
        "budget_remaining_usd": 4800.0,
        "platforms": ["youtube", "instagram", "facebook"],
        "open_only": True,
        "brief_text": (
            "Fast-paced streamer comedy reactions and unexpected plot twists with dynamic captions."
        ),
        "campaign_url": "https://whop.com/content-rewards/streamer-reactions/",
        "required_hashtags": ["#shorts"],
        "min_seconds": 15,
        "max_seconds": 60,
        "banned_keywords": ["sponsor", "ad read"],
    },
    {
        "id": "vyro_low_cpm_test",
        "title": "Vyro Budget Micro-Clip Test (Low CPM)",
        "marketplace": "vyro",
        "cpm_usd": 0.45,
        "budget_remaining_usd": 250.0,
        "platforms": ["youtube"],
        "open_only": True,
        "brief_text": "Low budget micro-clip campaign filtered out by default thresholds.",
        "campaign_url": "https://app.vyro.io/campaigns/micro-test",
    },
    {
        "id": "whop_closed_archive",
        "title": "Whop Archive Campaign (Closed)",
        "marketplace": "whop",
        "cpm_usd": 5.00,
        "budget_remaining_usd": 0.0,
        "platforms": ["youtube", "instagram"],
        "open_only": False,
        "brief_text": "Completed campaign that should be filtered when open_only=true.",
        "campaign_url": "https://whop.com/content-rewards/closed-archive/",
    },
]


def _parse_money(value: Any, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    if isinstance(value, (int, float)):
        return max(0.0, float(value))
    cleaned = re.sub(r"[^0-9.\-]+", "", str(value).replace(",", ""))
    if not cleaned:
        return default
    try:
        return max(0.0, float(cleaned))
    except ValueError:
        return default


def _parse_open_flag(raw: dict[str, Any], budget_remaining_usd: float) -> bool:
    for key in ("open_only", "is_open", "open", "accepting_submissions", "active"):
        if key in raw and raw[key] is not None:
            val = raw[key]
            if isinstance(val, bool):
                return val
            text = str(val).strip().lower()
            if text in {"true", "1", "yes", "open", "active"}:
                return True
            if text in {"false", "0", "no", "closed", "paused", "ended"}:
                return False

    status = str(raw.get("status") or "").strip().lower()
    if status in {"closed", "ended", "paused", "completed", "inactive", "full"}:
        return False
    if status in {"open", "active", "live", "running"}:
        return budget_remaining_usd > 0 or "budget_remaining_usd" not in raw
    return budget_remaining_usd > 0 or True


def compute_opportunity_score(cpm_usd: float, budget_remaining_usd: float) -> float:
    """Compute a 0..100 opportunity score combining CPM and remaining budget."""
    safe_cpm = max(0.0, float(cpm_usd))
    safe_budget = max(0.0, float(budget_remaining_usd))
    cpm_norm = safe_cpm / (safe_cpm + 3.0)
    budget_norm = safe_budget / (safe_budget + 3000.0)
    return round((0.55 * cpm_norm + 0.45 * budget_norm) * 100.0, 2)


def normalize_campaign_record(raw: dict[str, Any], index: int = 0) -> DiscoveredCampaign:
    """Normalize heterogeneous campaign feed records into a DiscoveredCampaign."""
    title = str(
        raw.get("title")
        or raw.get("name")
        or raw.get("campaign_name")
        or raw.get("campaignTitle")
        or f"Campaign {index + 1}"
    ).strip()

    campaign_url = str(
        raw.get("campaign_url")
        or raw.get("submission_page_url")
        or raw.get("url")
        or raw.get("link")
        or raw.get("apply_url")
        or ""
    ).strip()

    raw_id = str(raw.get("id") or raw.get("campaign_id") or raw.get("slug") or "").strip()
    cid = slugify_campaign_id(raw_id or title, fallback=f"campaign_{index + 1}")
    marketplace = normalize_marketplace(
        raw.get("marketplace") or raw.get("source") or raw.get("provider"),
        campaign_url=campaign_url,
    )

    cpm_usd = _parse_money(
        raw.get("cpm_usd")
        if raw.get("cpm_usd") is not None
        else raw.get("cpm")
        if raw.get("cpm") is not None
        else raw.get("rpm_usd")
        if raw.get("rpm_usd") is not None
        else raw.get("payout_per_1k_views")
        if raw.get("payout_per_1k_views") is not None
        else raw.get("rate_usd")
    )

    raw_budget = (
        raw.get("budget_remaining_usd")
        if raw.get("budget_remaining_usd") is not None
        else raw.get("remaining_budget_usd")
        if raw.get("remaining_budget_usd") is not None
        else raw.get("remaining_budget")
        if raw.get("remaining_budget") is not None
        else raw.get("budget_remaining")
        if raw.get("budget_remaining") is not None
        else raw.get("budget_usd")
    )
    if raw_budget is None and raw.get("total_budget_usd") is not None:
        total = _parse_money(raw.get("total_budget_usd"))
        spent = _parse_money(raw.get("spent_budget_usd"))
        budget_remaining_usd = max(0.0, total - spent)
    else:
        budget_remaining_usd = _parse_money(raw_budget)

    platforms = normalize_platform_list(
        raw.get("platforms")
        if raw.get("platforms") is not None
        else raw.get("allowed_platforms")
        if raw.get("allowed_platforms") is not None
        else raw.get("target_platforms"),
        default=("youtube", "instagram"),
    )
    open_only = _parse_open_flag(raw, budget_remaining_usd)
    brief_text = str(
        raw.get("brief_text")
        or raw.get("brief")
        or raw.get("description")
        or raw.get("instructions")
        or raw.get("rules")
        or ""
    ).strip()

    min_seconds = max(1.0, float(raw.get("min_seconds", 15.0) or 15.0))
    max_seconds = max(min_seconds, float(raw.get("max_seconds", 60.0) or 60.0))

    score = compute_opportunity_score(cpm_usd=cpm_usd, budget_remaining_usd=budget_remaining_usd)

    return DiscoveredCampaign(
        id=cid,
        title=title,
        marketplace=marketplace,
        cpm_usd=cpm_usd,
        budget_remaining_usd=budget_remaining_usd,
        platforms=platforms,
        open_only=open_only,
        brief_text=brief_text,
        campaign_url=campaign_url,
        opportunity_score=score,
        source_urls=normalize_string_list(raw.get("source_urls") or raw.get("content_urls")),
        required_hashtags=normalize_hashtags(raw.get("required_hashtags")),
        required_caption_prefix=str(raw.get("required_caption_prefix") or "").strip(),
        min_seconds=min_seconds,
        max_seconds=max_seconds,
        banned_keywords=normalize_string_list(raw.get("banned_keywords")),
        watermark_text=str(raw.get("watermark_text") or "").strip(),
    )


def _extract_records_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("campaigns", "items", "data", "results"):
            nested = payload.get(key)
            if isinstance(nested, list):
                return [item for item in nested if isinstance(item, dict)]
    return []


def load_raw_campaigns(
    feed_url_or_path: str | Path = "",
    api_key_env_var: str = "CAMPAIGN_DISCOVERY_API_KEY",
    timeout_seconds: int = 20,
    dry_run: bool = False,
    session: Any | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Load raw campaign entries from HTTP JSON/Apify feed, local JSON file, or dry-run fixtures."""
    target = str(feed_url_or_path or "").strip()
    if not target:
        if dry_run:
            return list(SAMPLE_CAMPAIGN_FIXTURES), "sample_fixtures"
        logger.info("No campaign discovery_feed_url configured; returning 0 campaigns.")
        return [], "none"

    if target.lower().startswith(("http://", "https://")):
        headers = {"Accept": "application/json"}
        env_name = str(api_key_env_var or "").strip()
        token = ""
        if env_name:
            if not is_clean_env_var_name(env_name):
                raise ValueError(
                    "discovery_api_key_env_var must be an environment variable NAME, not a raw secret."
                )
            token = os.getenv(env_name, "").strip()
            if token:
                headers["Authorization"] = f"Bearer {token}"
        target = validate_credentialed_url(
            target,
            has_credentials=bool(token),
            allow_loopback_http=False,
        )

        http = session or requests
        try:
            resp = http.get(target, headers=headers, timeout=timeout_seconds, allow_redirects=False)
        except TypeError:
            resp = http.get(target, headers=headers, timeout=timeout_seconds)
        status_code = getattr(resp, "status_code", 200)
        if isinstance(status_code, int) and 300 <= status_code < 400:
            raise ValueError("Campaign discovery feed returned an unexpected redirect.")
        resp.raise_for_status()
        return _extract_records_from_payload(resp.json()), target

    local_str = target[7:] if target.lower().startswith("file://") else target
    local_path = Path(local_str)
    if not local_path.is_file():
        raise FileNotFoundError(f"Campaign discovery JSON file not found: {local_path}")
    loaded = json.loads(local_path.read_text(encoding="utf-8"))
    return _extract_records_from_payload(loaded), str(local_path)


def filter_campaigns(
    campaigns: Sequence[DiscoveredCampaign],
    filters: CampaignDiscoveryFilters,
) -> list[DiscoveredCampaign]:
    """Apply CPM, remaining budget, open-only, and platform eligibility filters."""
    allowed_set = {p.strip().lower() for p in filters.allowed_platforms if p.strip()}
    kept: list[DiscoveredCampaign] = []
    for camp in campaigns:
        if camp.cpm_usd < float(filters.min_cpm_usd):
            continue
        if camp.budget_remaining_usd < float(filters.min_remaining_budget_usd):
            continue
        if filters.open_only and not camp.open_only:
            continue
        if allowed_set:
            camp_plats = {p.strip().lower() for p in camp.platforms if p.strip()}
            if not (camp_plats & allowed_set):
                continue
        kept.append(camp)

    kept.sort(
        key=lambda c: (-c.opportunity_score, -c.cpm_usd, -c.budget_remaining_usd, c.title.lower())
    )
    return kept


def _normalize_campaign_records(raw_items: Sequence[dict[str, Any]]) -> list[DiscoveredCampaign]:
    normalized: list[DiscoveredCampaign] = []
    for idx, item in enumerate(raw_items):
        try:
            normalized.append(normalize_campaign_record(item, index=idx))
        except Exception as exc:
            logger.warning(
                "Skipping malformed campaign record at index %d: %s",
                idx,
                redact_secrets(str(exc)),
            )
    return normalized


def discover_campaigns(
    campaigns_cfg: CampaignsConfig,
    feed_override: str | Path | None = None,
    filters_override: CampaignDiscoveryFilters | None = None,
    dry_run: bool = False,
    timeout_seconds: int = 20,
    session: Any | None = None,
) -> list[DiscoveredCampaign]:
    """Fetch, normalize, filter, and rank clipping campaign opportunities."""
    feed_target = feed_override if feed_override is not None else campaigns_cfg.discovery_feed_url
    active_filters = filters_override or campaigns_cfg.filters
    raw_items, _ = load_raw_campaigns(
        feed_url_or_path=feed_target,
        api_key_env_var=campaigns_cfg.discovery_api_key_env_var,
        timeout_seconds=timeout_seconds,
        dry_run=dry_run,
        session=session,
    )
    normalized = _normalize_campaign_records(raw_items)
    return filter_campaigns(normalized, active_filters)


def discover_campaigns_report(
    campaigns_cfg: CampaignsConfig,
    feed_override: str | Path | None = None,
    filters_override: CampaignDiscoveryFilters | None = None,
    dry_run: bool = False,
    timeout_seconds: int = 20,
    session: Any | None = None,
) -> dict[str, Any]:
    """Return a JSON-serializable discovery report for CLI and web API consumers."""
    feed_target = feed_override if feed_override is not None else campaigns_cfg.discovery_feed_url
    active_filters = filters_override or campaigns_cfg.filters
    raw_items, feed_source = load_raw_campaigns(
        feed_url_or_path=feed_target,
        api_key_env_var=campaigns_cfg.discovery_api_key_env_var,
        timeout_seconds=timeout_seconds,
        dry_run=dry_run,
        session=session,
    )
    normalized = _normalize_campaign_records(raw_items)
    ranked = filter_campaigns(normalized, active_filters)
    return {
        "dry_run": bool(dry_run),
        "feed_source": feed_source,
        "filters": active_filters.to_dict(),
        "total_fetched": len(normalized),
        "count": len(ranked),
        "campaigns": [c.to_dict() for c in ranked],
    }
