"""ClipForge Campaign Mode package (discovery, compliance judging, submission tracking)."""

from clipforge.campaigns.discovery import (
    SAMPLE_CAMPAIGN_FIXTURES,
    compute_opportunity_score,
    discover_campaigns,
    discover_campaigns_report,
    filter_campaigns,
    load_raw_campaigns,
    normalize_campaign_record,
)
from clipforge.campaigns.models import (
    SUPPORTED_MARKETPLACES,
    SUPPORTED_SUBMISSION_STATUSES,
    CampaignBrief,
    CampaignDiscoveryFilters,
    CampaignsConfig,
    CampaignSubmissionRecord,
    ComplianceJudgment,
    DiscoveredCampaign,
)
from clipforge.campaigns.policy_judge import (
    check_deterministic_rules,
    evaluate_clip_compliance,
    extract_brief_keywords,
    find_banned_keyword_matches,
)
from clipforge.campaigns.submissions import (
    DEFAULT_SUBMISSIONS_FILE,
    append_campaign_submission,
    load_campaign_submissions,
    match_campaign_for_source,
    resolve_campaign_for_clip,
    save_campaign_submissions,
    update_submission_status,
)

__all__ = [
    "CampaignBrief",
    "CampaignDiscoveryFilters",
    "CampaignSubmissionRecord",
    "CampaignsConfig",
    "ComplianceJudgment",
    "DEFAULT_SUBMISSIONS_FILE",
    "DiscoveredCampaign",
    "SAMPLE_CAMPAIGN_FIXTURES",
    "SUPPORTED_MARKETPLACES",
    "SUPPORTED_SUBMISSION_STATUSES",
    "append_campaign_submission",
    "check_deterministic_rules",
    "compute_opportunity_score",
    "discover_campaigns",
    "discover_campaigns_report",
    "evaluate_clip_compliance",
    "extract_brief_keywords",
    "filter_campaigns",
    "find_banned_keyword_matches",
    "load_campaign_submissions",
    "load_raw_campaigns",
    "match_campaign_for_source",
    "normalize_campaign_record",
    "resolve_campaign_for_clip",
    "save_campaign_submissions",
    "update_submission_status",
]
