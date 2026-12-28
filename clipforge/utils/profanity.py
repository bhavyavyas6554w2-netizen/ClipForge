"""Unified Brand-Safe Profanity & Adult-Content Sanitizer (single source of truth).

Used across burned-in subtitles (ASS/SRT), AI/fallback clip titles, descriptions,
post captions, hashtags, manual clips, and Drive CVideo direct-upload metadata.
"""

from __future__ import annotations

from functools import lru_cache
import re
from typing import Iterable, Sequence

VALID_PROFANITY_FILTER_MODES: frozenset[str] = frozenset({"mask", "remove", "off"})

# Strict Scunthorpe-safe allowlist (case-insensitive) so legitimate words are never censored.
_SAFE_ALLOWLIST: frozenset[str] = frozenset(
    {
        "analyst",
        "analysts",
        "assassin",
        "assassins",
        "assault",
        "assemble",
        "assembly",
        "assess",
        "assessed",
        "assessing",
        "assessment",
        "asset",
        "assets",
        "assign",
        "assigned",
        "assignment",
        "assist",
        "assistant",
        "associate",
        "assume",
        "assure",
        "basement",
        "bass",
        "brass",
        "button",
        "buttons",
        "classic",
        "classics",
        "class",
        "classes",
        "classify",
        "classroom",
        "cocktail",
        "cocktails",
        "cockpit",
        "compass",
        "cumulative",
        "dickens",
        "dickinson",
        "document",
        "documents",
        "documentary",
        "embassy",
        "grass",
        "glass",
        "harass",
        "hancock",
        "mass",
        "pass",
        "passed",
        "passes",
        "passing",
        "passion",
        "passport",
        "password",
        "peacock",
        "peacocks",
        "scunthorpe",
        "sextet",
        "sexton",
        "shiitake",
        "shuttlecock",
        "therapist",
        "therapists",
        "title",
        "titles",
        "titled",
        "weathercock",
    }
)

# Core profanity, adult/NSFW terms, and hate slurs matched strictly on whole words (\b).
_DEFAULT_PROFANITY_PATTERNS: tuple[str, ...] = (
    # Strong swears & compound/inflected derivatives
    r"motherfuck(?:er|ers|ing|in|s)?",
    r"clusterfuck(?:s)?",
    r"mindfuck(?:ed|ing|s)?",
    r"fuck(?:ing|in|ed|er|ers|s|wit|wits|tard|tards|boy|boys|toy|toys|up|ups)?",
    r"(?:bull|horse|ape|dip|bat)shit+(?:s)?",
    r"shit+(?:head|heads|show|shows|load|loads|ty|tier|tiest|ting|ted|s)?",
    r"bitch(?:es|ing|in|y|ier|iest|ed|s)?",
    r"(?:ass|jack|dumb|fat|smart)hole(?:s)?",
    r"asshole(?:s)?",
    r"(?:jack|dumb|fat|smart)ass(?:es)?",
    r"\bass\b",
    r"bastard(?:s)?",
    r"cunt(?:s)?",
    r"cocksucker(?:s|ing)?",
    r"cock(?:s|y|head|heads)?",
    r"dickhead(?:s)?",
    r"dick(?:s)?",
    r"puss(?:y|ies)",
    r"whore(?:s)?",
    r"slut(?:s|ty|tier|tiest)?",
    r"skank(?:s|y)?",
    r"twat(?:s)?",
    r"prick(?:s)?",
    r"douche(?:bag|bags)?",
    r"wanker(?:s)?",
    r"bollocks",
    r"goddamn(?:ed|it)?",
    # Explicit adult / NSFW sexual terms
    r"porn(?:o|ography|hub|star|stars)?",
    r"nsfw",
    r"onlyfans",
    r"hentai",
    r"milf(?:s)?",
    r"bdsm",
    r"erotic(?:a)?",
    r"blowjob(?:s)?",
    r"handjob(?:s)?",
    r"rimjob(?:s)?",
    r"cumshot(?:s)?",
    r"cumming",
    r"cum",
    r"orgasm(?:s|ic)?",
    r"masturbat(?:e|es|ed|ing|ion)",
    r"dildo(?:s)?",
    r"vagina(?:s)?",
    r"penis(?:es)?",
    r"boob(?:s|ies)?",
    r"titt(?:y|ies)",
    r"tits",
    r"stripper(?:s)?",
    r"prostitut(?:e|es|ion)",
    # Hate slurs
    r"nigg(?:er|ers|a|as)",
    r"fagg(?:ot|ots)",
    r"fag(?:s)?",
    r"retard(?:ed|s)?",
    r"kike(?:s)?",
    r"chink(?:s)?",
    r"wetback(?:s)?",
    r"trann(?:y|ies)",
)

