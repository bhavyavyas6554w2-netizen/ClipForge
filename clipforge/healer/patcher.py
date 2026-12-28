"""Guardrailed search-and-replace patch validator and applier for ClipForge Fix."""

from __future__ import annotations

import difflib
import fnmatch
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping

from clipforge.security import ALLOW_MARKER, SECRET_RULES, ensure_within_dir

PROTECTED_EXACT_PATHS: frozenset[str] = frozenset(
    {
        "scripts/secret_scan.py",
        ".github/workflows/clipforge-fix.yml",
        "clipforge/security.py",
    }
)

PROTECTED_DIR_PREFIXES: tuple[str, ...] = (
    "reeeee/",
    "clipforge/healer/",
    ".git/",
)

PROTECTED_BASENAME_PATTERNS: tuple[str, ...] = (
    ".env",
    ".env.*",
    "*keys.txt",
    "credentials*",
    "token*",
    "youtube_token*",
    "cookies*",
    "*.cookies.txt",
)

ALLOWED_EXACT_FILES: frozenset[str] = frozenset(
    {
        "requirements.txt",
        "pyproject.toml",
        "config.json",
    }
)

ALLOWED_DIR_PREFIXES: tuple[str, ...] = (
    "clipforge/",
    "scripts/",
    "tests/",
)


class ProtectedPathError(ValueError):
    """Raised when an AI patch attempts to modify a protected or non-allowlisted path."""


class PatchValidationError(ValueError):
    """Raised when an AI search-and-replace patch is malformed, missing, or ambiguous."""


@dataclass(frozen=True)
class SearchReplaceEdit:
    """Single deterministic search-and-replace operation on one file."""

    path: str
    search: str
    replace: str


@dataclass(frozen=True)
class PatchResult:
    """Applied patch summary with exact diff metrics and in-memory backups."""

    diagnosis: str
    modified_files: list[str]
    files_changed: int
    changed_lines: int
    touches_workflows: bool
    per_file_stats: dict[str, dict[str, int]] = field(default_factory=dict)
    backups: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload.pop("backups", None)
        return payload


def normalize_repo_rel_path(raw_path: str) -> str:
    """Normalize a candidate repository-relative path without resolving symlinks."""
    raw = str(raw_path or "").replace("\x00", "").strip().replace("\\", "/")
    parts = [p for p in raw.split("/") if p and p != "."]
    return "/".join(parts)


def is_protected_path(rel_path: str) -> bool:
    """Return True if ``rel_path`` matches any hard-blocked secret, workflow, or healer path."""
    norm = normalize_repo_rel_path(rel_path)
    if not norm:
        return True
    lower = norm.lower()
    if lower in PROTECTED_EXACT_PATHS:
        return True
    if lower in {"reeeee", "clipforge/healer", ".git"}:
        return True
    if any(lower.startswith(prefix) for prefix in PROTECTED_DIR_PREFIXES):
        return True

    parts = [p for p in lower.split("/") if p]
    basename = parts[-1]
    if "reeeee" in parts or ".git" in parts:
        return True
    for pat in PROTECTED_BASENAME_PATTERNS:
        if fnmatch.fnmatch(basename, pat) or fnmatch.fnmatch(lower, pat):
            return True
    return False


def is_allowed_path(rel_path: str, *, allow_workflow_edits: bool = False) -> bool:
    """Return True if ``rel_path`` is inside the healer allowlist and NOT protected."""
    norm = normalize_repo_rel_path(rel_path)
    if is_protected_path(norm):
        return False
    lower = norm.lower()
    if lower in ALLOWED_EXACT_FILES:
        return True
    if any(lower.startswith(prefix) for prefix in ALLOWED_DIR_PREFIXES):
        return True
    if allow_workflow_edits and lower.startswith(".github/workflows/") and lower.endswith((".yml", ".yaml")):
        return True
    return False


def validate_patch_path(
    raw_path: str,
    repo_root: Path,
    *,
    allow_workflow_edits: bool = False,
) -> tuple[str, Path]:
    """Validate path safety, canonicalize symlinks/dots, and enforce blocklist + allowlist."""
    raw_clean = str(raw_path or "").replace("\x00", "").strip().replace("\\", "/")
    if not raw_clean or raw_clean.startswith("/") or (len(raw_clean) >= 2 and raw_clean[1] == ":"):
        raise ProtectedPathError(f"Absolute or empty path rejected: '{raw_path}'")
    raw_segments = raw_clean.split("/")
    if ".." in raw_segments or "." in raw_segments or "" in raw_segments:
        raise ProtectedPathError(f"Non-canonical or traversal path rejected: '{raw_path}'")

    norm = normalize_repo_rel_path(raw_clean)
    root = Path(repo_root).resolve(strict=False)

    # Reject symlinks at EVERY intermediate directory component as well as the leaf.
    cursor = root
    for seg in norm.split("/"):
        cursor = cursor / seg
        if cursor.is_symlink():
            raise ProtectedPathError(f"Symlink component is blocked: '{norm}'")

    resolved = ensure_within_dir(root / norm, root)
    canonical_rel = resolved.relative_to(root).as_posix()

    if is_protected_path(canonical_rel):
        raise ProtectedPathError(f"Modification of protected path is hard-blocked: '{canonical_rel}'")
    if not is_allowed_path(canonical_rel, allow_workflow_edits=allow_workflow_edits):
        raise ProtectedPathError(f"Path '{canonical_rel}' is outside the allowed healer directories.")
    if resolved.is_symlink():
        raise ProtectedPathError(f"Symlink target modification is blocked: '{canonical_rel}'")
    return canonical_rel, resolved


