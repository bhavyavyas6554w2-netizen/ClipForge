"""Pre-upload Policy Judge for Campaign Mode (FreeLLMAPI + deterministic rule-checker)."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Sequence

import requests

from clipforge.campaigns.models import CampaignBrief, normalize_platform_list
from clipforge.security import redact_secrets, validate_http_url

logger = logging.getLogger(__name__)

_STOPWORDS = frozenset(
    {
        "about",
        "after",
        "also",
        "and",
        "any",
        "are",
        "been",
        "before",
        "being",
        "between",
        "both",
        "but",
        "clip",
        "clips",
        "could",
        "does",
        "each",
        "for",
        "from",
        "have",
        "here",
        "into",
        "just",
        "keep",
        "make",
        "more",
        "most",
        "must",
        "need",
        "only",
        "other",
        "over",
        "should",
        "show",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "video",
        "videos",
        "very",
        "want",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "with",
        "without",
        "would",
        "your",
    }
)
_HASHTAG_RE = re.compile(r"#([A-Za-z0-9_]+)")


def extract_brief_keywords(brief_text: str) -> list[str]:
    """Extract distinctive lowercase keywords (>= 3 chars) from a campaign brief."""
    tokens = re.findall(r"[a-z0-9]+", brief_text.lower())
    out: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        if len(tok) < 3 or tok in _STOPWORDS or tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
    return out


def find_banned_keyword_matches(text: str, banned_keywords: Sequence[str]) -> list[str]:
    """Return any banned keywords/phrases matched in text (case-insensitive)."""
    if not text or not banned_keywords:
        return []
    haystack = text.lower()
    matches: list[str] = []
    for raw_kw in banned_keywords:
        kw = str(raw_kw).strip()
        if not kw:
            continue
        kw_lower = kw.lower()
        # Use strict boundaries for very short words; prefix boundary for longer single words
        # so 'sponsor' catches 'sponsored'/'sponsorship' while avoiding 'class'/'alphabet'.
        if re.fullmatch(r"[a-z0-9]+", kw_lower):
            if len(kw_lower) <= 3:
                pattern = rf"(?<![a-z0-9]){re.escape(kw_lower)}(?![a-z0-9])"
            else:
                pattern = rf"(?<![a-z0-9]){re.escape(kw_lower)}"
            if re.search(pattern, haystack):
                matches.append(kw)
        else:
            if kw_lower in haystack:
                matches.append(kw)
    return matches


def _extract_meta_field(clip_metadata: Any, key: str, default: Any = None) -> Any:
    if isinstance(clip_metadata, dict):
        return clip_metadata.get(key, default)
    return getattr(clip_metadata, key, default)


def _extract_duration_seconds(clip_metadata: Any) -> float | None:
    for key in ("duration_seconds", "duration"):
        val = _extract_meta_field(clip_metadata, key)
        if val not in (None, ""):
            try:
                return float(val)
            except (TypeError, ValueError):
                pass
    start_val = _extract_meta_field(clip_metadata, "start_seconds")
    if start_val in (None, ""):
        start_val = _extract_meta_field(clip_metadata, "start_sec")
    end_val = _extract_meta_field(clip_metadata, "end_seconds")
    if end_val in (None, ""):
        end_val = _extract_meta_field(clip_metadata, "end_sec")
    if start_val not in (None, "") and end_val not in (None, ""):
        try:
            diff = float(end_val) - float(start_val)
            if diff > 0:
                return diff
        except (TypeError, ValueError):
            pass
    return None


def _collect_clip_hashtags(clip_metadata: Any, title: str, description: str) -> set[str]:
    tags: set[str] = set()
    for field_name in ("tags", "hashtags"):
        raw_tags = _extract_meta_field(clip_metadata, field_name)
        if isinstance(raw_tags, str):
            items = [part for part in re.split(r"[\s,]+", raw_tags) if part]
        elif isinstance(raw_tags, (list, tuple, set)):
            items = [str(item) for item in raw_tags]
        else:
            items = []
        for item in items:
            cleaned = "".join(item.strip().split()).lstrip("#").lower()
            if cleaned:
                tags.add(cleaned)

    for text_blob in (title, description):
        for m in _HASHTAG_RE.findall(text_blob or ""):
            tags.add(m.lower())
    return tags


def _resolve_target_platforms(clip_metadata: Any, target_platforms: Sequence[str] | None) -> tuple[str, ...]:
    if target_platforms is not None:
        return normalize_platform_list(list(target_platforms))
    for field_name in ("platforms", "target_platforms", "platform"):
        raw = _extract_meta_field(clip_metadata, field_name)
        if raw not in (None, "", [], ()):
            return normalize_platform_list(raw)
    return ()


def check_deterministic_rules(
    clip_metadata: dict[str, Any] | Any,
    transcript: str,
    campaign: CampaignBrief,
    min_compliance_score: int = 70,
    target_platforms: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Run strict deterministic campaign policy checks (duration, keywords, hashtags, platforms)."""
    violations: list[str] = []
    threshold = max(0, min(100, int(min_compliance_score)))

    title = str(
        _extract_meta_field(clip_metadata, "title")
        or _extract_meta_field(clip_metadata, "hook_title")
        or ""
    ).strip()
    description = str(
        _extract_meta_field(clip_metadata, "description")
        or _extract_meta_field(clip_metadata, "caption")
        or ""
    ).strip()

    # 1. Duration bounds
    duration = _extract_duration_seconds(clip_metadata)
    if duration is not None:
        if duration < float(campaign.min_seconds):
            violations.append(
                f"Duration {duration:.1f}s is below campaign minimum {campaign.min_seconds:.1f}s"
            )
        elif duration > float(campaign.max_seconds):
            violations.append(
                f"Duration {duration:.1f}s exceeds campaign maximum {campaign.max_seconds:.1f}s"
            )

    # 2. Banned keywords across transcript, title, and caption/description
    combined_text = " ".join(part for part in (transcript, title, description) if part)
    matched_banned = find_banned_keyword_matches(combined_text, campaign.banned_keywords)
    if matched_banned:
        violations.append(f"Banned keyword(s) detected: {', '.join(matched_banned)}")

    # 3. Required hashtags
    if campaign.required_hashtags:
        present_tags = _collect_clip_hashtags(clip_metadata, title=title, description=description)
        missing_tags = [
            tag
            for tag in campaign.required_hashtags
            if tag.lstrip("#").lower() not in present_tags
        ]
        if missing_tags:
            violations.append(f"Missing required hashtag(s): {', '.join(missing_tags)}")

    # 4. Required caption prefix (checked when a caption/description is supplied)
    if campaign.required_caption_prefix and description:
        if not description.lower().startswith(campaign.required_caption_prefix.lower()):
            violations.append(
                f"Caption does not start with required prefix '{campaign.required_caption_prefix}'"
            )

    # 5. Platform eligibility
    resolved_platforms = _resolve_target_platforms(clip_metadata, target_platforms)
    allowed_set = {p.strip().lower() for p in campaign.allowed_platforms if p.strip()}
    if allowed_set and resolved_platforms:
        disallowed = [p for p in resolved_platforms if p not in allowed_set]
        if disallowed:
            violations.append(
                f"Ineligible platform(s) {disallowed}; allowed: {sorted(allowed_set)}"
            )

    # Compute deterministic 0..100 score
    score = 88
    if not (transcript or "").strip():
        score -= 25
    else:
        brief_kws = extract_brief_keywords(campaign.brief_text)
        if brief_kws:
            hay = combined_text.lower()
            hits = sum(1 for kw in brief_kws if kw in hay)
            overlap_ratio = hits / max(1, min(len(brief_kws), 6))
            score += min(10, int(round(overlap_ratio * 10))) - (6 if hits == 0 else 0)

    if violations:
        score = max(0, min(threshold - 1, score - 35 * len(violations)))
    else:
        score = max(0, min(100, score))

    passed = (len(violations) == 0) and (score >= threshold)
    if violations:
        reason = "; ".join(violations)
    elif passed:
        reason = "Passed all deterministic campaign policy checks."
    else:
        reason = f"Compliance score {score} is below threshold {threshold}."

    return {
        "score": int(score),
        "passed": bool(passed),
        "violations": violations,
        "reason": reason,
    }


