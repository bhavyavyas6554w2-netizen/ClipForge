"""Shared security utilities for secret redaction, path safety, URL validation, and file permissions."""

from __future__ import annotations

import ipaddress
import os
import re
import stat
from pathlib import Path
from typing import Iterable, Mapping
from urllib.parse import urlsplit

_URL_CREDENTIALS_RE = re.compile(r"(https?://)([^/\s:@]+:[^/\s@]+)@", re.IGNORECASE)
_QUERY_SECRET_RE = re.compile(
    r"([?&](?:access_token|refresh_token|client_secret|api_key|apikey|token|password|app_password|secret|key|auth_token|oauth_token|signature)=)([^&\s'\"<>]+)",
    re.IGNORECASE,
)
_HEADER_SECRET_RE = re.compile(
    r"(?i)\b(Authorization|X-API-Key|X-Goog-API-Key|Proxy-Authorization)\s*[:=]\s*(?:Bearer\s+|Basic\s+|OAuth\s+|token\s+)?([^\s,'\"\}\]]+)"
)
_ENV_ASSIGNMENT_SECRET_RE = re.compile(
    r"(?i)\b((?:GEMINI|OPENAI|ANTHROPIC|NVIDIA|GROQ|OPENROUTER|DEEPSEEK|MISTRAL|XAI|LLM|FREELLM|CAMPAIGN_DISCOVERY)_API_KEY|GMAIL_APP_PASSWORD|HEALER_PAT|GITHUB_TOKEN)\s*[:=]\s*[\"']?([^\s,'\"\}\]]+)"
)
_AUTH_SCHEME_RE = re.compile(
    r"(?i)\b(Bearer|OAuth|Basic)\s+([A-Za-z0-9\-._~+/]{8,}=*)"
)
_TOKEN_PREFIX_RES: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"ya29\.[0-9A-Za-z\-_]{15,}"),
    re.compile(r"1//[0-9A-Za-z\-_]{15,}"),
    re.compile(r"GOCSPX-[0-9A-Za-z\-_]{10,}"),
    re.compile(r"(?:ghp|gho|ghs|ghu)_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}"),
    re.compile(r"\bsk-[A-Za-z0-9\-_]{16,}"),
    re.compile(r"\bnvapi-[A-Za-z0-9\-_]{16,}"),
    re.compile(r"\bgsk_[A-Za-z0-9]{16,}"),
    re.compile(r"\bxai-[A-Za-z0-9\-_]{16,}"),
    re.compile(r"\bEAA[A-Za-z0-9]{16,}"),
    re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{25,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"),
)

ALLOW_MARKER = "secret-scan: allow"

# Shared secret-scanning rules used by both clipforge.healer.patcher and scripts/secret_scan.py.
SECRET_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Google API Key", re.compile(r"AIza[0-9A-Za-z\-_]{20,}")),
    ("Google OAuth Access Token", re.compile(r"ya29\.[0-9A-Za-z\-_]{15,}")),
    ("Google OAuth Refresh Token", re.compile(r"1//[0-9A-Za-z\-_]{20,}")),
    ("Google OAuth Client Secret", re.compile(r"GOCSPX-[0-9A-Za-z\-_]{12,}")),
    ("Google OAuth Client ID", re.compile(r"[0-9]{10,}-[0-9a-zA-Z]{20,}\.apps\.googleusercontent\.com")),
    ("GitHub Token", re.compile(r"\b(?:ghp|gho|ghs|ghu)_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}")),
    ("API Secret Key (sk-)", re.compile(r"\bsk-[A-Za-z0-9\-_]{16,}")),
    ("NVIDIA NIM API Key", re.compile(r"\bnvapi-[A-Za-z0-9\-_]{16,}")),
    ("Groq API Key", re.compile(r"\bgsk_[A-Za-z0-9]{16,}")),
    ("xAI API Key", re.compile(r"\bxai-[A-Za-z0-9\-_]{16,}")),
    ("Meta Graph Token (EAA)", re.compile(r"\bEAA[A-Za-z0-9]{20,}")),
    ("Telegram Bot Token", re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}")),
    ("Private Key Header", re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----")),
    ("JWT Token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("Windows User Path", re.compile(r"[A-Za-z]:(?:\\\\|\\|/)Users(?:\\\\|\\|/)[^\s\"'`<>]+")),
    (
        "Hardcoded Secret Assignment",
        re.compile(
            r"(?i)(?:access_token|refresh_token|client_secret|gmail_app_password|app_password|api_key)\s*[:=]\s*[\"']([A-Za-z0-9_\-]{16,})[\"']"
        ),
    ),
)

