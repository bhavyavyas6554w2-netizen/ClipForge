"""Persistent healer incident memory, repo activity timeline, and verified playbook engine."""

from __future__ import annotations

import difflib
import json
import logging
import os
import re
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from clipforge.config import AppConfig, load_config
from clipforge.healer.log_parser import scrub_log_text
from clipforge.security import ensure_within_dir
from clipforge.storage.gdrive import GoogleDriveClient
from clipforge.storage.state_store import DriveStateStore

logger = logging.getLogger(__name__)

HEALER_MEMORY_ROOT_FOLDER = "healer_memory"
INCIDENTS_SUBFOLDER = "incidents"
PLAYBOOKS_SUBFOLDER = "playbooks"
ACTIVITY_LOG_FILENAME = "activity_log.jsonl"
INCIDENT_HISTORY_FILENAME = "history.json"
INCIDENT_CONTEXT_FILENAME = "last_context.txt"
SEEDED_CATALOG_INDEX_FILENAME = "seeded_catalog_index.json"
MAX_ACTIVITY_LOG_ENTRIES = 150
DEFAULT_PROMPT_ACTIVITY_LIMIT = 25

VALID_INCIDENT_OUTCOMES: frozenset[str] = frozenset(
    {
        "playbook_applied",
        "ai_fixed",
        "verification_failed",
        "skipped_transient",
        "unfixed",
    }
)

_SAFE_SIG_RE = re.compile(r"[^A-Za-z0-9_.-]+")
_JSON_SECRET_KV_RE = re.compile(
    r'(?i)(["\']?(?:access_token|refresh_token|id_token|client_secret|app_password|password|'
    r'cookie|cookies|private_key|private_key_id|token|api_key|secret)["\']?\s*[:=]\s*)(["\'])([^\2\r\n]{4,}?)\2'
)
_QUOTED_SET_COOKIE_RE = re.compile(r"(?i)\b(Set-Cookie|Cookie)\s*[:=]\s*([^\r\n;]+(?:;[^\r\n]*)?)")
_SENSITIVE_MAPPING_KEY_RE = re.compile(
    r"(?i)^(?:access_token|refresh_token|id_token|client_secret|app_password|password|"
    r"cookie|cookies|private_key|private_key_id|token|api_key|secret|authorization|x-api-key)$"
)


def sanitize_error_signature(signature: str) -> str:
    """Normalize an error signature into a safe single path segment."""
    cleaned = _SAFE_SIG_RE.sub("_", str(signature or "").strip()).strip("._-")
    return cleaned[:64] or "unknown_signature"


def redact_memory_text(text: str | None, *, extra_secrets: Iterable[str | None] = ()) -> str:
    """Strictly redact tokens, OAuth fields, cookies, and API keys from healer memory."""
    if not text:
        return ""
    scrubbed = scrub_log_text(text, extra_secrets=extra_secrets)
    scrubbed = _JSON_SECRET_KV_RE.sub(r"\1\2[REDACTED]\2", scrubbed)
    scrubbed = _QUOTED_SET_COOKIE_RE.sub(r"\1: [REDACTED]", scrubbed)
    return scrubbed


def redact_memory_value(value: Any, *, extra_secrets: Iterable[str | None] = ()) -> Any:
    """Recursively redact secrets inside nested JSON-compatible structures."""
    if isinstance(value, str):
        return redact_memory_text(value, extra_secrets=extra_secrets)
    if isinstance(value, Mapping):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if _SENSITIVE_MAPPING_KEY_RE.match(key_str) and isinstance(v, str) and v.strip():
                sanitized[key_str] = "[REDACTED]"
            else:
                sanitized[key_str] = redact_memory_value(v, extra_secrets=extra_secrets)
        return sanitized
    if isinstance(value, (list, tuple)):
        return [redact_memory_value(item, extra_secrets=extra_secrets) for item in value]
    return value


def _utc_now_iso(now: datetime | None = None) -> str:
    ref = now.astimezone(timezone.utc) if now else datetime.now(timezone.utc)
    return ref.isoformat()


