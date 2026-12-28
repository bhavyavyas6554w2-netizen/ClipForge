"""Pre-seeded AI-solvable playbooks and strict human-action-required boundaries.

Built from ClipForge's actual git fix history and full-codebase failure audit.
Contains zero personal URLs, repo slugs, channel IDs, or credentials.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class SeededPlaybook:
    """Known AI-solvable code, dependency, or CI config failure pattern."""

    playbook_id: str
    match_patterns: tuple[str, ...]
    category: str
    auto_fixable: bool
    title: str
    root_cause: str
    target_files: tuple[str, ...]
    fix_instructions: str
    verification_tests: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class NonAISolvableRule:
    """External auth, cookie, quota, billing, or platform policy boundary."""

    rule_id: str
    match_patterns: tuple[str, ...]
    category: str
    auto_fixable: bool
    title: str
    reason: str
    remediation_steps: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# =========================================================================
# Priority 1: Non-AI-Solvable Boundary (NEVER modify code or open PRs)
# =========================================================================
NON_AI_SOLVABLE_RULES: tuple[NonAISolvableRule, ...] = (
    NonAISolvableRule(
        rule_id="youtube_cookies_bot_check",
        match_patterns=(
            r"sign in to confirm you['’]?re not a bot",
            r"\buse --cookies\b",
            r"cookies are no longer valid",
            r"cookies have expired",
            r"(?:yt_cookies_txt|youtube_cookies_txt|cookies\.txt).*(?:invalid|expired|missing|empty)",
            r"confirm your age",
            r"verify it['’]?s you",
            r"\bcaptcha\b",
        ),
        category="human_action_required",
        auto_fixable=False,
        title="YouTube Bot Check or Expired cookies.txt",
        reason="YouTube rejected automated extraction with a bot-check/CAPTCHA or expired cookies.txt session.",
        remediation_steps=(
            "Open a fresh Incognito/Private browser window and sign in to your YouTube account.",
            "Navigate directly to https://www.youtube.com/robots.txt in that same Incognito window and export cookies.txt via your cookies extension.",
            "Update the YT_COOKIES_TXT (or YOUTUBE_COOKIES_TXT) GitHub Repository Secret cleanly and close the Incognito window immediately so cookies do not rotate.",
            "Confirm YT_USE_PO_TOKEN=true is active; ClipForge Fix never automates logins or CAPTCHA bypasses.",
        ),
    ),
    NonAISolvableRule(
        rule_id="google_oauth_expired_or_revoked",
        match_patterns=(
            r"\binvalid_grant\b",
            r"token has been expired or revoked",
            r"google\.auth\.exceptions\.RefreshError",
            r"no valid google drive token",
            r"no valid youtube oauth token",
            r"interactive oauth is disabled",
            r"google drive credentials file not found",
            r"youtube oauth client secrets file not found",
            r"youtube data api v3 uploads require oauth2 user credentials",
        ),
        category="human_action_required",
        auto_fixable=False,
        title="Google Drive or YouTube OAuth Token Expired/Revoked",
        reason="Google Drive or YouTube OAuth refresh token expired (e.g. 7-day Testing mode), was revoked, or client secrets are missing.",
        remediation_steps=(
            "In Google Cloud Console -> OAuth consent screen, publish the app status to 'In Production' so refresh tokens do not expire every 7 days.",
            "Re-run the local OAuth login flow to regenerate token.json and/or youtube_token.json.",
            "Update GitHub Actions Secrets GOOGLE_DRIVE_CREDENTIALS, GOOGLE_TOKEN_JSON, and/or YOUTUBE_TOKEN_JSON with the refreshed JSON payloads.",
        ),
    ),
    NonAISolvableRule(
        rule_id="meta_access_token_or_permissions",
        match_patterns=(
            r"\bOAuthException\b",
            r"error validating access token",
            r"session has expired",
            r"(?:\"code\"\s*:\s*190|\(\s*#?190\s*\)|\berror(?:\s+code)?\s*[:=]?\s*190\b)",
            r"permissions error",
            r"missing instagram_access_token",
            r"missing facebook_access_token",
            r"(?:missing|empty|invalid|expired|unset)[^.\n]*\b(?:INSTAGRAM|FACEBOOK)_ACCESS_TOKEN\b",
        ),
        category="human_action_required",
        auto_fixable=False,
        title="Meta (Instagram/Facebook) Access Token Expired or Missing Scopes",
        reason="Meta Graph API rejected the request due to an expired/invalid access token (code 190 / OAuthException) or missing publishing permissions.",
        remediation_steps=(
            "Generate a new long-lived Meta Graph API user/page access token in Meta Developer Portal / Graph API Explorer.",
            "Verify instagram_basic, instagram_content_publish, pages_show_list, pages_read_engagement, and pages_manage_posts permissions and confirm your Instagram account is a Business/Creator profile linked to the Facebook Page.",
            "Update INSTAGRAM_ACCESS_TOKEN and/or FACEBOOK_ACCESS_TOKEN in GitHub Repository Secrets.",
        ),
    ),
    NonAISolvableRule(
        rule_id="api_quota_billing_or_storage_full",
        match_patterns=(
            r"\bquotaExceeded\b",
            r"\buploadLimitExceeded\b",
            r"\bstorageQuotaExceeded\b",
            r"\b402 Payment Required\b",
            r"\bInsufficient Balance\b",
            r"the user has exceeded the number of videos they may upload",
            r"daily limit.*exceeded.*quota",
        ),
        category="human_action_required",
        auto_fixable=False,
        title="API Quota, Upload Limit, AI Billing, or Drive Storage Exhausted",
        reason="External API quota, YouTube daily upload limit, AI provider billing balance, or Google Drive storage quota is exhausted.",
        remediation_steps=(
            "For YouTube quotaExceeded/uploadLimitExceeded, wait until midnight Pacific Time for quota reset or lower schedule.uploads_per_day in Studio.",
            "For Google Drive storageQuotaExceeded, clear Space in Google Drive Trash/Uploaded folders or enable delete_after_upload.",
            "For 402 Payment Required / Insufficient Balance, top up provider credits or configure fallback AI keys in AI_PROVIDER_ORDER.",
        ),
    ),
    NonAISolvableRule(
        rule_id="missing_github_secrets_or_api_keys",
        match_patterns=(
            r"missing vps_host, vps_user, or vps_ssh_key",
            r"GMAIL_ALERT_EMAIL and GMAIL_APP_PASSWORD must be set",
            r"incorrect api key provided",
            r"invalid x-api-key",
            r"api key not valid",
            r"insufficient authentication scopes",
            r"authentication failed",
            r"PUBLIC_VIDEO_BASE_URL.*must be set",
            r"(?:NVIDIA_API_KEY|DEEPSEEK_API_KEY|OPENAI_API_KEY|GEMINI_API_KEY|ANTHROPIC_API_KEY|GROQ_API_KEY|OPENROUTER_API_KEY|MISTRAL_API_KEY|XAI_API_KEY|LLM_API_KEY).*(?:missing|not set|empty|invalid)",
            r"(?:401\s+Unauthorized|403\s+Forbidden).*(?:googleapis|youtube|graph\.facebook|instagram|oauth|credentials|auth)",
        ),
        category="human_action_required",
        auto_fixable=False,
        title="Missing or Invalid GitHub Secrets / API Keys",
        reason="Required repository secrets, API keys, or external service permissions are absent or unauthorized.",
        remediation_steps=(
            "Open GitHub Repository Settings -> Secrets and variables -> Actions and add or update the missing secret without leading/trailing whitespace.",
            "Verify secret names (e.g., GOOGLE_DRIVE_CREDENTIALS, GOOGLE_TOKEN_JSON, YOUTUBE_TOKEN_JSON, INSTAGRAM_ACCESS_TOKEN, provider API keys) match README.md.",
        ),
    ),
    NonAISolvableRule(
        rule_id="platform_content_or_account_policy_block",
        match_patterns=(
            r"account associated with this video has been terminated",
            r"this video is private",
            r"this video has been removed",
            r"video unavailable",
            r"this video contains content from .+, who has blocked it",
            r"copyright (?:strike|claim|block)",
            r"channel has been terminated|channel is suspended",
            r"age-restricted and only available on youtube",
        ),
        category="human_action_required",
        auto_fixable=False,
        title="Platform Content Availability or Account Policy Block",
        reason="Target source video or social account is blocked by YouTube/Meta policy (private, deleted, copyright, age restriction, or suspension).",
        remediation_steps=(
            "Confirm the target video URL is public and permitted for embedding/clipping, or remove/skip that URL.",
            "Check the target YouTube/Meta Creator Studio dashboard for account warnings or copyright restrictions.",
        ),
    ),
)


# =========================================================================
# Priority 3: Pre-Seeded AI-Solvable Playbooks (Git History + Audit Scan)
# =========================================================================
SEEDED_AI_SOLVABLE_PLAYBOOKS: tuple[SeededPlaybook, ...] = (
    # --- Real Past Fixed Bugs from Git History ---
    SeededPlaybook(
        playbook_id="gdrive_http_308_redirect_missing_location",
        match_patterns=(
            r"RedirectMissingLocation",
            r"Redirected but the response is missing a Location",
            r"308\s+Resume\s+Incomplete",
        ),
        category="code_bug",
        auto_fixable=True,
        title="Google Drive Resumable Upload HTTP 308 RedirectMissingLocation",
        root_cause="Raw httplib2.Http() leaves status 308 in redirect_codes; Google Drive resumable chunks return HTTP 308 Resume Incomplete without a Location header, crashing next_chunk().",
        target_files=("clipforge/storage/gdrive.py", "tests/test_storage_and_quota.py"),
        fix_instructions=(
            "Ensure every httplib2.Http transport created in build_drive_service() and _rebuild_service() strips 308 from redirect_codes "
            "(http_obj.redirect_codes = set(getattr(http_obj, 'redirect_codes', ())) - {308}), and ensure _is_transient_drive_error() returns False for httplib2.RedirectMissingLocation."
        ),
        verification_tests=("tests/test_storage_and_quota.py",),
    ),
    SeededPlaybook(
        playbook_id="gdrive_resumable_socket_reset",
        match_patterns=(
            r"clipforge[/\\]storage[/\\]gdrive\.py[\s\S]{0,400}(?:BrokenPipeError|ConnectionResetError|SSLEOFError|SSLError|IncompleteRead)",
            r"(?:BrokenPipeError|SSLEOFError|IncompleteRead)[\s\S]{0,200}next_chunk",
        ),
        category="code_bug",
        auto_fixable=True,
        title="Google Drive Resumable Chunk Socket Reset / SSLEOFError",
        root_cause="Stale keep-alive TLS sockets or mid-upload chunk interruptions on httplib2 transport need clean socket teardown, _rebuild_service(), and fresh MediaFileUpload retry.",
        target_files=("clipforge/storage/gdrive.py", "tests/test_storage_and_quota.py"),
        fix_instructions=(
            "Verify _close_service_transport(), _rebuild_service(), and _execute_with_retry() wrap failing Drive calls, refresh expired OAuth tokens cleanly, and recreate MediaFileUpload streams on retry."
        ),
        verification_tests=("tests/test_storage_and_quota.py",),
    ),
    SeededPlaybook(
        playbook_id="eager_cv2_mediapipe_cli_import",
        match_patterns=(
            r"(?:libGL\.so\.1|libgthread|mediapipe|cv2)[\s\S]{0,200}(?:ImportError|cannot open shared object)",
            r"(?:clipforge[/\\]cli\.py|clipforge[/\\]manual\.py)[\s\S]{0,400}(?:cv2|mediapipe)[\s\S]{0,200}ImportError",
        ),
        category="code_bug",
        auto_fixable=True,
        title="Eager OpenCV / MediaPipe Import Crash on CLI Startup",
        root_cause="Importing heavy CV dependencies (cv2, mediapipe) eagerly at module import time breaks headless/minimal runners during unrelated CLI commands.",
        target_files=("clipforge/cli.py", "clipforge/manual.py", "clipforge/editor/facecam.py"),
        fix_instructions=(
            "Defer heavy cv2/mediapipe imports lazily inside helper/pipeline functions or guard top-level imports cleanly so unrelated CLI commands start with zero CV dependencies."
        ),
        verification_tests=("tests/test_manual_mode.py", "tests/test_production_overhaul.py"),
    ),
    SeededPlaybook(
        playbook_id="llm_json_schema_or_markdown_fence",
        match_patterns=(
            r"LLM response did not contain a valid JSON object",
            r"LLM JSON response missing required key",
            r"LLM response was empty; expected a JSON object",
        ),
        category="code_bug",
        auto_fixable=True,
        title="LLM Malformed JSON / Markdown Fence / Schema Drift",
        root_cause="Upstream LLM providers occasionally wrap JSON in reasoning tags, markdown code fences, or omit expected keys across Gemini/OpenAI/Anthropic/DeepSeek endpoints.",
        target_files=("clipforge/ai/client.py", "clipforge/ai/providers.py", "tests/test_ai_client.py"),
        fix_instructions=(
            "Harden extract_json_payload() and response normalization in clipforge/ai/client.py (handle reasoning_content/fences/nested JSON extraction cleanly) without breaking provider failover."
        ),
        verification_tests=("tests/test_ai_client.py",),
    ),
    SeededPlaybook(
        playbook_id="config_backwards_compat_keyerror",
        match_patterns=(
            r"clipforge[/\\]config\.py[\s\S]{0,400}(?:KeyError|TypeError|ValueError)",
            r"load_config[\s\S]{0,200}(?:KeyError|missing \d+ required positional argument)",
        ),
        category="code_bug",
        auto_fixable=True,
        title="Config Schema Backwards-Compatibility KeyError / Missing Field",
        root_cause="Older config.json files or test overrides omit newly added nested fields and crash direct dictionary indexing.",
        target_files=("clipforge/config.py", "tests/test_storage_and_quota.py"),
        fix_instructions=(
            "Replace direct dictionary indexing in clipforge/config.py with safe .get(key, default) lookups and dataclass field defaults while preserving strict validation."
        ),
        verification_tests=("tests/test_storage_and_quota.py", "tests/test_healer.py"),
    ),
    SeededPlaybook(
        playbook_id="workflow_yaml_security_regression",
        match_patterns=(
            r"test_public_template_hygiene_and_workflow_isolation_guards.*AssertionError",
            r"yaml\.scanner\.ScannerError|\.github[/\\]workflows[/\\].*(?:SyntaxError|YAMLError|bracket|FREELLM_API_KEY)",
        ),
        category="code_bug",
        auto_fixable=True,
        title="Workflow YAML Syntax or Security Guardrail Regression",
        root_cause="Workflow edits introduced invalid YAML, `${{ }}` expression interpolation inside run: blocks, or missing least-privilege permissions.",
        target_files=("clipforge/scheduler/pipeline_stages.py", "tests/test_security.py"),
        fix_instructions=(
            "Keep workflow expressions inside env: blocks, keep outputs bracket-free (comma-delimited CSV + fromJson), preserve SHA-pinned actions and permissions, and pass tests/test_security.py."
        ),
        verification_tests=("tests/test_security.py",),
    ),
    # --- Probable Future Codebase Bugs (Discovered via Codebase Scan) ---
    SeededPlaybook(
        playbook_id="ytdlp_non_cookie_format_or_extractor",
        match_patterns=(
            r"yt_dlp\.utils\.ExtractorError",
            r"Requested format is not available",
            r"signature extraction failed|nsig extraction failed|unable to extract",
            r"unable to download api page",
        ),
        category="dependency_or_ytdlp_error",
        auto_fixable=True,
        title="yt-dlp Format Selector or Upstream Extractor Failure",
        root_cause="YouTube upstream player JS changes or strict format selectors caused non-cookie yt-dlp format/extractor failure.",
        target_files=("clipforge/scanner/downloader.py", "requirements.txt", "pyproject.toml"),
        fix_instructions=(
            "Update fallback format selectors or player client fallbacks in clipforge/scanner/downloader.py (without bypassing auth/cookies) and/or update the yt-dlp version constraint cleanly."
        ),
        verification_tests=("tests/test_stage1_upgrade.py",),
    ),
    SeededPlaybook(
        playbook_id="ffmpeg_odd_dimension_or_yuv420p",
        match_patterns=(
            r"(?:width|height) not divisible by 2",
            r"Error initializing output stream.*libx264",
            r"Generic error in an external library",
        ),
        category="code_bug",
        auto_fixable=True,
        title="FFmpeg Odd Video Dimension / Pixel Format Failure",
        root_cause="Crop/scale/pad dimensions in vertical 9:16 filtergraph evaluated to an odd width or height rejected by libx264 yuv420p.",
        target_files=("clipforge/editor/facecam.py", "clipforge/editor/pipeline.py"),
        fix_instructions=(
            "Ensure crop/scale dimensions in clipforge/editor/facecam.py and clipforge/editor/pipeline.py force even integers (// 2 * 2 or trunc(iw/2)*2) and explicit format=yuv420p."
        ),
        verification_tests=("tests/test_production_overhaul.py", "tests/test_stage2_stage3_pipeline.py"),
    ),
    SeededPlaybook(
        playbook_id="ffmpeg_missing_audio_stream",
        match_patterns=(
            r"Stream specifier ':a' matches no streams",
            r"Filtergraph .* matches no streams",
            r"Output file #0 does not contain any stream",
        ),
        category="code_bug",
        auto_fixable=True,
        title="FFmpeg Filtergraph Missing Audio Stream Mapping",
        root_cause="Clip has no audio track (has_audio=False) yet FFmpeg filter_complex referenced [0:a] without checking source audio availability or generating silent anullsrc.",
        target_files=("clipforge/editor/pipeline.py", "clipforge/editor/music.py"),
        fix_instructions=(
            "Verify probe_video_info() sets has_audio accurately and build_music_audio_filter() / edit_clip() cleanly skips [0:a] or synthesizes silent fallback audio when has_source_audio is False."
        ),
        verification_tests=("tests/test_stage2_stage3_pipeline.py",),
    ),
    SeededPlaybook(
        playbook_id="ffmpeg_ass_subtitle_path_escaping",
        match_patterns=(
            r"(?:No such filter|Error initializing filter: 'ass'|Unable to parse option value).*(?:ass|fontsdir|subtitles)",
            r"ass=filename=.*(?:Invalid argument|No such file or directory)",
        ),
        category="code_bug",
        auto_fixable=True,
        title="FFmpeg libass Subtitle / Fontsdir Path Escaping Failure",
        root_cause="Unescaped colons, backslashes, or quotes in .ass or fonts_dir path broke FFmpeg libass filter option parsing.",
        target_files=("clipforge/editor/subtitles.py", "clipforge/editor/pipeline.py"),
        fix_instructions=(
            "Fix escape_ffmpeg_filter_path() in clipforge/editor/subtitles.py to escape backslashes, colons, single quotes, and brackets consistently across Windows/Linux."
        ),
        verification_tests=("tests/test_production_overhaul.py",),
    ),
    SeededPlaybook(
        playbook_id="pillow_logo_or_font_oserror",
        match_patterns=(
            r"(?:clipforge[/\\]editor[/\\](?:branding|fonts)\.py)[\s\S]{0,400}(?:OSError: cannot open resource|UnidentifiedImageError|ValueError)",
            r"cannot open resource[\s\S]{0,200}(?:\.ttf|\.otf|\.png)",
        ),
        category="code_bug",
        auto_fixable=True,
        title="Branding Logo Decoding or Font Resource Loading OSError",
        root_cause="Invalid/corrupt logo_data_url/logo_path or missing system TrueType font path crashed watermark/end-card rendering instead of falling back.",
        target_files=("clipforge/editor/branding.py", "clipforge/editor/fonts.py"),
        fix_instructions=(
            "Guard font and logo decoding in clipforge/editor/branding.py and fonts.py with safe fallbacks to system fonts / ImageFont.load_default() / text-only watermark."
        ),
        verification_tests=("tests/test_logo_and_direct_upload.py",),
    ),
    SeededPlaybook(
        playbook_id="state_store_corrupt_json_or_folder_race",
        match_patterns=(
            r"(?:clipforge[/\\]storage[/\\](?:state_store|gdrive)\.py|clipforge[/\\]uploader[/\\]direct_upload\.py|clipforge[/\\]scanner[/\\]dedup\.py)[\s\S]{0,400}json\.JSONDecodeError",
            r"json\.decoder\.JSONDecodeError[\s\S]{0,200}(?:clip_history|scheduler_state|ingestion_state|direct_upload_history|music_history)",
        ),
        category="code_bug",
        auto_fixable=True,
        title="Corrupt/Empty JSON State File in DriveStateStore or Dedup",
        root_cause="Interrupted download or empty state JSON in _clipforge_state/ raised unhandled json.JSONDecodeError instead of recovering gracefully.",
        target_files=("clipforge/storage/state_store.py", "clipforge/uploader/direct_upload.py", "clipforge/scanner/dedup.py"),
        fix_instructions=(
            "Wrap JSON parsing in try/except json.JSONDecodeError and initialize clean default state structures with warning logs rather than crashing the pipeline."
        ),
        verification_tests=("tests/test_storage_and_quota.py", "tests/test_logo_and_direct_upload.py"),
    ),
    SeededPlaybook(
        playbook_id="circular_import_partial_module",
        match_patterns=(
            r"ImportError: cannot import name .+ from partially initialized module",
            r"most likely due to a circular import",
        ),
        category="code_bug",
        auto_fixable=True,
        title="Python Circular Import in Partially Initialized Module",
        root_cause="Top-level bidirectional import created a module initialization cycle under CLI or subpackage entrypoints.",
        target_files=("clipforge/cli.py", "clipforge/healer/agent.py", "clipforge/storage/gdrive.py"),
        fix_instructions=(
            "Guard type-only imports with `if TYPE_CHECKING:` and move runtime cross-module imports inside the calling functions."
        ),
        verification_tests=("tests/test_manual_mode.py", "tests/test_healer.py"),
    ),
    SeededPlaybook(
        playbook_id="analytics_api_optional_field_keyerror",
        match_patterns=(
            r"clipforge[/\\]analytics[/\\](?:youtube|instagram|facebook|aggregator|custom_api)\.py[\s\S]{0,400}(?:KeyError|TypeError|ValueError)",
        ),
        category="code_bug",
        auto_fixable=True,
        title="Analytics API Optional/Missing Payload Field KeyError",
        root_cause="Platform API omitted optional insights or video metrics fields (e.g. brand-new channel, Reel without plays/saves) and triggered direct indexing KeyError.",
        target_files=(
            "clipforge/analytics/youtube.py",
            "clipforge/analytics/instagram.py",
            "clipforge/analytics/facebook.py",
            "clipforge/analytics/aggregator.py",
        ),
        fix_instructions=(
            "Use safe dict.get() lookups and None/zero coercion when normalizing platform stats so missing optional API fields report 0/null without crashing sync."
        ),
        verification_tests=("tests/test_phase6_analytics.py",),
    ),
    SeededPlaybook(
        playbook_id="whisper_oom_or_po_token_startup",
        match_patterns=(
            r"mkl_malloc: failed to allocate memory",
            r"(?:faster_whisper|WhisperModel).*MemoryError",
            r"(?:bgutil|po.?token).*(?:Timeout|failed to start|connection refused)",
        ),
        category="code_bug",
        auto_fixable=True,
        title="Whisper Memory Allocation or PO-Token Provider Startup Failure",
        root_cause="Whisper model/compute_type exceeded host RAM or cold bgutil PO-token HTTP server startup exceeded readiness timeout.",
        target_files=("clipforge/scanner/moment_extractor.py", "clipforge/scanner/pot_provider.py"),
        fix_instructions=(
            "Gracefully degrade Whisper model size/compute_type on mkl_malloc/MemoryError and capture stderr + clean readiness polling in pot_provider.py."
        ),
        verification_tests=("tests/test_phase3.py", "tests/test_stage1_upgrade.py"),
    ),
    SeededPlaybook(
        playbook_id="scheduler_attribute_or_worker_csv_drift",
        match_patterns=(
            r"(?:clipforge[/\\]scheduler[/\\](?:manager|pipeline_stages)\.py|clipforge[/\\]cli\.py)[\s\S]{0,400}AttributeError",
            r"fromJson[\s\S]{0,200}worker_csv",
        ),
        category="code_bug",
        auto_fixable=True,
        title="Scheduler / Stage2 Matrix Worker CSV or Dataclass Attribute Drift",
        root_cause="Dataclass attribute rename or GITHUB_OUTPUT bracketed formatting triggered AttributeError or workflow secret masking errors.",
        target_files=("clipforge/scheduler/pipeline_stages.py", "clipforge/scheduler/manager.py", "clipforge/cli.py"),
        fix_instructions=(
            "Align dataclass attribute names across callers and keep Stage 2 matrix outputs strictly bracket/brace-free comma-delimited strings."
        ),
        verification_tests=("tests/test_stage2_stage3_pipeline.py",),
    ),
)

_COMPILED_NON_AI_PATTERNS: tuple[tuple[NonAISolvableRule, tuple[re.Pattern[str], ...]], ...] = tuple(
    (
        rule,
        tuple(re.compile(pat, re.IGNORECASE) for pat in rule.match_patterns),
    )
    for rule in NON_AI_SOLVABLE_RULES
)

_COMPILED_SEEDED_PATTERNS: tuple[tuple[SeededPlaybook, tuple[re.Pattern[str], ...]], ...] = tuple(
    (
        pb,
        tuple(re.compile(pat, re.IGNORECASE) for pat in pb.match_patterns),
    )
    for pb in SEEDED_AI_SOLVABLE_PLAYBOOKS
)


def match_non_ai_solvable_rule(corpus: str) -> NonAISolvableRule | None:
    """Match the highest-priority human-action-required boundary rule, or None."""
    if not corpus:
        return None
    for rule, patterns in _COMPILED_NON_AI_PATTERNS:
        if any(p.search(corpus) for p in patterns):
            return rule
    return None


def match_seeded_ai_playbook(corpus: str) -> SeededPlaybook | None:
    """Match the best pre-seeded AI-solvable playbook against a sanitized log corpus."""
    if not corpus:
        return None
    for playbook, patterns in _COMPILED_SEEDED_PATTERNS:
        if any(p.search(corpus) for p in patterns):
            return playbook
    return None


def build_seeded_catalog_index() -> dict[str, Any]:
    """Return a public-safe JSON summary of seeded AI playbooks and human-action rules."""
    return {
        "schema_version": 1,
        "ai_solvable_playbooks": [
            {
                "playbook_id": pb.playbook_id,
                "category": pb.category,
                "auto_fixable": pb.auto_fixable,
                "title": pb.title,
                "root_cause": pb.root_cause,
                "target_files": list(pb.target_files),
                "fix_instructions": pb.fix_instructions,
                "verification_tests": list(pb.verification_tests),
            }
            for pb in SEEDED_AI_SOLVABLE_PLAYBOOKS
        ],
        "non_ai_solvable_rules": [
            {
                "rule_id": rule.rule_id,
                "category": rule.category,
                "auto_fixable": rule.auto_fixable,
                "title": rule.title,
                "reason": rule.reason,
                "remediation_steps": list(rule.remediation_steps),
            }
            for rule in NON_AI_SOLVABLE_RULES
        ],
    }