def parse_patch_payload(payload: Mapping[str, Any]) -> tuple[str, list[SearchReplaceEdit]]:
    """Parse and validate the JSON search-and-replace schema returned by UniversalLLMClient."""
    if not isinstance(payload, Mapping):
        raise PatchValidationError("Patch payload must be a JSON object.")
    diagnosis = str(payload.get("diagnosis") or "").strip() or "Automated code fix"
    raw_edits = payload.get("edits")
    if not isinstance(raw_edits, list) or not raw_edits:
        raise PatchValidationError("Patch JSON must contain a non-empty 'edits' array.")

    edits: list[SearchReplaceEdit] = []
    for idx, item in enumerate(raw_edits):
        if not isinstance(item, Mapping):
            raise PatchValidationError(f"Edit #{idx + 1} must be an object.")
        path = str(item.get("path") or "").strip()
        search = item.get("search")
        replace = item.get("replace")
        if not path:
            raise PatchValidationError(f"Edit #{idx + 1} is missing 'path'.")
        if not isinstance(search, str) or not search:
            raise PatchValidationError(f"Edit #{idx + 1} must have a non-empty string 'search'.")
        if not isinstance(replace, str):
            raise PatchValidationError(f"Edit #{idx + 1} must have a string 'replace'.")
        edits.append(SearchReplaceEdit(path=path, search=search, replace=replace))
    return diagnosis, edits


def _count_diff_lines(before: str, after: str) -> tuple[int, int]:
    """Return (added_lines, removed_lines) from unified_diff."""
    diff = difflib.unified_diff(
        before.splitlines(),
        after.splitlines(),
        lineterm="",
        n=0,
    )
    added = 0
    removed = 0
    for line in diff:
        if line.startswith(("+++", "---", "@@")):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return added, removed


def _scan_text_for_secrets(rel_path: str, content: str) -> None:
    for line_no, line in enumerate(content.splitlines(), 1):
        if ALLOW_MARKER in line:
            continue
        for rule_name, pattern in SECRET_RULES:
            if pattern.search(line):
                raise PatchValidationError(
                    f"Proposed edit to {rel_path}:{line_no} triggered secret rule [{rule_name}]; rejected."
                )


def apply_search_replace_patch(
    repo_root: Path,
    payload: Mapping[str, Any],
    *,
    allow_workflow_edits: bool = False,
) -> PatchResult:
    """Atomically validate and apply structured search-and-replace edits to ``repo_root``."""
    diagnosis, edits = parse_patch_payload(payload)
    root = Path(repo_root).resolve()

    resolved_targets: dict[str, Path] = {}
    originals: dict[str, str] = {}
    working: dict[str, str] = {}

    # Phase 1: Validate every edit in memory before modifying any file on disk.
    for edit in edits:
        norm, target = validate_patch_path(
            edit.path,
            root,
            allow_workflow_edits=allow_workflow_edits,
        )
        if norm not in working:
            if not target.is_file():
                raise PatchValidationError(f"Target file does not exist: '{norm}'")
            original_text = target.read_text(encoding="utf-8")
            resolved_targets[norm] = target
            originals[norm] = original_text
            working[norm] = original_text

        current_text = working[norm]
        occurrences = current_text.count(edit.search)
        if occurrences == 0:
            raise PatchValidationError(f"Search block not found in '{norm}'.")
        if occurrences > 1:
            raise PatchValidationError(
                f"Ambiguous search block in '{norm}' (matched {occurrences} times)."
            )
        working[norm] = current_text.replace(edit.search, edit.replace, 1)

    modified_files: list[str] = []
    per_file_stats: dict[str, dict[str, int]] = {}
    total_changed_lines = 0

    for norm, new_text in working.items():
        old_text = originals[norm]
        if new_text == old_text:
            continue
        _scan_text_for_secrets(norm, new_text)
        added, removed = _count_diff_lines(old_text, new_text)
        changed = added + removed
        total_changed_lines += changed
        modified_files.append(norm)
        per_file_stats[norm] = {
            "added": added,
            "removed": removed,
            "changed_lines": changed,
        }

    if not modified_files:
        raise PatchValidationError("Patch produced zero effective file changes.")

    # Phase 2: Commit validated changes to disk.
    for norm in modified_files:
        resolved_targets[norm].write_text(working[norm], encoding="utf-8")

    touches_workflows = any(p.startswith(".github/workflows/") for p in modified_files)
    return PatchResult(
        diagnosis=diagnosis,
        modified_files=modified_files,
        files_changed=len(modified_files),
        changed_lines=total_changed_lines,
        touches_workflows=touches_workflows,
        per_file_stats=per_file_stats,
        backups={norm: originals[norm] for norm in modified_files},
    )


def revert_patch(repo_root: Path, patch_result: PatchResult | None) -> None:
    """Restore original file contents from ``patch_result.backups``."""
    if patch_result is None or not patch_result.backups:
        return
    root = Path(repo_root).resolve()
    for rel_path, original_text in patch_result.backups.items():
        target = ensure_within_dir(root / rel_path, root)
        target.write_text(original_text, encoding="utf-8")