def _parse_jsonl_entries(raw_text: str | None) -> list[dict[str, Any]]:
    if not raw_text:
        return []
    entries: list[dict[str, Any]] = []
    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            entries.append(parsed)
    return entries


def _serialize_jsonl_entries(entries: Sequence[Mapping[str, Any]]) -> str:
    if not entries:
        return ""
    return "\n".join(json.dumps(dict(item), ensure_ascii=False) for item in entries) + "\n"


def _default_git_commit_sha(repo_root: Path | None = None) -> str:
    env_sha = str(os.getenv("GITHUB_SHA", "") or "").strip()
    if env_sha:
        return env_sha
    root = (repo_root or Path.cwd()).resolve()
    head_file = root / ".git" / "HEAD"
    try:
        if head_file.is_file():
            head = head_file.read_text(encoding="utf-8", errors="ignore").strip()
            if head.startswith("ref: "):
                ref_path = root / ".git" / head[5:].strip()
                if ref_path.is_file():
                    return ref_path.read_text(encoding="utf-8", errors="ignore").strip()
            elif re.fullmatch(r"[0-9a-fA-F]{7,40}", head):
                return head
    except OSError:
        pass
    return ""


def build_unified_diff_from_backups(
    repo_root: Path,
    backups: Mapping[str, str],
) -> str:
    """Create a redacted unified diff from PatchResult in-memory backups and current disk files."""
    diff_chunks: list[str] = []
    root = Path(repo_root).resolve()
    for rel_path, before_text in backups.items():
        safe_target = ensure_within_dir(root / rel_path, root)
        after_text = (
            safe_target.read_text(encoding="utf-8", errors="replace")
            if safe_target.is_file()
            else ""
        )
        lines = list(
            difflib.unified_diff(
                before_text.splitlines(keepends=True),
                after_text.splitlines(keepends=True),
                fromfile=f"a/{rel_path}",
                tofile=f"b/{rel_path}",
                n=3,
            )
        )
        if lines:
            diff_chunks.append("".join(lines))
    return redact_memory_text("\n".join(diff_chunks).strip())


def extract_search_replace_edits_from_playbook(
    playbook: Mapping[str, Any],
) -> list[dict[str, str]]:
    """Extract deterministic search-and-replace edits from a verified playbook payload."""
    # Prefer structured search_replace_edits when present.
    raw_edits = playbook.get("search_replace_edits")
    if isinstance(raw_edits, list):
        parsed: list[dict[str, str]] = []
        for item in raw_edits:
            if not isinstance(item, Mapping):
                continue
            path = str(item.get("path") or "").strip()
            search = item.get("search")
            replace = item.get("replace")
            if path and isinstance(search, str) and isinstance(replace, str) and search:
                parsed.append({"path": path, "search": search, "replace": replace})
        if parsed:
            return parsed

    patch_diff = playbook.get("patch_diff")
    if not isinstance(patch_diff, str) or not patch_diff.strip():
        return []

    stripped = patch_diff.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            loaded = json.loads(stripped)
            candidates = loaded.get("edits") if isinstance(loaded, Mapping) else loaded
            if isinstance(candidates, list):
                parsed = []
                for item in candidates:
                    if not isinstance(item, Mapping):
                        continue
                    path = str(item.get("path") or "").strip()
                    search = item.get("search")
                    replace = item.get("replace")
                    if path and isinstance(search, str) and isinstance(replace, str) and search:
                        parsed.append({"path": path, "search": search, "replace": replace})
                if parsed:
                    return parsed
        except json.JSONDecodeError:
            pass

    # Fallback: parse single- or multi-hunk unified diff into deterministic search/replace edits.
    edits_from_diff: list[dict[str, str]] = []
    cur_path: str | None = None
    in_hunk = False
    search_lines: list[str] = []
    replace_lines: list[str] = []

    def _flush_hunk() -> None:
        nonlocal search_lines, replace_lines, in_hunk
        if cur_path and (search_lines or replace_lines):
            search_str = "\n".join(search_lines)
            replace_str = "\n".join(replace_lines)
            if search_str:
                edits_from_diff.append(
                    {"path": cur_path, "search": search_str, "replace": replace_str}
                )
        search_lines = []
        replace_lines = []
        in_hunk = False

    for line in stripped.splitlines():
        if line.startswith("+++ "):
            _flush_hunk()
            raw_target = line[4:].split("\t", 1)[0].strip()
            if raw_target.startswith("b/"):
                raw_target = raw_target[2:]
            cur_path = raw_target if raw_target and raw_target != "/dev/null" else None
            continue
        if line.startswith("--- "):
            continue
        if line.startswith("@@ "):
            _flush_hunk()
            in_hunk = True
            continue
        if not in_hunk or cur_path is None:
            continue
        if line.startswith("\\ "):
            continue
        if line.startswith("-"):
            search_lines.append(line[1:])
        elif line.startswith("+"):
            replace_lines.append(line[1:])
        elif line.startswith(" "):
            search_lines.append(line[1:])
            replace_lines.append(line[1:])
    _flush_hunk()
    return edits_from_diff