_SENSITIVE_ENV_SUBSTRINGS = (
    "SECRET",
    "TOKEN",
    "PASSWORD",
    "PASSWD",
    "API_KEY",
    "APIKEY",
    "PRIVATE_KEY",
    "COOKIE",
    "CREDENTIAL",
    "APP_PASSWORD",
    "AUTH_HEADER",
)
_SENSITIVE_ENV_EXACT = {
    "FREELLM_API_KEY",
    "FREELLM_BASE_URL",
    "LLM_API_KEY",
    "LLM_BASE_URL",
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "NVIDIA_API_KEY",
    "GROQ_API_KEY",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
    "MISTRAL_API_KEY",
    "XAI_API_KEY",
    "GMAIL_ALERT_EMAIL",
    "GMAIL_ALERT_TO",
    "GMAIL_APP_PASSWORD",
    "PUBLIC_VIDEO_BASE_URL",
    "GOOGLE_DRIVE_CREDENTIALS_FILE",
    "GOOGLE_TOKEN_FILE",
    "YOUTUBE_CLIENT_SECRETS_FILE",
    "YOUTUBE_TOKEN_FILE",
    "YT_COOKIES_FILE",
    "DRIVE_ACLIPS_FOLDER_ID",
    "DRIVE_CCLIPS_FOLDER_ID",
    "DRIVE_PCLIPS_FOLDER_ID",
    "DRIVE_MUSIC_FOLDER_ID",
    "DRIVE_STATE_FOLDER_ID",
    "INSTAGRAM_ACCESS_TOKEN",
    "INSTAGRAM_IG_USER_ID",
    "FACEBOOK_ACCESS_TOKEN",
    "FACEBOOK_PAGE_ID",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "CAMPAIGN_DISCOVERY_API_KEY",
    "VPS_HOST",
    "VPS_USER",
    "VPS_SSH_KEY",
    "VPS_WORK_DIR",
    "GITHUB_TOKEN",
    "HEALER_PAT",
    "Authorization",
    "AUTHORIZATION",
}


_AUTO_REDACT_ENV_VARS: tuple[str, ...] = (
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "NVIDIA_API_KEY",
    "GROQ_API_KEY",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
    "MISTRAL_API_KEY",
    "XAI_API_KEY",
    "LLM_API_KEY",
    "FREELLM_API_KEY",
    "INSTAGRAM_ACCESS_TOKEN",
    "FACEBOOK_ACCESS_TOKEN",
    "TELEGRAM_BOT_TOKEN",
    "CAMPAIGN_DISCOVERY_API_KEY",
    "GMAIL_APP_PASSWORD",
    "GITHUB_TOKEN",
    "HEALER_PAT",
)


def redact_secrets(text: str | None, extra_secrets: Iterable[str | None] = ()) -> str:
    """Mask API keys, OAuth tokens, passwords, URL credentials, and auth headers in strings."""
    if not text:
        return ""
    masked = str(text)

    candidate_secrets: list[str] = [str(s) for s in extra_secrets if s]
    for env_key in _AUTO_REDACT_ENV_VARS:
        env_val = os.environ.get(env_key)
        if not env_val:
            continue
        for part in env_val.split(","):
            cleaned_part = part.strip()
            if len(cleaned_part) >= 8:
                candidate_secrets.append(cleaned_part)

    explicit = sorted(
        {s.strip() for s in candidate_secrets if s and len(s.strip()) >= 4},
        key=len,
        reverse=True,
    )
    for secret in explicit:
        masked = masked.replace(secret, "[REDACTED]")

    masked = _URL_CREDENTIALS_RE.sub(r"\1[REDACTED]@", masked)
    masked = _QUERY_SECRET_RE.sub(r"\1[REDACTED]", masked)
    masked = _ENV_ASSIGNMENT_SECRET_RE.sub(r"\1=[REDACTED]", masked)
    masked = _HEADER_SECRET_RE.sub(r"\1: [REDACTED]", masked)
    masked = _AUTH_SCHEME_RE.sub(r"\1 [REDACTED]", masked)
    for pattern in _TOKEN_PREFIX_RES:
        masked = pattern.sub("[REDACTED]", masked)
    return masked