_DEFAULT_WORD_RE = re.compile(
    r"\b(?:" + "|".join(_DEFAULT_PROFANITY_PATTERNS) + r")\b",
    re.IGNORECASE,
)

# Stem matcher used only inside hashtag bodies (where spaces/word-boundaries don't separate #fuckyeah).
_HASHTAG_STEM_PATTERNS: tuple[str, ...] = (
    r"fuck",
    r"shit",
    r"bitch",
    r"asshole",
    r"bastard",
    r"cunt",
    r"cocksucker",
    r"dickhead",
    r"whore",
    r"slut",
    r"pussy",
    r"porn",
    r"nsfw",
    r"onlyfans",
    r"hentai",
    r"bdsm",
    r"nigg(?:er|a)",
    r"faggot",
    r"goddamn",
)
_HASHTAG_STEM_RE = re.compile(r"(?:" + "|".join(_HASHTAG_STEM_PATTERNS) + r")", re.IGNORECASE)


def normalize_profanity_mode(raw_mode: str | None, *, enabled: bool = True) -> str:
    """Normalize profanity filter mode into 'mask', 'remove', or 'off'."""
    if not enabled:
        return "off"
    cleaned = str(raw_mode or "mask").strip().lower()
    return cleaned if cleaned in VALID_PROFANITY_FILTER_MODES else "mask"


_CUSTOM_TERM_CHUNK_SIZE = 150
_MAX_CUSTOM_BLOCKED_TERMS = 2000


def _normalize_custom_terms(custom_blocked_words: Sequence[str] | str | None) -> tuple[str, ...]:
    if not custom_blocked_words:
        return ()
    if isinstance(custom_blocked_words, (str, bytes)):
        raw_items: Iterable[Any] = [custom_blocked_words]
    else:
        raw_items = custom_blocked_words
    seen_lower: set[str] = set()
    terms: list[str] = []
    for raw in raw_items:
        term = str(raw or "").strip()
        if not term:
            continue
        key = term.lower()
        if key in seen_lower:
            continue
        seen_lower.add(key)
        terms.append(term)
        if len(terms) >= _MAX_CUSTOM_BLOCKED_TERMS:
            break
    # Sort longer terms first so multi-word phrases win cleanly
    terms.sort(key=len, reverse=True)
    return tuple(terms)