def format_activity_timeline_for_prompt(
    entries: Sequence[Mapping[str, Any]],
    *,
    max_entries: int = DEFAULT_PROMPT_ACTIVITY_LIMIT,
) -> str:
    """Format recent repo activity timeline entries cleanly for AI context."""
    recent = list(entries)[-max(1, int(max_entries)) :]
    if not recent:
        return "No recent repository activity recorded."
    lines: list[str] = []
    for item in recent:
        ts = str(item.get("timestamp") or "?")[:19]
        wf = str(item.get("workflow") or item.get("event_type") or "unknown")
        status = str(item.get("status") or "unknown")
        sha = str(item.get("commit_sha") or "")[:10]
        run_id = str(item.get("run_id") or "")
        sig = str(item.get("error_signature") or "")
        summary = str(item.get("summary") or "").strip()
        meta_bits = [bit for bit in (f"run={run_id}" if run_id else "", f"sha={sha}" if sha else "", f"sig={sig}" if sig else "") if bit]
        meta = f" [{', '.join(meta_bits)}]" if meta_bits else ""
        lines.append(f"- {ts} | {wf} | {status}{meta}: {summary}")
    return "\n".join(lines)


_DEFAULT_SIG_LOCK = threading.Lock()
_MEMORY_LOCKS: dict[Path, threading.RLock] = {}


def _get_memory_lock(root: Path) -> threading.RLock:
    resolved = root.resolve()
    with _DEFAULT_SIG_LOCK:
        lock = _MEMORY_LOCKS.get(resolved)
        if lock is None:
            lock = threading.RLock()
            _MEMORY_LOCKS[resolved] = lock
        return lock


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.stem}_",
        suffix=".tmp",
        dir=str(path.parent),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value) if value is not None else default
    except (TypeError, ValueError):
        return default