def sanitize_filename_component(
    value: str | None,
    fallback: str = "item",
    *,
    allow_spaces: bool = False,
    max_length: int = 96,
) -> str:
    """Sanitize an untrusted ID or filename leaf against path traversal and option injection."""
    raw = str(value or "").replace("\x00", "").strip()
    if not raw:
        return fallback

    # Drop any directory components from either POSIX or Windows paths.
    leaf = raw.replace("\\", "/").split("/")[-1].strip()
    if not leaf or leaf in {".", ".."}:
        return fallback

    allowed_pattern = r"[^A-Za-z0-9._ \-]" if allow_spaces else r"[^A-Za-z0-9._-]"
    cleaned = re.sub(allowed_pattern, "_", leaf)
    while ".." in cleaned:
        cleaned = cleaned.replace("..", "_")
    cleaned = cleaned.lstrip(".- ")
    cleaned = cleaned.rstrip(". ")
    if max_length > 0 and len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(". ")

    if not cleaned or cleaned in {".", ".."}:
        return fallback
    return cleaned


def ensure_within_dir(
    candidate: str | Path,
    base_dir: str | Path,
    *,
    allow_equal: bool = False,
) -> Path:
    """Resolve ``candidate`` and enforce that it stays strictly inside ``base_dir``."""
    resolved_base = Path(base_dir).resolve(strict=False)
    resolved_candidate = Path(candidate).resolve(strict=False)
    if resolved_candidate == resolved_base:
        if allow_equal:
            return resolved_candidate
        raise ValueError(f"Path '{candidate}' must be inside directory '{base_dir}'.")
    if not resolved_candidate.is_relative_to(resolved_base):
        raise ValueError(f"Path traversal blocked: '{candidate}' escapes '{base_dir}'.")
    return resolved_candidate


def validate_http_url(
    url: str,
    *,
    allow_localhost: bool = True,
    allow_private_ips: bool = True,
    require_https: bool = False,
    disallow_credentials: bool = True,
) -> str:
    """Validate an HTTP(S) URL against unsafe schemes, control chars, creds, and SSRF targets."""
    raw = str(url or "").strip()
    if not raw:
        raise ValueError("URL must not be empty.")
    if raw.startswith("-"):
        raise ValueError("URL must not start with '-' (CLI option injection rejected).")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise ValueError("URL contains invalid control characters.")

    parsed = urlsplit(raw)
    scheme = (parsed.scheme or "").lower()
    allowed_schemes = {"https"} if require_https else {"http", "https"}
    if scheme not in allowed_schemes:
        raise ValueError(
            f"Unsupported URL scheme '{scheme or 'none'}'; allowed: {', '.join(sorted(allowed_schemes))}."
        )

    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("URL must include a valid hostname.")

    if disallow_credentials and (parsed.username is not None or parsed.password is not None):
        raise ValueError("URL must not contain embedded username/password credentials.")

    if not allow_localhost and (
        host in {"localhost", "ip6-localhost"}
        or host.endswith((".localhost", ".local", ".internal"))
    ):
        raise ValueError(f"Localhost/internal hostname '{host}' is not allowed.")

    if not allow_private_ips or not allow_localhost:
        try:
            ip_obj = ipaddress.ip_address(host.strip("[]"))
        except ValueError:
            ip_obj = None
        if ip_obj is not None:
            if not allow_localhost and ip_obj.is_loopback:
                raise ValueError(f"Loopback IP '{host}' is not allowed.")
            if not allow_private_ips and (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_multicast
                or ip_obj.is_reserved
                or ip_obj.is_unspecified
            ):
                raise ValueError(f"Private or link-local IP '{host}' is not allowed.")

    return raw