@lru_cache(maxsize=64)
def _compile_custom_patterns_cached(terms: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    if not terms:
        return ()

    def _build_part(term: str) -> str:
        pat = re.escape(term)
        if term[0].isalnum() and term[-1].isalnum():
            return rf"\b{pat}\b"
        return pat

    compiled: list[re.Pattern[str]] = []
    for i in range(0, len(terms), _CUSTOM_TERM_CHUNK_SIZE):
        chunk = terms[i : i + _CUSTOM_TERM_CHUNK_SIZE]
        escaped_chunk = [_build_part(t) for t in chunk]
        try:
            compiled.append(re.compile("(?:" + "|".join(escaped_chunk) + ")", re.IGNORECASE))
        except re.error:
            # Safe per-term fallback in case of pathological regex engine/group limit
            for part in escaped_chunk:
                try:
                    compiled.append(re.compile(part, re.IGNORECASE))
                except re.error:
                    continue
    return tuple(compiled)


def _compile_custom_patterns(custom_blocked_words: Sequence[str] | str | None) -> tuple[re.Pattern[str], ...]:
    terms = _normalize_custom_terms(custom_blocked_words)
    if not terms:
        return ()
    return _compile_custom_patterns_cached(terms)


def _compile_custom_regex(custom_blocked_words: Sequence[str] | str | None) -> re.Pattern[str] | None:
    patterns = _compile_custom_patterns(custom_blocked_words)
    return patterns[0] if patterns else None


def _mask_profane_word(word: str) -> str:
    """Mask the middle of a single profane word while preserving case and readability.

    Examples:
        fuck -> f***
        FUCK -> F***
        fucking -> f***ing
        Fucking -> F***ing
        shit -> s***
        bitch -> b***h
        asshole -> a*****e
    """
    if not word:
        return ""
    lower = word.lower()
    n = len(word)
    if lower.startswith("fuck") and n > 4:
        return f"{word[0]}***{word[4:]}"
    if n <= 4:
        return f"{word[0]}***"
    return f"{word[0]}{'*' * (n - 2)}{word[-1]}"


def _replace_match_mask(match: re.Match[str], *, honor_allowlist: bool) -> str:
    token = match.group(0)
    if honor_allowlist and token.lower() in _SAFE_ALLOWLIST:
        return token
    return _mask_profane_word(token)


def sanitize_text(
    text: str | None,
    *,
    enabled: bool = True,
    mode: str = "mask",
    custom_blocked_words: Sequence[str] = (),
    preserve_newlines: bool = False,
) -> str:
    """Sanitize profanity and adult/NSFW terms in free text using 'mask', 'remove', or 'off'."""
    raw = str(text or "")
    if not raw:
        return ""
    eff_mode = normalize_profanity_mode(mode, enabled=enabled)
    if eff_mode == "off":
        return raw

    custom_patterns = _compile_custom_patterns(custom_blocked_words)

    if eff_mode == "mask":
        out = _DEFAULT_WORD_RE.sub(
            lambda m: _replace_match_mask(m, honor_allowlist=True),
            raw,
        )
        for pat in custom_patterns:
            out = pat.sub(lambda m: _replace_match_mask(m, honor_allowlist=False), out)
        return out if preserve_newlines else " ".join(out.split()).strip()

    # mode == "remove"
    def _strip_default(m: re.Match[str]) -> str:
        tok = m.group(0)
        return tok if tok.lower() in _SAFE_ALLOWLIST else ""

    out = _DEFAULT_WORD_RE.sub(_strip_default, raw)
    for pat in custom_patterns:
        out = pat.sub("", out)

    if preserve_newlines:
        cleaned_lines = [re.sub(r"[ \t]{2,}", " ", ln).strip() for ln in out.splitlines()]
        # Clean stray spaces before punctuation introduced by removed words
        cleaned_lines = [re.sub(r"\s+([,!?;:.])", r"\1", ln) for ln in cleaned_lines]
        return "\n".join(cleaned_lines).strip()

    collapsed = re.sub(r"\s+", " ", out).strip()
    collapsed = re.sub(r"\s+([,!?;:.])", r"\1", collapsed)
    return collapsed.strip()


def sanitize_word_token(
    token: str | None,
    *,
    enabled: bool = True,
    mode: str = "mask",
    custom_blocked_words: Sequence[str] = (),
) -> str:
    """Sanitize a single timed subtitle word token without altering its timing slot."""
    raw = str(token or "").strip()
    if not raw:
        return ""
    return sanitize_text(
        raw,
        enabled=enabled,
        mode=mode,
        custom_blocked_words=custom_blocked_words,
        preserve_newlines=False,
    )


def contains_profanity(
    text: str | None,
    *,
    custom_blocked_words: Sequence[str] = (),
    check_hashtag_stems: bool = False,
) -> bool:
    """Return True if ``text`` contains any blocked profanity or adult/NSFW term."""
    raw = str(text or "").strip()
    if not raw:
        return False
    for m in _DEFAULT_WORD_RE.finditer(raw):
        if m.group(0).lower() not in _SAFE_ALLOWLIST:
            return True
    for pat in _compile_custom_patterns(custom_blocked_words):
        if pat.search(raw):
            return True
    if check_hashtag_stems:
        body = raw.lstrip("#").lower()
        if body and body not in _SAFE_ALLOWLIST and _HASHTAG_STEM_RE.search(body):
            return True
    return False


def sanitize_hashtags(
    hashtags: Iterable[str],
    *,
    enabled: bool = True,
    mode: str = "mask",
    custom_blocked_words: Sequence[str] = (),
) -> list[str]:
    """Drop any hashtag containing profanity/adult/blocked terms so no '#f***' tags leak."""
    eff_mode = normalize_profanity_mode(mode, enabled=enabled)
    out: list[str] = []
    seen_lower: set[str] = set()
    for raw_tag in hashtags:
        tag = str(raw_tag or "").strip()
        if not tag:
            continue
        body = tag.lstrip("#").strip()
        if not body or "*" in body:
            if eff_mode != "off":
                continue
        if eff_mode != "off" and contains_profanity(
            body,
            custom_blocked_words=custom_blocked_words,
            check_hashtag_stems=True,
        ):
            continue
        normalized = tag if tag.startswith("#") else f"#{body}"
        if normalized.lower() not in seen_lower:
            seen_lower.add(normalized.lower())
            out.append(normalized)
    return out