def _build_chat_completions_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if cleaned.endswith("/chat/completions"):
        return cleaned
    return f"{cleaned}/chat/completions"


def _parse_llm_json(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        loaded = json.loads(text)
        if isinstance(loaded, dict):
            return loaded
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if match:
        loaded = json.loads(match.group(0))
        if isinstance(loaded, dict):
            return loaded
    raise ValueError("LLM compliance response did not contain a valid JSON object")


def evaluate_clip_compliance(
    clip_metadata: dict[str, Any] | Any,
    transcript: str,
    campaign: CampaignBrief,
    freellm_cfg: Any | None = None,
    min_compliance_score: int = 70,
    target_platforms: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Run pre-upload Policy Judge via FreeLLMAPI with deterministic rule-checker fallback.

    Returns:
        {"score": 0..100, "passed": bool, "violations": list[str], "reason": str}
    """
    threshold = max(0, min(100, int(min_compliance_score)))
    det = check_deterministic_rules(
        clip_metadata=clip_metadata,
        transcript=transcript,
        campaign=campaign,
        min_compliance_score=threshold,
        target_platforms=target_platforms,
    )

    use_llm = bool(
        freellm_cfg is not None
        and getattr(freellm_cfg, "is_configured", False)
        and getattr(freellm_cfg, "api_key", None)
        and getattr(freellm_cfg, "base_url", None)
    )
    if not use_llm:
        if not det["passed"]:
            logger.warning(
                "Policy Judge BLOCKED clip for campaign '%s' (score=%d/%d): %s",
                campaign.name,
                det["score"],
                threshold,
                det["reason"],
            )
        return det

    duration = _extract_duration_seconds(clip_metadata)
    title = str(
        _extract_meta_field(clip_metadata, "title")
        or _extract_meta_field(clip_metadata, "hook_title")
        or ""
    ).strip()
    description = str(
        _extract_meta_field(clip_metadata, "description")
        or _extract_meta_field(clip_metadata, "caption")
        or ""
    ).strip()
    resolved_platforms = _resolve_target_platforms(clip_metadata, target_platforms)

    system_prompt = (
        "You are a strict pre-upload compliance Policy Judge for pay-per-view clipping campaigns "
        "(Whop Content Rewards / Vyro). Evaluate whether the clip transcript and metadata satisfy "
        "the campaign brief, avoid banned topics/sponsor reads/off-topic content, and meet all "
        "duration/hashtag/platform rules. Return ONLY valid JSON: "
        '{"score": 0-100, "passed": true/false, "violations": ["..."], "reason": "1-2 sentences"}'
    )
    user_payload = {
        "campaign": {
            "name": campaign.name,
            "marketplace": campaign.marketplace,
            "brief_text": campaign.brief_text,
            "min_seconds": campaign.min_seconds,
            "max_seconds": campaign.max_seconds,
            "required_hashtags": list(campaign.required_hashtags),
            "required_caption_prefix": campaign.required_caption_prefix,
            "banned_keywords": list(campaign.banned_keywords),
            "allowed_platforms": list(campaign.allowed_platforms),
        },
        "clip": {
            "title": title,
            "description": description,
            "duration_seconds": duration,
            "target_platforms": list(resolved_platforms),
            "transcript": (transcript or "")[:2500],
        },
        "deterministic_violations": det["violations"],
    }

    try:
        url = validate_http_url(_build_chat_completions_url(str(freellm_cfg.base_url)))
        timeout_sec = max(90, int(getattr(freellm_cfg, "timeout_seconds", 90) or 90))
        resp = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {freellm_cfg.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": getattr(freellm_cfg, "model", "gpt-4o-mini"),
                "temperature": 0.1,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                ],
            },
            timeout=timeout_sec,
        )
        resp.raise_for_status()
        body = resp.json()
        raw_content = body["choices"][0]["message"]["content"]
        parsed = _parse_llm_json(raw_content)

        raw_score = float(parsed.get("score", det["score"]))
        if 0.0 < raw_score <= 1.0:
            raw_score *= 100.0
        llm_score = max(0, min(100, int(round(raw_score))))
        llm_violations = [str(v).strip() for v in (parsed.get("violations") or []) if str(v).strip()]
        llm_reason = str(parsed.get("reason") or "").strip()
        llm_passed = bool(parsed.get("passed", llm_score >= threshold))

        combined_violations: list[str] = list(det["violations"])
        for v in llm_violations:
            if v not in combined_violations:
                combined_violations.append(v)

        final_score = llm_score
        if det["violations"]:
            final_score = max(0, min(threshold - 1, llm_score - 35 * len(det["violations"])))

        passed = (
            len(det["violations"]) == 0
            and len(combined_violations) == 0
            and llm_passed
            and final_score >= threshold
        )
        if det["violations"]:
            reason = "; ".join(combined_violations)
        elif llm_reason:
            reason = llm_reason
        elif combined_violations:
            reason = "; ".join(combined_violations)
        else:
            reason = f"Policy Judge score {final_score}/100"
        result = {
            "score": int(final_score),
            "passed": bool(passed),
            "violations": combined_violations,
            "reason": reason,
        }
    except Exception as exc:
        logger.warning(
            "FreeLLMAPI Policy Judge failed (%s); using deterministic rule-checker.",
            redact_secrets(str(exc), [getattr(freellm_cfg, "api_key", None)]),
        )
        result = det

    if not result["passed"]:
        logger.warning(
            "Policy Judge BLOCKED clip for campaign '%s' (score=%d/%d): %s",
            campaign.name,
            result["score"],
            threshold,
            result["reason"],
        )
    return result
