"""Automated CI/local secret, credential-file, and sensitive-path scanner for ClipForge."""

from __future__ import annotations

import fnmatch
import re
import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from clipforge.security import ALLOW_MARKER, SECRET_RULES  # noqa: E402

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

        finding_records: list[tuple[int, int, int]] = []
        for line_no, line in enumerate(text.splitlines(), 1):
            if ALLOW_MARKER in line:
                continue
            for rule_idx, (_rule_name, pattern) in enumerate(SECRET_RULES):
                hits = sum(1 for _ in pattern.finditer(line))
                if hits > 0:
                    finding_records.append((int(line_no), int(rule_idx), int(hits)))

        for rec_line, rec_rule_idx, rec_hits in finding_records:
            rule_label = SECRET_RULES[rec_rule_idx][0]
            violations.append(f"{rel}:{rec_line} [{rule_label}] <redacted count={rec_hits}>")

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
