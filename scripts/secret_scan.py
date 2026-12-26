"""Automated CI/local secret, credential-file, and sensitive-path scanner for ClipForge."""

from __future__ import annotations

import fnmatch
import re
import subprocess
import sys
from pathlib import Path

FORBIDDEN_FILE_PATTERNS: tuple[str, ...] = (
    ".env",
    ".env.*",
    "web/.env",
    "web/.env.*",
    "landing/.env",
    "landing/.env.*",
    "credentials.json",
    "credentials*.json",
    "client_secret*.json",
    "client_secrets*.json",
    "*service_account*.json",
    "token.json",
    "token*.json",
    "youtube_token.json",
    "cookies.txt",
    "*.cookies.txt",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "id_rsa*",
    "id_ed25519*",
    "temp/*",
    "*keys.txt",
    "reeeee/*",
)

ALLOWED_TEMPLATE_FILES: frozenset[str] = frozenset(
    {
        ".env.example",
        "web/.env.example",
        "landing/.env.example",
    }
)

SKIP_SUFFIXES: frozenset[str] = frozenset(
    {
        ".mp4",
        ".mkv",
        ".webm",
        ".wav",
        ".mp3",
        ".jpg",
        ".jpeg",
        ".png",
        ".gif",
        ".svg",
        ".ico",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".tflite",
    }
)

SKIP_DIR_PREFIXES: tuple[str, ...] = (
    ".git/",
    ".venv/",
    "venv/",
    "node_modules/",
    "web/node_modules/",
    "landing/node_modules/",
    "dist/",
    "web/dist/",
    "landing/dist/",
    "temp/",
    "__pycache__/",
)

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

ALLOW_MARKER = "secret-scan: allow"


def _mask_secret(raw: str) -> str:
    if len(raw) <= 8:
        return "***"
    return f"{raw[:4]}***{raw[-2:]}"


def _list_repo_files(root: Path) -> list[str]:
    try:
        out = subprocess.check_output(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
            cwd=root,
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return [
            line.strip().replace("\\", "/")
            for line in out.splitlines()
            if line.strip() and (root / line.strip()).is_file()
        ]
    except Exception:
        collected: list[str] = []
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if any(rel.startswith(prefix) for prefix in SKIP_DIR_PREFIXES):
                continue
            collected.append(rel)
        return sorted(collected)


def is_forbidden_tracked_path(rel_path: str) -> bool:
    """Return True if ``rel_path`` matches a credential/secret file that must stay untracked."""
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    if norm in ALLOWED_TEMPLATE_FILES:
        return False
    basename = Path(norm).name
    if norm == "reeeee" or norm.startswith("reeeee/"):
        return True
    for pattern in FORBIDDEN_FILE_PATTERNS:
        if fnmatch.fnmatch(norm, pattern) or fnmatch.fnmatch(basename, pattern):
            return True
    return False


def scan_repository(root: Path | None = None) -> list[str]:
    """Scan tracked repository files and return human-readable security violation descriptions."""
    repo_root = (root or Path.cwd()).resolve()
    violations: list[str] = []

    for rel in _list_repo_files(repo_root):
        if is_forbidden_tracked_path(rel):
            violations.append(f"Forbidden secret/artifact tracked in repo: {rel}")
            continue

        file_path = repo_root / rel
        if not file_path.is_file():
            continue
        if file_path.suffix.lower() in SKIP_SUFFIXES or Path(rel).name == "package-lock.json":
            continue

        try:
            text = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            violations.append(f"Unable to read {rel}: {exc}")
            continue

        for line_no, line in enumerate(text.splitlines(), 1):
            if ALLOW_MARKER in line:
                continue
            for rule_name, pattern in SECRET_RULES:
                for match in pattern.finditer(line):
                    snippet = _mask_secret(match.group(0))
                    violations.append(f"{rel}:{line_no} [{rule_name}] {snippet}")

    return violations


def main(argv: list[str] | None = None) -> int:
    root = Path(argv[0]) if argv else Path(__file__).resolve().parent.parent
    findings = scan_repository(root)
    if findings:
        print("ClipForge secret scan FAILED:", file=sys.stderr)
        for item in findings:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print("ClipForge secret scan passed: 0 leaked secrets or forbidden credential files found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
