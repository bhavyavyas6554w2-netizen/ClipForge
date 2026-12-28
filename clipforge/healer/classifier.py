"""Failure classification for ClipForge Fix (strictly protects auth/cookies from code edits)."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from clipforge.ai.client import UniversalLLMClient
from clipforge.healer.log_parser import ParsedFailureLog
from clipforge.healer.seeded_playbooks import (
    match_non_ai_solvable_rule,
    match_seeded_ai_playbook,
)

HUMAN_ACTION_REQUIRED = "human_action_required"
AUTH_OR_CONFIG_ERROR = "auth_or_config_error"
DEPENDENCY_OR_YTDLP_ERROR = "dependency_or_ytdlp_error"
CODE_BUG = "code_bug"
TRANSIENT_INFRA = "transient_infra"

VALID_CATEGORIES = frozenset(
    {
        HUMAN_ACTION_REQUIRED,
        AUTH_OR_CONFIG_ERROR,
        DEPENDENCY_OR_YTDLP_ERROR,
        CODE_BUG,
        TRANSIENT_INFRA,
    }
)


@dataclass(frozen=True)
class FailureClassification:
    """Structured classification of a CI/pipeline failure."""

    category: str
    confidence: float
    reason: str
    remediation_steps: list[str] = field(default_factory=list)
    should_patch: bool = False
    should_rerun: bool = False
    should_alert: bool = False
    matched_rule: str = ""
    auto_fixable: bool = True
    seeded_playbook_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_classification_corpus(parsed_log: ParsedFailureLog) -> str:
    """Build normalized searchable log corpus from ParsedFailureLog."""
    return "\n".join(
        part
        for part in (
            parsed_log.workflow_name,
            parsed_log.exception_type,
            parsed_log.exception_message,
            "\n".join(parsed_log.failed_steps),
            parsed_log.error_tail,
        )
        if part
    )


# Priority 1: Auth, OAuth, missing secrets, cookies, CAPTCHA / bot checks -> NEVER edit code.
_AUTH_RULES: tuple[tuple[str, re.Pattern[str], str, list[str]], ...] = (
    (
        "google_oauth_expired",
        re.compile(
            r"(?i)(?:invalid_grant|token has been expired or revoked|"
            r"no valid google drive token|interactive oauth is disabled|"
            r"google\.auth\.exceptions\.RefreshError|"
            r"google drive credentials file not found)"
        ),
        "Google Drive or YouTube OAuth token/credentials are missing, expired, or revoked.",
        [
            "Re-authenticate locally to regenerate token.json / youtube_token.json.",
            "Update GitHub Actions secrets GOOGLE_DRIVE_CREDENTIALS, GOOGLE_TOKEN_JSON, or YOUTUBE_TOKEN_JSON.",
            "Never attempt automated browser login; use official OAuth client flow locally.",
        ],
    ),
    (
        "youtube_bot_or_cookies",
        re.compile(
            r"(?i)(?:sign in to confirm you['’]?re not a bot|"
            r"cookies are no longer valid|cookies have expired|"
            r"confirm your age|verify it['’]?s you|captcha|account has been terminated)"
        ),
        "YouTube triggered a bot-check, CAPTCHA, or cookie expiration requiring manual cookie/account action.",
        [
            "Open a fresh Incognito window, sign in to YouTube, navigate to https://www.youtube.com/robots.txt, and export cookies.txt.",
            "Update the YT_COOKIES_TXT GitHub Secret and close the Incognito window immediately so cookies do not rotate.",
            "Verify PO-token settings (YT_USE_PO_TOKEN=true) are active; do not automate login or CAPTCHA solving.",
        ],
    ),
    (
        "meta_oauth_error",
        re.compile(
            r"(?i)(?:OAuthException|error validating access token|"
            r"session has expired|missing instagram_access_token|missing facebook_access_token|"
            r"INSTAGRAM_ACCESS_TOKEN|FACEBOOK_ACCESS_TOKEN)"
        ),
        "Instagram or Facebook Graph API access token is missing or expired.",
        [
            "Generate a new long-lived Meta Graph API token for Instagram/Facebook.",
            "Update INSTAGRAM_ACCESS_TOKEN / FACEBOOK_ACCESS_TOKEN in GitHub Repository Secrets.",
        ],
    ),
    (
        "missing_secret_or_config",
        re.compile(
            r"(?i)(?:missing vps_host, vps_user, or vps_ssh_key|"
            r"GMAIL_ALERT_EMAIL and GMAIL_APP_PASSWORD must be set|"
            r"incorrect api key provided|invalid x-api-key|api key not valid|"
            r"insufficient authentication scopes|authentication failed|"
            r"(?:401\s+Unauthorized|403\s+Forbidden).*(?:googleapis|youtube|graph\.facebook|instagram|oauth|credentials|auth))"
        ),
        "Required API credentials, GitHub Secrets, or OAuth permissions (401/403) are missing or invalid.",
        [
            "Check GitHub Repository Settings -> Secrets and variables -> Actions for missing or expired keys.",
            "Confirm API scopes and secret names match README.md without extra whitespace.",
        ],
    ),
)

# Priority 2: yt-dlp extractor breaks or missing apt/pip dependencies -> targeted fix allowed.
_DEPENDENCY_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "ytdlp_extractor_break",
        re.compile(
            r"(?i)(?:yt_dlp\.utils\.ExtractorError|unable to extract|unsupported url|"
            r"signature extraction failed|nsig extraction failed|unable to download api page)"
        ),
        "yt-dlp extractor failed on upstream video page changes; may require yt-dlp upgrade or extractor fallback update.",
    ),
    (
        "missing_python_or_system_dep",
        re.compile(
            r"(?i)(?:ModuleNotFoundError|ImportError|No module named |"
            r"Could not find a version that satisfies|"
            r"(?:ffmpeg|ffprobe|deno): command not found|E: Unable to locate package)"
        ),
        "Missing or broken Python/system dependency in runner environment.",
    ),
)

# Priority 3: Transient GitHub runner or upstream network errors -> safe single re-run without code edits.
_TRANSIENT_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "network_or_runner_glitch",
        re.compile(
            r"(?i)(?:ConnectionResetError|ReadTimeout|ConnectTimeout|RemoteDisconnected|"
            r"502 Bad Gateway|503 Service Unavailable|504 Gateway Timeout|"
            r"Temporary failure in name resolution|Could not resolve host|"
            r"The runner has received a shutdown signal|lost communication with the server|"
            r"\bECONNRESET\b|\bETIMEDOUT\b)"
        ),
        "Transient network timeout or GitHub Actions runner infrastructure glitch.",
    ),
)

# Priority 4: Code bugs, Python exceptions, FFmpeg filter bugs, test failures.
_CODE_BUG_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "http_transport_protocol_bug",
        re.compile(
            r"(?i)(?:RedirectMissingLocation|"
            r"httplib2\.error\.[A-Za-z0-9_]+|"
            r"googleapiclient\.errors\.ResumableUploadError|"
            r"Redirected but the response is missing a Location|"
            r"308\s+Resume\s+Incomplete)"
        ),
        "Deterministic HTTP/Drive client transport bug (e.g. httplib2 308 redirect handling).",
    ),
    (
        "python_exception",
        re.compile(
            r"\b(?:AttributeError|KeyError|TypeError|ValueError|IndexError|NameError|"
            r"ZeroDivisionError|AssertionError|UnboundLocalError|SyntaxError|"
            r"IndentationError|json\.JSONDecodeError|FileNotFoundError)\b"
        ),
        "Python runtime exception or test assertion failure.",
    ),
    (
        "ffmpeg_or_api_drift",
        re.compile(
            r"(?i)(?:No such filter|Error initializing filter|FFmpeg .* failed|"
            r"pytest.*failed|FAILED tests/|404 Client Error: Not Found)"
        ),
        "FFmpeg filter error, test failure, or upstream API schema/endpoint mismatch.",
    ),
)


def classify_failure(
    parsed_log: ParsedFailureLog,
    *,
    llm_client: UniversalLLMClient | None = None,
) -> FailureClassification:
    """Classify a sanitized workflow failure into human_action_required, dependency, code_bug, or transient."""
    corpus = build_classification_corpus(parsed_log)

    # Priority 1: Non-AI-solvable boundary (cookies, OAuth expiry, quota/billing, missing secrets, policy blocks)
    non_ai_rule = match_non_ai_solvable_rule(corpus)
    if non_ai_rule is not None:
        return FailureClassification(
            category=HUMAN_ACTION_REQUIRED,
            confidence=0.99,
            reason=non_ai_rule.reason,
            remediation_steps=list(non_ai_rule.remediation_steps),
            should_patch=False,
            should_rerun=False,
            should_alert=True,
            matched_rule=non_ai_rule.rule_id,
            auto_fixable=False,
        )

    for rule_name, pattern, reason, steps in _AUTH_RULES:
        if pattern.search(corpus):
            return FailureClassification(
                category=HUMAN_ACTION_REQUIRED,
                confidence=0.98,
                reason=reason,
                remediation_steps=list(steps),
                should_patch=False,
                should_rerun=False,
                should_alert=True,
                matched_rule=rule_name,
                auto_fixable=False,
            )

    seeded_pb = match_seeded_ai_playbook(corpus)
    seeded_id = seeded_pb.playbook_id if seeded_pb is not None else ""

    for rule_name, pattern, reason in _DEPENDENCY_RULES:
        if pattern.search(corpus):
            return FailureClassification(
                category=DEPENDENCY_OR_YTDLP_ERROR,
                confidence=0.9,
                reason=reason,
                should_patch=True,
                should_rerun=False,
                should_alert=False,
                matched_rule=rule_name,
                auto_fixable=True,
                seeded_playbook_id=seeded_id,
            )

    has_code_bug = any(pattern.search(corpus) for _, pattern, _ in _CODE_BUG_RULES) or (
        seeded_pb is not None and seeded_pb.category in {CODE_BUG, DEPENDENCY_OR_YTDLP_ERROR}
    )
    if not has_code_bug:
        for rule_name, pattern, reason in _TRANSIENT_RULES:
            if pattern.search(corpus):
                return FailureClassification(
                    category=TRANSIENT_INFRA,
                    confidence=0.88,
                    reason=reason,
                    should_patch=False,
                    should_rerun=True,
                    should_alert=False,
                    matched_rule=rule_name,
                    auto_fixable=False,
                )

    for rule_name, pattern, reason in _CODE_BUG_RULES:
        if pattern.search(corpus):
            return FailureClassification(
                category=CODE_BUG,
                confidence=0.9,
                reason=reason,
                should_patch=True,
                should_rerun=False,
                should_alert=False,
                matched_rule=seeded_id or rule_name,
                auto_fixable=True,
                seeded_playbook_id=seeded_id,
            )

    if seeded_pb is not None:
        return FailureClassification(
            category=seeded_pb.category,
            confidence=0.92,
            reason=seeded_pb.root_cause,
            should_patch=True,
            should_rerun=False,
            should_alert=False,
            matched_rule=seeded_pb.playbook_id,
            auto_fixable=True,
            seeded_playbook_id=seeded_pb.playbook_id,
        )

    # Optional LLM tie-breaker for ambiguous logs (human_action_required above already won if matched)
    if llm_client is not None and llm_client.is_configured:
        try:
            raw_timeout = int(getattr(llm_client.config, "timeout_seconds", 45) or 45)
            eff_timeout = min(45, max(10, raw_timeout))
            resp = llm_client.chat_json(
                system_prompt=(
                    "Classify this sanitized CI failure log into exactly one category: "
                    "'human_action_required', 'dependency_or_ytdlp_error', 'code_bug', or 'transient_infra'. "
                    "Return JSON: {\"category\": \"...\", \"reason\": \"...\", \"remediation_steps\": [\"...\"]}."
                ),
                user_prompt=(
                    f"Workflow: {parsed_log.workflow_name}\n"
                    f"Failed steps: {', '.join(parsed_log.failed_steps)}\n"
                    f"Log excerpt:\n{parsed_log.error_tail[:6000]}"
                ),
                timeout_seconds=eff_timeout,
                required_keys=("category", "reason"),
            )
            data = resp.parsed_json or {}
            cat = str(data.get("category") or "").strip()
            if cat in VALID_CATEGORIES:
                steps = [str(s) for s in (data.get("remediation_steps") or []) if str(s).strip()]
                is_human = cat in {HUMAN_ACTION_REQUIRED, AUTH_OR_CONFIG_ERROR}
                return FailureClassification(
                    category=HUMAN_ACTION_REQUIRED if is_human else cat,
                    confidence=0.75,
                    reason=str(data.get("reason") or "LLM classification"),
                    remediation_steps=steps,
                    should_patch=cat in {CODE_BUG, DEPENDENCY_OR_YTDLP_ERROR},
                    should_rerun=cat == TRANSIENT_INFRA,
                    should_alert=is_human,
                    matched_rule="llm_classifier",
                    auto_fixable=cat in {CODE_BUG, DEPENDENCY_OR_YTDLP_ERROR},
                )
        except Exception:
            pass

    if parsed_log.referenced_files or parsed_log.tracebacks:
        return FailureClassification(
            category=CODE_BUG,
            confidence=0.65,
            reason="Unmatched failure referencing repository source files or tracebacks.",
            should_patch=True,
            should_rerun=False,
            should_alert=False,
            matched_rule="fallback_code_bug",
            auto_fixable=True,
        )

    return FailureClassification(
        category=TRANSIENT_INFRA,
        confidence=0.5,
        reason="No repository traceback or auth error detected; treating as transient runner failure.",
        should_patch=False,
        should_rerun=True,
        should_alert=False,
        matched_rule="fallback_transient",
        auto_fixable=False,
    )
