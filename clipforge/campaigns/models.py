"""Data models and normalization helpers for ClipForge Campaign Mode."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

SUPPORTED_MARKETPLACES = ("whop", "vyro", "other")
SUPPORTED_SUBMISSION_STATUSES = ("ready_to_submit", "submitted")

_ENV_VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_PLATFORM_ALIASES = {
    "yt": "youtube",
    "youtube": "youtube",
    "youtube_shorts": "youtube",
    "yt_shorts": "youtube",
    "shorts": "youtube",
    "ig": "instagram",
    "insta": "instagram",
    "instagram": "instagram",
    "instagram_reels": "instagram",
    "reels": "instagram",
    "fb": "facebook",
    "facebook": "facebook",
    "facebook_reels": "facebook",
    "tt": "tiktok",
    "tik_tok": "tiktok",
    "tiktok": "tiktok",
}


def is_clean_env_var_name(value: str) -> bool:
    """Return True if value looks like an environment variable name rather than a raw secret."""
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 64:
        return False
    if any(
        cleaned.startswith(prefix)
        for prefix in ("sk-", "ghp_", "gho_", "eyJ", "ya29.", "AIza", "apify_api_")
    ):
        return False
    return bool(_ENV_VAR_NAME_RE.match(cleaned))


def slugify_campaign_id(value: str, fallback: str = "campaign") -> str:
    """Normalize a string into a safe lowercase campaign slug identifier."""
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip().lower()).strip("_")
    return cleaned or fallback


def _host_matches_domain(hostname: str, domain: str) -> bool:
    host = hostname.lower().rstrip(".")
    return host == domain or host.endswith(f".{domain}")


def normalize_marketplace(raw: Any, campaign_url: str = "") -> str:
    """Normalize marketplace name into ('whop', 'vyro', 'other')."""
    text = str(raw or "").strip().lower()
    if text in SUPPORTED_MARKETPLACES:
        return text
    if re.search(r"\bwhop\b", text):
        return "whop"
    if re.search(r"\bvyro\b", text):
        return "vyro"

    url_clean = campaign_url.strip()
    if url_clean:
        try:
            host = (urlparse(url_clean).hostname or "").strip().lower().rstrip(".")
        except ValueError:
            host = ""
        if host:
            if _host_matches_domain(host, "whop.com"):
                return "whop"
            if any(_host_matches_domain(host, dom) for dom in ("vyro.ai", "vyro.com", "vyro.app")):
                return "vyro"
    return "other"


def normalize_platform_list(raw: Any, default: tuple[str, ...] = ()) -> tuple[str, ...]:
    """Normalize a list or comma-separated string of social platform names."""
    if raw is None:
        return default
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",") if part.strip()]
    elif isinstance(raw, (list, tuple, set)):
        items = [str(item).strip() for item in raw if str(item).strip()]
    else:
        return default

    out: list[str] = []
    for item in items:
        key = re.sub(r"[\s-]+", "_", item.lower()).strip("_")
        canonical = _PLATFORM_ALIASES.get(key, key)
        if canonical and canonical not in out:
            out.append(canonical)
    return tuple(out)


def normalize_hashtag(raw: str) -> str:
    """Normalize a hashtag string into '#tag' format."""
    cleaned = "".join(raw.strip().split())
    if not cleaned:
        return ""
    body = cleaned.lstrip("#")
    return f"#{body}" if body else ""


def normalize_hashtags(raw: Any) -> tuple[str, ...]:
    """Normalize a sequence or comma/space string of required hashtags."""
    if raw is None:
        return ()
    if isinstance(raw, str):
        items = [part for part in re.split(r"[\s,]+", raw.strip()) if part]
    elif isinstance(raw, (list, tuple, set)):
        items = [str(item) for item in raw if str(item).strip()]
    else:
        return ()

    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        tag = normalize_hashtag(item)
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            out.append(tag)
    return tuple(out)


def normalize_string_list(raw: Any) -> tuple[str, ...]:
    """Normalize a list or newline/comma-separated string into unique trimmed items."""
    if raw is None:
        return ()
    if isinstance(raw, str):
        items = [part.strip() for part in re.split(r"[\r\n,]+", raw) if part.strip()]
    elif isinstance(raw, (list, tuple, set)):
        items = [str(item).strip() for item in raw if str(item).strip()]
    else:
        return ()

    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        key = item.lower()
        if key not in seen:
            seen.add(key)
            out.append(item)
    return tuple(out)


@dataclass(frozen=True)
class CampaignDiscoveryFilters:
    """Filter rules applied when discovering and ranking live clipping campaigns."""

    min_cpm_usd: float = 1.0
    min_remaining_budget_usd: float = 500.0
    allowed_platforms: tuple[str, ...] = ("youtube", "instagram")
    open_only: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "min_cpm_usd": float(self.min_cpm_usd),
            "min_remaining_budget_usd": float(self.min_remaining_budget_usd),
            "allowed_platforms": list(self.allowed_platforms),
            "open_only": bool(self.open_only),
        }


@dataclass(frozen=True)
class CampaignBrief:
    """Saved active campaign brief & compliance rules (Whop Content Rewards / Vyro / other)."""

    id: str
    name: str
    marketplace: str = "whop"
    cpm_usd: float = 0.0
    budget_remaining_usd: float = 0.0
    source_urls: tuple[str, ...] = ()
    brief_text: str = ""
    required_hashtags: tuple[str, ...] = ()
    required_caption_prefix: str = ""
    min_seconds: float = 15.0
    max_seconds: float = 60.0
    banned_keywords: tuple[str, ...] = ()
    watermark_text: str = ""
    allowed_platforms: tuple[str, ...] = ("youtube", "instagram")
    submission_page_url: str = ""
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "marketplace": self.marketplace,
            "cpm_usd": float(self.cpm_usd),
            "budget_remaining_usd": float(self.budget_remaining_usd),
            "source_urls": list(self.source_urls),
            "brief_text": self.brief_text,
            "required_hashtags": list(self.required_hashtags),
            "required_caption_prefix": self.required_caption_prefix,
            "min_seconds": float(self.min_seconds),
            "max_seconds": float(self.max_seconds),
            "banned_keywords": list(self.banned_keywords),
            "watermark_text": self.watermark_text,
            "allowed_platforms": list(self.allowed_platforms),
            "submission_page_url": self.submission_page_url,
            "enabled": bool(self.enabled),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], index: int = 0) -> CampaignBrief:
        raw_name = str(data.get("name") or data.get("title") or f"Campaign {index + 1}").strip()
        raw_id = str(data.get("id") or "").strip()
        cid = slugify_campaign_id(raw_id or raw_name, fallback=f"campaign_{index + 1}")
        sub_url = str(data.get("submission_page_url") or data.get("campaign_url") or "").strip()
        marketplace = normalize_marketplace(data.get("marketplace"), campaign_url=sub_url)
        min_sec = max(1.0, float(data.get("min_seconds", 15.0) or 15.0))
        max_sec = max(min_sec, float(data.get("max_seconds", 60.0) or 60.0))

        return cls(
            id=cid,
            name=raw_name,
            marketplace=marketplace,
            cpm_usd=max(0.0, float(data.get("cpm_usd", 0.0) or 0.0)),
            budget_remaining_usd=max(0.0, float(data.get("budget_remaining_usd", 0.0) or 0.0)),
            source_urls=normalize_string_list(data.get("source_urls")),
            brief_text=str(data.get("brief_text") or "").strip(),
            required_hashtags=normalize_hashtags(data.get("required_hashtags")),
            required_caption_prefix=str(data.get("required_caption_prefix") or "").strip(),
            min_seconds=min_sec,
            max_seconds=max_sec,
            banned_keywords=normalize_string_list(data.get("banned_keywords")),
            watermark_text=str(data.get("watermark_text") or "").strip(),
            allowed_platforms=normalize_platform_list(
                data.get("allowed_platforms"),
                default=("youtube", "instagram"),
            ),
            submission_page_url=sub_url,
            enabled=bool(data.get("enabled", True)),
        )


@dataclass(frozen=True)
class CampaignsConfig:
    """Top-level optional Campaign Mode configuration."""

    enabled: bool = False
    discovery_feed_url: str = ""
    discovery_api_key_env_var: str = "CAMPAIGN_DISCOVERY_API_KEY"
    filters: CampaignDiscoveryFilters = field(default_factory=CampaignDiscoveryFilters)
    min_compliance_score: int = 70
    active_campaigns: list[CampaignBrief] = field(default_factory=list)
    submissions_file: Path = Path("temp/campaign_submissions.json")

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "discovery_feed_url": self.discovery_feed_url,
            "discovery_api_key_env_var": self.discovery_api_key_env_var,
            "filters": self.filters.to_dict(),
            "min_compliance_score": int(self.min_compliance_score),
            "active_campaigns": [c.to_dict() for c in self.active_campaigns],
        }


@dataclass(frozen=True)
class DiscoveredCampaign:
    """Normalized campaign opportunity discovered from a feed or local JSON file."""

    id: str
    title: str
    marketplace: str
    cpm_usd: float
    budget_remaining_usd: float
    platforms: tuple[str, ...]
    open_only: bool
    brief_text: str
    campaign_url: str
    opportunity_score: float
    source_urls: tuple[str, ...] = ()
    required_hashtags: tuple[str, ...] = ()
    required_caption_prefix: str = ""
    min_seconds: float = 15.0
    max_seconds: float = 60.0
    banned_keywords: tuple[str, ...] = ()
    watermark_text: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "marketplace": self.marketplace,
            "cpm_usd": float(self.cpm_usd),
            "budget_remaining_usd": float(self.budget_remaining_usd),
            "platforms": list(self.platforms),
            "open_only": bool(self.open_only),
            "brief_text": self.brief_text,
            "campaign_url": self.campaign_url,
            "opportunity_score": float(self.opportunity_score),
            "source_urls": list(self.source_urls),
            "required_hashtags": list(self.required_hashtags),
            "required_caption_prefix": self.required_caption_prefix,
            "min_seconds": float(self.min_seconds),
            "max_seconds": float(self.max_seconds),
            "banned_keywords": list(self.banned_keywords),
            "watermark_text": self.watermark_text,
        }

    def to_campaign_brief(self, enabled: bool = True) -> CampaignBrief:
        """Convert a discovered opportunity into an editable CampaignBrief."""
        return CampaignBrief(
            id=self.id,
            name=self.title,
            marketplace=self.marketplace,
            cpm_usd=self.cpm_usd,
            budget_remaining_usd=self.budget_remaining_usd,
            source_urls=self.source_urls,
            brief_text=self.brief_text,
            required_hashtags=self.required_hashtags,
            required_caption_prefix=self.required_caption_prefix,
            min_seconds=self.min_seconds,
            max_seconds=self.max_seconds,
            banned_keywords=self.banned_keywords,
            watermark_text=self.watermark_text,
            allowed_platforms=self.platforms or ("youtube", "instagram"),
            submission_page_url=self.campaign_url,
            enabled=enabled,
        )


@dataclass(frozen=True)
class ComplianceJudgment:
    """Result from the pre-upload Policy Judge."""

    score: int
    passed: bool
    violations: list[str]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CampaignSubmissionRecord:
    """Manual marketplace submission tracker record written after clip upload."""

    submission_id: str
    clip_id: str
    campaign_id: str
    campaign_name: str
    marketplace: str
    platform: str
    published_url: str
    remote_id: str | None = None
    submission_page_url: str = ""
    status: str = "ready_to_submit"
    compliance_score: int | None = None
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CampaignSubmissionRecord:
        status_raw = str(data.get("status") or "ready_to_submit").strip().lower()
        status = status_raw if status_raw in SUPPORTED_SUBMISSION_STATUSES else "ready_to_submit"
        raw_score = data.get("compliance_score")
        score = int(raw_score) if raw_score is not None and raw_score != "" else None
        return cls(
            submission_id=str(data.get("submission_id") or "").strip(),
            clip_id=str(data.get("clip_id") or "").strip(),
            campaign_id=str(data.get("campaign_id") or "").strip(),
            campaign_name=str(data.get("campaign_name") or "").strip(),
            marketplace=normalize_marketplace(data.get("marketplace")),
            platform=str(data.get("platform") or "").strip().lower(),
            published_url=str(data.get("published_url") or "").strip(),
            remote_id=str(data["remote_id"]) if data.get("remote_id") else None,
            submission_page_url=str(data.get("submission_page_url") or "").strip(),
            status=status,
            compliance_score=score,
            created_at=str(data.get("created_at") or "").strip(),
        )