class HealerMemoryStore:
    """Drive `_clipforge_state/healer_memory/` store with gitignored local `temp/healer_memory/` fallback."""

    def __init__(
        self,
        *,
        drive_state_store: DriveStateStore | None = None,
        local_root: Path | None = None,
        max_activity_entries: int = MAX_ACTIVITY_LOG_ENTRIES,
        extra_secrets: Sequence[str | None] = (),
    ) -> None:
        self.drive_state_store = drive_state_store
        self.local_root = Path(local_root or Path("temp") / HEALER_MEMORY_ROOT_FOLDER).resolve()
        self._lock = _get_memory_lock(self.local_root)
        self.max_activity_entries = max(1, int(max_activity_entries))
        self.extra_secrets = tuple(s for s in extra_secrets if s)

    def _scrub(self, value: Any) -> Any:
        return redact_memory_value(value, extra_secrets=self.extra_secrets)

    def _local_path(self, *parts: str) -> Path:
        candidate = self.local_root.joinpath(*parts)
        return ensure_within_dir(candidate, self.local_root)

    def _pull_drive_text(self, filename: str, *, subfolders: tuple[str, ...]) -> str | None:
        if self.drive_state_store is None:
            return None
        try:
            return self.drive_state_store.pull_text(filename, subfolders=subfolders)
        except Exception as exc:
            logger.debug(
                "Drive healer_memory read fallback (%s/%s): %s",
                "/".join(subfolders),
                filename,
                redact_memory_text(str(exc), extra_secrets=self.extra_secrets),
            )
            return None

    def _push_drive_text(
        self,
        filename: str,
        text: str,
        *,
        subfolders: tuple[str, ...],
        mimetype: str = "text/plain",
    ) -> bool:
        if self.drive_state_store is None:
            return False
        try:
            self.drive_state_store.push_text(
                filename,
                text,
                mimetype=mimetype,
                subfolders=subfolders,
            )
            return True
        except Exception as exc:
            logger.debug(
                "Drive healer_memory write fallback (%s/%s): %s",
                "/".join(subfolders),
                filename,
                redact_memory_text(str(exc), extra_secrets=self.extra_secrets),
            )
            return False

    def _pull_drive_json(self, filename: str, *, subfolders: tuple[str, ...]) -> Any | None:
        if self.drive_state_store is None:
            return None
        try:
            return self.drive_state_store.pull_json(filename, subfolders=subfolders)
        except Exception as exc:
            logger.debug(
                "Drive healer_memory JSON read fallback (%s/%s): %s",
                "/".join(subfolders),
                filename,
                redact_memory_text(str(exc), extra_secrets=self.extra_secrets),
            )
            return None

    def _push_drive_json(self, filename: str, payload: Any, *, subfolders: tuple[str, ...]) -> bool:
        if self.drive_state_store is None:
            return False
        try:
            self.drive_state_store.push_json(filename, payload, subfolders=subfolders)
            return True
        except Exception as exc:
            logger.debug(
                "Drive healer_memory JSON write fallback (%s/%s): %s",
                "/".join(subfolders),
                filename,
                redact_memory_text(str(exc), extra_secrets=self.extra_secrets),
            )
            return False

    def load_activity_log(self, *, limit: int | None = None) -> list[dict[str, Any]]:
        """Load rolling activity timeline entries from Drive or local fallback."""
        with self._lock:
            remote_raw = self._pull_drive_text(
                ACTIVITY_LOG_FILENAME,
                subfolders=(HEALER_MEMORY_ROOT_FOLDER,),
            )
            local_path = self._local_path(ACTIVITY_LOG_FILENAME)
            local_raw = (
                local_path.read_text(encoding="utf-8", errors="replace")
                if local_path.is_file()
                else None
            )
            raw = remote_raw if remote_raw is not None else local_raw
            entries = _parse_jsonl_entries(raw)
            if remote_raw is not None:
                _atomic_write_text(local_path, _serialize_jsonl_entries(entries[-self.max_activity_entries :]))
            if limit is not None and limit > 0:
                return entries[-limit:]
            return entries

    def append_activity(
        self,
        *,
        event_type: str,
        workflow: str,
        status: str,
        summary: str,
        run_id: str | int = "",
        commit_sha: str = "",
        error_signature: str = "",
        details: Mapping[str, Any] | None = None,
        timestamp: datetime | None = None,
    ) -> dict[str, Any]:
        """Append a strictly redacted entry to `activity_log.jsonl` (capped at 150 entries)."""
        entry = self._scrub(
            {
                "timestamp": _utc_now_iso(timestamp),
                "event_type": str(event_type or "pipeline"),
                "workflow": str(workflow or event_type or "unknown"),
                "run_id": str(run_id or os.getenv("GITHUB_RUN_ID", "") or ""),
                "commit_sha": str(commit_sha or ""),
                "status": str(status or "unknown"),
                "summary": str(summary or ""),
                "error_signature": sanitize_error_signature(error_signature) if error_signature else "",
                "details": dict(details) if isinstance(details, Mapping) else {},
            }
        )
        with self._lock:
            existing = self.load_activity_log()
            existing.append(entry)
            trimmed = existing[-self.max_activity_entries :]
            serialized = _serialize_jsonl_entries(trimmed)

            local_path = self._local_path(ACTIVITY_LOG_FILENAME)
            _atomic_write_text(local_path, serialized)
            self._push_drive_text(
                ACTIVITY_LOG_FILENAME,
                serialized,
                subfolders=(HEALER_MEMORY_ROOT_FOLDER,),
                mimetype="application/x-ndjson",
            )
            return entry

    def load_incident_history(self, error_signature: str) -> list[dict[str, Any]]:
        """Load chronological incident occurrences for `<error_signature>`."""
        sig = sanitize_error_signature(error_signature)
        with self._lock:
            remote = self._pull_drive_json(
                INCIDENT_HISTORY_FILENAME,
                subfolders=(HEALER_MEMORY_ROOT_FOLDER, INCIDENTS_SUBFOLDER, sig),
            )
            local_path = self._local_path(INCIDENTS_SUBFOLDER, sig, INCIDENT_HISTORY_FILENAME)
            local_data: Any = None
            if local_path.is_file():
                try:
                    local_data = json.loads(local_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    local_data = None
            payload = remote if isinstance(remote, list) else local_data
            if not isinstance(payload, list):
                return []
            cleaned = [dict(item) for item in payload if isinstance(item, Mapping)]
            if remote is not None:
                _atomic_write_text(local_path, json.dumps(cleaned, indent=2, ensure_ascii=False) + "\n")
            return cleaned

    def record_incident_occurrence(
        self,
        *,
        error_signature: str,
        run_id: str | int,
        workflow: str,
        commit_sha: str,
        diagnosis: str,
        attempted_fix_summary: str,
        modified_files: Sequence[str],
        outcome: str,
        failure_reason: str = "",
        timestamp: datetime | None = None,
    ) -> dict[str, Any]:
        """Append a chronological entry to `incidents/<error_signature>/history.json`."""
        sig = sanitize_error_signature(error_signature)
        norm_outcome = outcome if outcome in VALID_INCIDENT_OUTCOMES else "unfixed"
        entry = self._scrub(
            {
                "timestamp": _utc_now_iso(timestamp),
                "run_id": str(run_id or ""),
                "workflow": str(workflow or "unknown"),
                "commit_sha": str(commit_sha or ""),
                "diagnosis": str(diagnosis or ""),
                "attempted_fix_summary": str(attempted_fix_summary or ""),
                "modified_files": [str(f) for f in modified_files],
                "outcome": norm_outcome,
                "failure_reason": str(failure_reason or ""),
            }
        )
        with self._lock:
            history = self.load_incident_history(sig)
            history.append(entry)
            history = history[-100:]

            local_path = self._local_path(INCIDENTS_SUBFOLDER, sig, INCIDENT_HISTORY_FILENAME)
            _atomic_write_text(local_path, json.dumps(history, indent=2, ensure_ascii=False) + "\n")
            self._push_drive_json(
                INCIDENT_HISTORY_FILENAME,
                history,
                subfolders=(HEALER_MEMORY_ROOT_FOLDER, INCIDENTS_SUBFOLDER, sig),
            )
            return entry

    def write_last_context(
        self,
        *,
        error_signature: str,
        traceback_excerpt: str,
        activity_entries: Sequence[Mapping[str, Any]] | None = None,
    ) -> str:
        """Write redacted traceback + repo activity snapshot to `incidents/<sig>/last_context.txt`."""
        sig = sanitize_error_signature(error_signature)
        safe_trace = redact_memory_text(traceback_excerpt, extra_secrets=self.extra_secrets)
        with self._lock:
            timeline = format_activity_timeline_for_prompt(
                activity_entries if activity_entries is not None else self.load_activity_log(limit=DEFAULT_PROMPT_ACTIVITY_LIMIT)
            )
            content = self._scrub(
                "\n".join(
                    [
                        f"=== Latest Redacted Failure Context ({sig}) ===",
                        safe_trace.strip(),
                        "",
                        "=== Recent Repo Activity Snapshot ===",
                        timeline,
                        "",
                    ]
                )
            )
            local_path = self._local_path(INCIDENTS_SUBFOLDER, sig, INCIDENT_CONTEXT_FILENAME)
            _atomic_write_text(local_path, content)
            self._push_drive_text(
                INCIDENT_CONTEXT_FILENAME,
                content,
                subfolders=(HEALER_MEMORY_ROOT_FOLDER, INCIDENTS_SUBFOLDER, sig),
                mimetype="text/plain",
            )
            return content

    def load_playbook(self, error_signature: str) -> dict[str, Any] | None:
        """Load verified reusable playbook `playbooks/<error_signature>.json` if it exists."""
        sig = sanitize_error_signature(error_signature)
        filename = f"{sig}.json"
        with self._lock:
            remote = self._pull_drive_json(
                filename,
                subfolders=(HEALER_MEMORY_ROOT_FOLDER, PLAYBOOKS_SUBFOLDER),
            )
            local_path = self._local_path(PLAYBOOKS_SUBFOLDER, filename)
            local_data: Any = None
            if local_path.is_file():
                try:
                    local_data = json.loads(local_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    local_data = None
            payload = remote if isinstance(remote, Mapping) else local_data
            if not isinstance(payload, Mapping):
                return None
            clean = dict(payload)
            if remote is not None:
                _atomic_write_text(local_path, json.dumps(clean, indent=2, ensure_ascii=False) + "\n")
            return clean

    def save_verified_playbook(
        self,
        *,
        error_signature: str,
        category: str,
        title: str,
        root_cause: str,
        solution_type: str,
        target_files: Sequence[str],
        patch_diff: str,
        fix_instructions: str,
        verified_commit_sha: str,
        verified_tests: Sequence[str] = (),
        search_replace_edits: Sequence[Mapping[str, str]] = (),
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Persist or update a verified playbook JSON (call ONLY after verification passes)."""
        sig = sanitize_error_signature(error_signature)
        with self._lock:
            existing = self.load_playbook(sig)
            ts = _utc_now_iso(now)
            prev_count = max(0, _safe_int(existing.get("success_count"), 0)) if existing else 0
            created_at = (
                str(existing.get("created_at") or ts)
                if existing and isinstance(existing.get("created_at"), str)
                else ts
            )

            payload: dict[str, Any] = self._scrub(
                {
                    "error_signature": sig,
                    "category": str(category or "code_bug"),
                    "title": str(title or f"Verified fix for {sig}")[:120],
                    "root_cause": str(root_cause or ""),
                    "solution_type": str(solution_type or "code_patch"),
                    "target_files": [str(f) for f in target_files],
                    "patch_diff": str(patch_diff or ""),
                    "fix_instructions": str(fix_instructions or ""),
                    "verified_commit_sha": str(verified_commit_sha or ""),
                    "verified_tests": [str(t) for t in verified_tests] or ["tests/"],
                    "success_count": max(1, prev_count + 1 if existing else 1),
                    "created_at": created_at,
                    "last_verified_at": ts,
                }
            )
            if search_replace_edits:
                payload["search_replace_edits"] = self._scrub(
                    [
                        {
                            "path": str(e.get("path") or ""),
                            "search": str(e.get("search") or ""),
                            "replace": str(e.get("replace") or ""),
                        }
                        for e in search_replace_edits
                        if isinstance(e, Mapping)
                    ]
                )

            filename = f"{sig}.json"
            local_path = self._local_path(PLAYBOOKS_SUBFOLDER, filename)
            _atomic_write_text(local_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
            self._push_drive_json(
                filename,
                payload,
                subfolders=(HEALER_MEMORY_ROOT_FOLDER, PLAYBOOKS_SUBFOLDER),
            )
            return payload

    def record_playbook_reuse(
        self,
        error_signature: str,
        *,
        verified_commit_sha: str = "",
        now: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Increment `success_count` and refresh `last_verified_at` after verified playbook reuse."""
        sig = sanitize_error_signature(error_signature)
        with self._lock:
            existing = self.load_playbook(sig)
            if not existing:
                return None
            ts = _utc_now_iso(now)
            updated = dict(existing)
            updated["success_count"] = max(0, _safe_int(updated.get("success_count"), 0)) + 1
            updated["last_verified_at"] = ts
            if verified_commit_sha:
                updated["verified_commit_sha"] = self._scrub(str(verified_commit_sha))

            filename = f"{sig}.json"
            local_path = self._local_path(PLAYBOOKS_SUBFOLDER, filename)
            _atomic_write_text(local_path, json.dumps(updated, indent=2, ensure_ascii=False) + "\n")
            self._push_drive_json(
                filename,
                updated,
                subfolders=(HEALER_MEMORY_ROOT_FOLDER, PLAYBOOKS_SUBFOLDER),
            )
            return updated

    def sync_seeded_catalog_index(self, *, now: datetime | None = None) -> dict[str, Any]:
        """Write/update `healer_memory/seeded_catalog_index.json` without modifying learned playbooks."""
        from clipforge.healer.seeded_playbooks import build_seeded_catalog_index

        with self._lock:
            index_payload = build_seeded_catalog_index()
            index_payload["updated_at"] = _utc_now_iso(now)
            clean_payload = self._scrub(index_payload)

            local_path = self._local_path(SEEDED_CATALOG_INDEX_FILENAME)
            _atomic_write_text(local_path, json.dumps(clean_payload, indent=2, ensure_ascii=False) + "\n")
            self._push_drive_json(
                SEEDED_CATALOG_INDEX_FILENAME,
                clean_payload,
                subfolders=(HEALER_MEMORY_ROOT_FOLDER,),
            )
            return clean_payload


def build_healer_memory_store(
    cfg: AppConfig | None = None,
    *,
    repo_root: Path | None = None,
    drive_state_store: DriveStateStore | None = None,
    extra_secrets: Sequence[str | None] = (),
) -> HealerMemoryStore:
    """Construct a HealerMemoryStore backed by Drive when credentials exist, plus local fallback."""
    root = (repo_root or Path.cwd()).resolve()
    local_dir = root / "temp" / HEALER_MEMORY_ROOT_FOLDER
    resolved_store = drive_state_store
    if resolved_store is None and cfg is not None:
        try:
            if cfg.drive.credentials_file.is_file() or cfg.drive.token_file.is_file():
                client = GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False)
                resolved_store = DriveStateStore(client, state_folder_name=cfg.drive.state_folder_name)
        except Exception as exc:
            logger.debug(
                "HealerMemoryStore continuing in local fallback mode (Drive unavailable): %s",
                redact_memory_text(str(exc), extra_secrets=extra_secrets),
            )
    return HealerMemoryStore(
        drive_state_store=resolved_store,
        local_root=local_dir,
        extra_secrets=extra_secrets,
    )


def record_repo_activity(
    *,
    event_type: str,
    workflow: str,
    status: str,
    summary: str,
    run_id: str | int = "",
    commit_sha: str = "",
    error_signature: str = "",
    details: Mapping[str, Any] | None = None,
    cfg: AppConfig | None = None,
    config_path: Path | None = None,
    repo_root: Path | None = None,
    drive_state_store: DriveStateStore | None = None,
    memory_store: HealerMemoryStore | None = None,
    timestamp: datetime | None = None,
) -> dict[str, Any] | None:
    """Fail-safe helper to append an event to `healer_memory/activity_log.jsonl`.

    Never raises or delays callers if Drive credentials are absent or network fails.
    """
    try:
        root = (repo_root or Path.cwd()).resolve()
        eff_cfg = cfg
        if eff_cfg is None and memory_store is None and drive_state_store is None:
            try:
                eff_cfg = load_config(config_path) if config_path else load_config()
            except Exception:
                eff_cfg = None
        store = memory_store or build_healer_memory_store(
            eff_cfg,
            repo_root=root,
            drive_state_store=drive_state_store,
        )
        eff_sha = str(commit_sha or _default_git_commit_sha(root) or "")
        return store.append_activity(
            event_type=event_type,
            workflow=workflow,
            status=status,
            summary=summary,
            run_id=run_id,
            commit_sha=eff_sha,
            error_signature=error_signature,
            details=details,
            timestamp=timestamp,
        )
    except Exception as exc:
        logger.debug("record_repo_activity failed safely: %s", redact_memory_text(str(exc)))
        return None