def is_loopback_host(host: str) -> bool:
    """Return True if ``host`` refers strictly to local loopback (localhost, 127.0.0.1, ::1)."""
    clean = str(host or "").strip().lower().strip("[]")
    if clean in {"localhost", "ip6-localhost"}:
        return True
    try:
        return ipaddress.ip_address(clean).is_loopback
    except ValueError:
        return False


def validate_credentialed_url(
    url: str,
    *,
    has_credentials: bool = True,
    allow_loopback_http: bool = False,
    allow_private_ips: bool = True,
    disallow_credentials: bool = True,
) -> str:
    """Validate an HTTP(S) URL, enforcing HTTPS whenever credentials are transmitted."""
    validated = validate_http_url(
        url,
        allow_localhost=True,
        allow_private_ips=allow_private_ips,
        require_https=False,
        disallow_credentials=disallow_credentials,
    )
    if has_credentials:
        parsed = urlsplit(validated)
        scheme = (parsed.scheme or "").lower()
        host = (parsed.hostname or "").strip().lower()
        if scheme != "https" and not (allow_loopback_http and is_loopback_host(host)):
            raise ValueError(
                "HTTPS is required when sending credentials to external endpoints."
            )
    return validated


def redact_url_for_log(url: str | None) -> str:
    """Strip query strings, fragments, and embedded userinfo from a URL before logging."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlsplit(raw)
        if parsed.scheme and parsed.netloc:
            host = parsed.hostname or ""
            if ":" in host and not host.startswith("["):
                host = f"[{host}]"
            port = f":{parsed.port}" if parsed.port else ""
            safe_base = f"{parsed.scheme}://{host}{port}{parsed.path}"
            if parsed.query:
                safe_base += "?[REDACTED_QUERY]"
            return redact_secrets(safe_base)
    except Exception:
        pass
    return redact_secrets(raw)


def chmod_owner_only(path: str | Path) -> None:
    """Restrict file permissions to owner read/write (0600 on POSIX; safe no-op where unsupported)."""
    target = Path(path)
    if not target.exists():
        return
    try:
        if os.name != "nt":
            os.chmod(target, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def write_private_text(path: str | Path, content: str, *, encoding: str = "utf-8") -> Path:
    """Write text to ``path`` with 0600 permissions from creation on POSIX filesystems."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        fd = os.open(target, flags, 0o600)
        with os.fdopen(fd, "w", encoding=encoding) as handle:
            handle.write(content)
        chmod_owner_only(target)
    else:
        target.write_text(content, encoding=encoding)
    return target


def build_sanitized_subprocess_env(
    extra: Mapping[str, str] | None = None,
    *,
    extra_strip_keys: Iterable[str] = (),
) -> dict[str, str]:
    """Return a copy of ``os.environ`` with API keys, tokens, passwords, and cookie vars stripped."""
    strip_exact = _SENSITIVE_ENV_EXACT | {str(k).upper() for k in extra_strip_keys}
    sanitized: dict[str, str] = {}
    for key, value in os.environ.items():
        upper_key = key.upper()
        if upper_key in strip_exact or key in _SENSITIVE_ENV_EXACT:
            continue
        if any(marker in upper_key for marker in _SENSITIVE_ENV_SUBSTRINGS):
            continue
        sanitized[key] = value
    if extra:
        sanitized.update(extra)
    return sanitized


def sanitize_title_profanity(text: str | None) -> str:
    """Mask raw profanity in generated Short/Reel titles so platforms do not flag them 18+.

    Delegates cleanly to ``clipforge.utils.profanity.sanitize_text`` (single source of truth).
    """
    from clipforge.utils.profanity import sanitize_text

    return sanitize_text(text, enabled=True, mode="mask")
