"""Self-healing AI bug-fixer orchestration, verification gate, loop lock, and rollout modes."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import requests

from clipforge.ai.client import LLMError, UniversalLLMClient
from clipforge.config import AppConfig, HealerConfig
from clipforge.healer.classifier import (
    AUTH_OR_CONFIG_ERROR,
    HUMAN_ACTION_REQUIRED,
    TRANSIENT_INFRA,
    FailureClassification,
    build_classification_corpus,
    classify_failure,
)
from clipforge.healer.log_parser import (
    GITHUB_API_BASE,
    ParsedFailureLog,
    fetch_failed_run_logs,
    scrub_log_text,
    validate_repo_slug,
)
from clipforge.healer.memory import (
    DEFAULT_PROMPT_ACTIVITY_LIMIT,
    HealerMemoryStore,
    build_healer_memory_store,
    build_unified_diff_from_backups,
    extract_search_replace_edits_from_playbook,
    format_activity_timeline_for_prompt,
)
from clipforge.healer.patcher import (
    PatchResult,
    PatchValidationError,
    ProtectedPathError,
    apply_search_replace_patch,
    is_allowed_path,
    is_protected_path,
    revert_patch,
)
from clipforge.healer.seeded_playbooks import SeededPlaybook, match_seeded_ai_playbook
from clipforge.scheduler.alerts import GmailAlertResult, parse_iso_datetime, send_gmail_alert
from clipforge.security import build_sanitized_subprocess_env, ensure_within_dir, redact_secrets, validate_http_url
from clipforge.storage.gdrive import GoogleDriveClient
from clipforge.storage.state_store import DriveStateStore

logger = logging.getLogger(__name__)

SUPPORTED_HEALER_MODES = frozenset({"hybrid", "auto_push", "pr", "dry_run"})
DEFAULT_HEALER_LLM_TIMEOUT_SECONDS = 45
_COMMIT_SIG_RE = re.compile(r"Healer-Signature:\s*([0-9a-fA-F]{8,64})")
_COMMIT_RUN_RE = re.compile(r"Run-ID:\s*(\d+)")
_MAX_CONTEXT_FILE_CHARS = 6000
_MAX_TOTAL_CONTEXT_CHARS = 24000


class GitOperationError(RuntimeError):
    """Raised when git commit/push/PR operations fail."""


@dataclass(frozen=True)
class VerificationResult:
    """Output of the 3-stage verification gate (py_compile, pytest, secret_scan)."""

    passed: bool
    py_compile_ok: bool
    pytest_ok: bool
    secret_scan_ok: bool
    stage_failed: str = ""
    output: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class HealerReport:
    """Structured final report returned by ``heal_failed_run`` and CLI ``heal-run``."""

    status: str
    repo: str
    run_id: int
    mode: str
    category: str
    error_signature: str
    attempts_in_24h: int
    diagnosis: str
    message: str
    modified_files: list[str] = field(default_factory=list)
    files_changed: int = 0
    changed_lines: int = 0
    touches_workflows: bool = False
    commit_sha: str | None = None
    pr_url: str | None = None
    rerun_triggered: bool = False
    gmail_alert_status: str = "not_sent"
    verification: dict[str, Any] | None = None
    remediation_steps: list[str] = field(default_factory=list)
    playbook_reused: bool = False
    auto_fixable: bool = True
    playbook_source: str = "none"
    matched_rule_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_error_signature(
    parsed_log: ParsedFailureLog,
    classification: FailureClassification,
) -> str:
    """Compute a stable 16-char hex signature for 24-hour infinite-loop locking."""
    workflow_part = (parsed_log.workflow_name or "unknown").strip().lower()
    cat_part = classification.category.strip().lower()
    exc_part = (parsed_log.exception_type or classification.matched_rule or "error").strip()

    if parsed_log.referenced_files:
        top_ref = parsed_log.referenced_files[0]
        loc_part = f"{top_ref.path}:{top_ref.line or 0}"
    else:
        first_msg = (parsed_log.exception_message or "").strip()[:120]
        loc_part = re.sub(r"\d+", "#", first_msg)

    raw_key = f"{workflow_part}|{cat_part}|{exc_part}|{loc_part}"
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:16]


def _load_local_state(state_file: Path) -> dict[str, Any]:
    if not state_file.is_file():
        return {"attempts": []}
    try:
        loaded = json.loads(state_file.read_text(encoding="utf-8"))
        if isinstance(loaded, dict) and isinstance(loaded.get("attempts"), list):
            return loaded
    except Exception:
        pass
    return {"attempts": []}


def _save_local_state(state_file: Path, state: dict[str, Any]) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _try_build_drive_state_store(cfg: AppConfig) -> DriveStateStore | None:
    if cfg.drive is None:
        return None
    try:
        if not cfg.drive.credentials_file.is_file() and not cfg.drive.token_file.is_file():
            return None
        client = GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False)
        return DriveStateStore(client, state_folder_name=cfg.storage.state_folder_name)
    except Exception as exc:
        logger.debug("DriveStateStore unavailable for healer (using local/git fallback): %s", exc)
        return None


def _sync_state_down(state_file: Path, drive_store: DriveStateStore | None) -> dict[str, Any]:
    local_state = _load_local_state(state_file)
    if drive_store is None:
        return local_state
    try:
        remote_data = drive_store.pull_json("healer_state")
        if isinstance(remote_data, dict) and isinstance(remote_data.get("attempts"), list):
            merged = _merge_state_attempts(local_state, remote_data)
            _save_local_state(state_file, merged)
            return merged
    except Exception as exc:
        logger.warning("Failed pulling healer_state.json from Drive; using local fallback: %s", exc)
    return local_state


def _sync_state_up(state_file: Path, state: dict[str, Any], drive_store: DriveStateStore | None) -> None:
    _save_local_state(state_file, state)
    if drive_store is None:
        return
    try:
        drive_store.push_json("healer_state", state)
    except Exception as exc:
        logger.warning("Failed pushing healer_state.json to Drive (local state saved): %s", exc)


def _merge_state_attempts(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    seen: set[tuple[str, str, str]] = set()
    merged: list[dict[str, Any]] = []
    for item in [*(a.get("attempts") or []), *(b.get("attempts") or [])]:
        if not isinstance(item, dict):
            continue
        key = (
            str(item.get("signature") or ""),
            str(item.get("run_id") or ""),
            str(item.get("timestamp") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        merged.append(item)
    return {"attempts": merged[-200:]}


def _git_recent_healer_attempts(
    repo_root: Path,
    signature: str,
    now: datetime,
    window_hours: int = 24,
) -> list[tuple[str, str]]:
    """Return list of (commit_sha, run_id_str) for [clipforge-fix] commits matching ``signature`` in 24h."""
    since_iso = (now - timedelta(hours=window_hours)).isoformat()
    try:
        proc = subprocess.run(
            [
                "git",
                "log",
                f"--since={since_iso}",
                "--grep=[clipforge-fix]",
                "--format=COMMIT_START%n%H%n%B%nCOMMIT_END",
            ],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if proc.returncode != 0:
            return []
    except Exception:
        return []

    matches: list[tuple[str, str]] = []
    for block in proc.stdout.split("COMMIT_START"):
        block = block.strip()
        if not block:
            continue
        lines = block.splitlines()
        sha = lines[0].strip() if lines else ""
        sig_match = _COMMIT_SIG_RE.search(block)
        if sig_match and sig_match.group(1).lower() == signature.lower():
            run_match = _COMMIT_RUN_RE.search(block)
            matches.append((sha, run_match.group(1) if run_match else ""))
    return matches


def count_recent_attempts(
    *,
    repo_root: Path,
    state: Mapping[str, Any],
    signature: str,
    now: datetime,
    window_hours: int = 24,
) -> int:
    """Count unique healing attempts for ``signature`` across state file and git log within 24h."""
    cutoff = now.astimezone(timezone.utc) - timedelta(hours=window_hours)
    unique_tokens: set[str] = set()

    for idx, entry in enumerate(state.get("attempts") or []):
        if not isinstance(entry, dict):
            continue
        if str(entry.get("signature") or "").lower() != signature.lower():
            continue
        if entry.get("outcome") in {"no_ai_configured", "loop_locked"}:
            continue
        ts = parse_iso_datetime(entry.get("timestamp"))
        if ts is None or ts < cutoff:
            continue
        run_id_val = str(entry.get("run_id") or "")
        unique_tokens.add(f"run:{run_id_val}" if run_id_val else f"idx:{idx}:{ts.isoformat()}")

    for sha, run_id_val in _git_recent_healer_attempts(repo_root, signature, now, window_hours=window_hours):
        unique_tokens.add(f"run:{run_id_val}" if run_id_val else f"sha:{sha}")

    return len(unique_tokens)


def _record_attempt(
    state: dict[str, Any],
    *,
    signature: str,
    run_id: int,
    category: str,
    outcome: str,
    now: datetime,
    commit_sha: str | None = None,
) -> dict[str, Any]:
    attempts = list(state.get("attempts") or [])
    attempts.append(
        {
            "signature": signature,
            "run_id": int(run_id),
            "category": category,
            "outcome": outcome,
            "commit_sha": commit_sha or "",
            "timestamp": now.astimezone(timezone.utc).isoformat(),
        }
    )
    return {"attempts": attempts[-200:]}


_CREDENTIAL_EVACUATE_NAMES: tuple[str, ...] = (
    "credentials.json",
    "token.json",
    "youtube_token.json",
    "cookies.txt",
    ".env",
)


def _evacuate_workspace_credentials(root: Path, backup_dir: Path) -> list[tuple[Path, Path]]:
    """Temporarily move credential/token files out of ``root`` during verification."""
    moved: list[tuple[Path, Path]] = []
    candidates: list[Path] = [root / name for name in _CREDENTIAL_EVACUATE_NAMES]
    for env_cand in root.glob(".env.*"):
        if env_cand.name != ".env.example":
            candidates.append(env_cand)
    seen: set[Path] = set()
    for src in candidates:
        if src in seen or not src.is_file():
            continue
        seen.add(src)
        dst = backup_dir / src.name
        shutil.move(str(src), str(dst))
        moved.append((src, dst))
    return moved


def run_verification_gate(
    repo_root: Path,
    modified_files: Sequence[str],
    *,
    python_executable: str | None = None,
    command_runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> VerificationResult:
    """Run py_compile, full pytest -v, and scripts/secret_scan.py after applying a patch."""
    py_exe = python_executable or sys.executable
    runner = command_runner or subprocess.run
    clean_env = build_sanitized_subprocess_env()
    root = Path(repo_root).resolve()

    with tempfile.TemporaryDirectory(prefix="clipforge_verify_creds_") as evac_dir:
        moved_creds = _evacuate_workspace_credentials(root, Path(evac_dir))
        try:
            # 1. py_compile on modified Python files
            py_files = [f for f in modified_files if f.endswith(".py") and (root / f).is_file()]
            if py_files:
                proc_compile = runner(
                    [py_exe, "-m", "py_compile", *py_files],
                    cwd=root,
                    env=clean_env,
                    capture_output=True,
                    text=True,
                    timeout=60,
                    check=False,
                )
                if proc_compile.returncode != 0:
                    out = scrub_log_text(f"{proc_compile.stdout}\n{proc_compile.stderr}".strip())
                    return VerificationResult(
                        passed=False,
                        py_compile_ok=False,
                        pytest_ok=False,
                        secret_scan_ok=False,
                        stage_failed="py_compile",
                        output=out[-6000:],
                    )

            # 2. Full pytest suite
            proc_pytest = runner(
                [py_exe, "-m", "pytest", "-v"],
                cwd=root,
                env=clean_env,
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
            if proc_pytest.returncode != 0:
                out = scrub_log_text(f"{proc_pytest.stdout}\n{proc_pytest.stderr}".strip())
                return VerificationResult(
                    passed=False,
                    py_compile_ok=True,
                    pytest_ok=False,
                    secret_scan_ok=False,
                    stage_failed="pytest",
                    output=out[-6000:],
                )

            # 3. Secret scan
            proc_scan = runner(
                [py_exe, "scripts/secret_scan.py"],
                cwd=root,
                env=clean_env,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            if proc_scan.returncode != 0:
                out = scrub_log_text(f"{proc_scan.stdout}\n{proc_scan.stderr}".strip())
                return VerificationResult(
                    passed=False,
                    py_compile_ok=True,
                    pytest_ok=True,
                    secret_scan_ok=False,
                    stage_failed="secret_scan",
                    output=out[-6000:],
                )

            return VerificationResult(
                passed=True,
                py_compile_ok=True,
                pytest_ok=True,
                secret_scan_ok=True,
                stage_failed="",
                output=scrub_log_text(proc_pytest.stdout[-2000:]),
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            return VerificationResult(
                passed=False,
                py_compile_ok=False,
                pytest_ok=False,
                secret_scan_ok=False,
                stage_failed="timeout_or_exec_error",
                output=scrub_log_text(f"Verification gate failed: {type(exc).__name__}: {exc}"),
            )
        finally:
            for orig_path, saved_path in moved_creds:
                if saved_path.is_file() and not orig_path.exists():
                    shutil.move(str(saved_path), str(orig_path))


def _git_revert_tracked(repo_root: Path, modified_files: Sequence[str] = (), patch_result: PatchResult | None = None) -> None:
    """Restore pre-patch file contents cleanly without clobbering unrelated unstaged edits."""
    if patch_result is not None and patch_result.backups:
        revert_patch(repo_root, patch_result)
        remaining = [f for f in modified_files if f not in patch_result.backups]
    else:
        remaining = list(modified_files)
    if remaining and (Path(repo_root) / ".git").exists():
        cmd = ["git", "checkout", "--", *remaining]
        try:
            subprocess.run(cmd, cwd=repo_root, capture_output=True, text=True, timeout=30, check=False)
        except Exception:
            pass


def _gather_file_context(
    repo_root: Path,
    parsed_log: ParsedFailureLog,
    *,
    allow_workflow_edits: bool = False,
    extra_paths: Sequence[str] = (),
) -> str:
    """Read bounded snippets of referenced allowlisted repo files for LLM context."""
    root = Path(repo_root).resolve()
    chunks: list[str] = []
    seen_paths: set[str] = set()
    total_chars = 0

    candidates: list[tuple[str, int | None]] = [
        (ref.path, ref.line) for ref in parsed_log.referenced_files
    ]
    for p in extra_paths:
        if p:
            candidates.append((str(p), None))

    for rel_path, ref_line in candidates:
        if rel_path in seen_paths:
            continue
        if is_protected_path(rel_path) or not is_allowed_path(
            rel_path, allow_workflow_edits=allow_workflow_edits
        ):
            continue
        try:
            target = ensure_within_dir(root / rel_path, root)
        except ValueError:
            continue
        if not target.is_file():
            continue
        seen_paths.add(rel_path)
        content = target.read_text(encoding="utf-8", errors="replace")
        if len(content) > _MAX_CONTEXT_FILE_CHARS:
            if ref_line and ref_line > 0:
                lines = content.splitlines()
                start_idx = max(0, ref_line - 70)
                end_idx = min(len(lines), ref_line + 70)
                snippet = "\n".join(lines[start_idx:end_idx])
                content = f"# [Lines {start_idx + 1}-{end_idx} of {len(lines)}]\n{snippet}"
            else:
                content = content[:_MAX_CONTEXT_FILE_CHARS] + "\n# [truncated]"
        block = f"--- FILE: {rel_path} ---\n{content}"
        if total_chars + len(block) > _MAX_TOTAL_CONTEXT_CHARS:
            break
        chunks.append(block)
        total_chars += len(block)

    return "\n\n".join(chunks)


def build_healer_llm_client(
    ai_cfg: Any,
    *,
    environ: Mapping[str, str] | None = None,
) -> UniversalLLMClient:
    """Build a resilient multi-model/multi-provider LLM client bounded to 45s per attempt.

    Honors ``HEALER_PROVIDER_ORDER`` (falling back to ``AI_PROVIDER_ORDER``) when set,
    and otherwise auto-detects any configured cloud provider key in the environment.
    """
    raw_timeout = int(
        getattr(ai_cfg, "timeout_seconds", DEFAULT_HEALER_LLM_TIMEOUT_SECONDS)
        or DEFAULT_HEALER_LLM_TIMEOUT_SECONDS
    )
    eff_timeout = min(DEFAULT_HEALER_LLM_TIMEOUT_SECONDS, max(10, raw_timeout))
    healer_ai_cfg = replace(ai_cfg, timeout_seconds=eff_timeout)
    client = UniversalLLMClient(
        healer_ai_cfg,
        environ=environ,
        max_retries=1,
        retry_backoff_seconds=0.5,
        include_env_fallbacks=True,
        order_env_vars=("HEALER_PROVIDER_ORDER", "AI_PROVIDER_ORDER"),
    )
    targets = client.resolve_targets()
    if targets:
        chain_desc = " -> ".join(f"{t.provider}({t.model})" for t in targets)
        logger.info("ClipForge Fix AI provider chain: %s", chain_desc)
    return client


def _request_patch_from_llm(
    *,
    llm_client: UniversalLLMClient,
    parsed_log: ParsedFailureLog,
    classification: FailureClassification,
    file_context: str,
    retry_feedback: str | None = None,
    activity_entries: Sequence[Mapping[str, Any]] = (),
    incident_history: Sequence[Mapping[str, Any]] = (),
    playbook_hint: Mapping[str, Any] | None = None,
    seeded_playbook: SeededPlaybook | None = None,
) -> dict[str, Any]:
    system_prompt = (
        "You are ClipForge Fix, a surgical DevOps & Python bug-fixing AI. "
        "Given a sanitized CI failure log and relevant source files, return ONLY valid JSON with this exact schema:\n"
        '{"diagnosis": "concise root cause", "edits": [{"path": "relative/path.py", "search": "exact existing lines", "replace": "fixed lines"}]}\n'
        "STRICT RULES:\n"
        "1. ONLY edit files under: clipforge/ (NEVER clipforge/healer/ or clipforge/security.py), "
        "scripts/ (NEVER scripts/secret_scan.py), tests/, requirements.txt, pyproject.toml, or config.json.\n"
        "2. NEVER touch .env*, reeeee/, *keys.txt, credentials*, token*, cookies*, or .github/workflows/clipforge-fix.yml.\n"
        "3. Every 'search' string MUST match an exact, unique snippet in the target file.\n"
        "4. Keep edits minimal and add/update unit tests when appropriate. Never insert secrets or tokens."
    )

    parts = [
        f"Repository: {parsed_log.repo}",
        f"Workflow: {parsed_log.workflow_name} (Run #{parsed_log.run_id})",
        f"Classification: {classification.category} ({classification.reason})",
        f"Failed jobs: {', '.join(parsed_log.failed_jobs) or 'unknown'}",
        f"Failed steps: {', '.join(parsed_log.failed_steps) or 'unknown'}",
        f"Exception: {parsed_log.exception_type}: {parsed_log.exception_message}".strip(": "),
        f"\n=== Sanitized Error Tail ===\n{parsed_log.error_tail}",
    ]
    if activity_entries:
        parts.append(
            "\n=== Recent Repository Activity Timeline ===\n"
            f"{format_activity_timeline_for_prompt(activity_entries, max_entries=DEFAULT_PROMPT_ACTIVITY_LIMIT)}"
        )
    if incident_history:
        history_lines: list[str] = []
        for item in list(incident_history)[-5:]:
            history_lines.append(
                f"- {str(item.get('timestamp') or '?')[:19]} | run={item.get('run_id') or '?'} | "
                f"outcome={item.get('outcome') or 'unknown'} | diag={str(item.get('diagnosis') or '')[:140]}"
                + (
                    f" | reason={str(item.get('failure_reason') or '')[:140]}"
                    if item.get("failure_reason")
                    else ""
                )
            )
        parts.append(
            f"\n=== Past Incident History for Signature ===\n" + "\n".join(history_lines)
        )
    if playbook_hint:
        parts.append(
            "\n=== Previously Verified Playbook (Line Offsets Shifted — Adapt Cleanly) ===\n"
            f"Title: {playbook_hint.get('title') or ''}\n"
            f"Root Cause: {playbook_hint.get('root_cause') or ''}\n"
            f"Instructions: {playbook_hint.get('fix_instructions') or ''}\n"
            f"Reference Diff:\n{str(playbook_hint.get('patch_diff') or '')[:2500]}"
        )
    elif seeded_playbook is not None:
        parts.append(
            "\n=== Pre-Seeded ClipForge Knowledge Playbook ===\n"
            f"Playbook ID: {seeded_playbook.playbook_id}\n"
            f"Title: {seeded_playbook.title}\n"
            f"Known Root Cause: {seeded_playbook.root_cause}\n"
            f"Likely Target Files: {', '.join(seeded_playbook.target_files)}\n"
            f"Recommended Fix Instructions: {seeded_playbook.fix_instructions}\n"
            f"Verification Tests: {', '.join(seeded_playbook.verification_tests)}"
        )
    if file_context:
        parts.append(f"\n=== Referenced Repo Files ===\n{file_context}")
    if retry_feedback:
        parts.append(
            "\n=== PREVIOUS PATCH FAILED VERIFICATION — FIX AND TRY AGAIN ===\n"
            f"{retry_feedback}"
        )

    raw_timeout = int(
        getattr(llm_client.config, "timeout_seconds", DEFAULT_HEALER_LLM_TIMEOUT_SECONDS)
        or DEFAULT_HEALER_LLM_TIMEOUT_SECONDS
    )
    eff_timeout = min(DEFAULT_HEALER_LLM_TIMEOUT_SECONDS, max(10, raw_timeout))
    resp = llm_client.chat_json(
        system_prompt=system_prompt,
        user_prompt="\n".join(parts),
        timeout_seconds=eff_timeout,
        required_keys=("diagnosis", "edits"),
    )
    assert resp.parsed_json is not None
    return resp.parsed_json


def _send_healer_gmail(
    cfg: AppConfig,
    *,
    subject: str,
    body: str,
    dry_run: bool = False,
) -> GmailAlertResult:
    return send_gmail_alert(
        cfg.gmail_alert,
        message=body,
        aged_count=0,
        brand_name=cfg.brand_name,
        dry_run=dry_run,
        subject=subject,
    )


def _github_headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "ClipForge-Healer",
    }
    if token and token.strip():
        headers["Authorization"] = f"Bearer {token.strip()}"
    return headers


def _retrigger_workflow_api(
    *,
    repo: str,
    parsed_log: ParsedFailureLog,
    token: str | None,
    http_post: Callable[..., Any] | None = None,
) -> bool:
    """Re-trigger failed workflow on the updated branch (dispatch first, then rerun-failed-jobs)."""
    if not token:
        return False
    post_fn = http_post or requests.post
    headers = _github_headers(token)
    secrets = [token]

    # Prefer workflow_dispatch on workflow_id so the newly pushed commit on head_branch runs.
    if parsed_log.workflow_id is not None:
        dispatch_url = validate_http_url(
            f"{GITHUB_API_BASE}/repos/{repo}/actions/workflows/{parsed_log.workflow_id}/dispatches"
        )
        try:
            resp = post_fn(
                dispatch_url,
                headers=headers,
                json={"ref": parsed_log.head_branch or "main"},
                timeout=20,
            )
            if getattr(resp, "status_code", 0) in (200, 201, 204):
                return True
        except Exception as exc:
            logger.debug("workflow_dispatch fallback check: %s", redact_secrets(str(exc), secrets))

    rerun_url = validate_http_url(
        f"{GITHUB_API_BASE}/repos/{repo}/actions/runs/{parsed_log.run_id}/rerun-failed-jobs"
    )
    try:
        resp = post_fn(rerun_url, headers=headers, timeout=20)
        if getattr(resp, "status_code", 0) in (200, 201, 204):
            return True
    except Exception as exc:
        logger.warning("Failed to rerun workflow #%s: %s", parsed_log.run_id, redact_secrets(str(exc), secrets))
    return False


def _run_git(
    repo_root: Path,
    args: Sequence[str],
    *,
    secrets: Sequence[str] = (),
) -> subprocess.CompletedProcess[str]:
    clean_env = build_sanitized_subprocess_env({"GIT_TERMINAL_PROMPT": "0"})
    proc = subprocess.run(
        ["git", *args],
        cwd=repo_root,
        env=clean_env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        err = redact_secrets(f"{proc.stdout}\n{proc.stderr}".strip(), secrets)
        raise GitOperationError(f"git {' '.join(args)} failed: {err}")
    return proc


def _configure_git_auth_remote(
    repo_root: Path,
    *,
    repo: str,
    push_token: str | None,
) -> str:
    """Return remote URL or temporary authenticated push target without leaking token into logs."""
    if push_token and push_token.strip():
        return f"https://x-access-token:{push_token.strip()}@github.com/{repo}.git"
    return "origin"


def _commit_changes(
    repo_root: Path,
    *,
    modified_files: Sequence[str],
    diagnosis: str,
    signature: str,
    run_id: int,
    category: str,
) -> str:
    _run_git(repo_root, ["config", "user.name", "clipforge-fix[bot]"])
    _run_git(repo_root, ["config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"])
    _run_git(repo_root, ["add", "--", *modified_files])

    short_diag = " ".join(diagnosis.splitlines()).strip()[:72] or "automated fix"
    commit_msg = (
        f"[clipforge-fix] {short_diag}\n\n"
        f"Healer-Signature: {signature}\n"
        f"Run-ID: {run_id}\n"
        f"Category: {category}"
    )
    _run_git(repo_root, ["commit", "--only", "-m", commit_msg, "--", *modified_files])
    sha_proc = _run_git(repo_root, ["rev-parse", "HEAD"])
    return sha_proc.stdout.strip()


def _push_and_maybe_pr(
    *,
    repo_root: Path,
    repo: str,
    parsed_log: ParsedFailureLog,
    patch_result: PatchResult,
    verification: VerificationResult,
    signature: str,
    classification: FailureClassification,
    use_pr: bool,
    github_token: str | None,
    healer_pat: str | None,
    rerun_enabled: bool,
    http_post: Callable[..., Any] | None = None,
) -> tuple[str, str | None, str | None, bool]:
    """Commit and either push to head branch or open a PR.

    Returns ``(outcome, commit_sha, pr_url, rerun_triggered)``.
    """
    if patch_result.touches_workflows and not healer_pat:
        use_pr = True

    push_token = healer_pat or github_token
    secrets = [s for s in (github_token, healer_pat) if s]
    remote_target = _configure_git_auth_remote(repo_root, repo=repo, push_token=push_token)
    base_branch = parsed_log.head_branch or "main"

    if not use_pr:
        sha = _commit_changes(
            repo_root,
            modified_files=patch_result.modified_files,
            diagnosis=patch_result.diagnosis,
            signature=signature,
            run_id=parsed_log.run_id,
            category=classification.category,
        )
        _run_git(repo_root, ["push", remote_target, f"HEAD:{base_branch}"], secrets=secrets)
        rerun_ok = False
        if rerun_enabled:
            rerun_ok = _retrigger_workflow_api(
                repo=repo,
                parsed_log=parsed_log,
                token=push_token,
                http_post=http_post,
            )
        return "auto_pushed", sha, None, rerun_ok

    branch_name = f"clipforge-fix/run-{parsed_log.run_id}"
    _run_git(repo_root, ["checkout", "-B", branch_name], secrets=secrets)
    sha = _commit_changes(
        repo_root,
        modified_files=patch_result.modified_files,
        diagnosis=patch_result.diagnosis,
        signature=signature,
        run_id=parsed_log.run_id,
        category=classification.category,
    )
    _run_git(repo_root, ["push", "-f", remote_target, f"HEAD:{branch_name}"], secrets=secrets)

    if not push_token:
        raise GitOperationError("Cannot open Pull Request without GITHUB_TOKEN or HEALER_PAT.")

    post_fn = http_post or requests.post
    pr_url_api = validate_http_url(f"{GITHUB_API_BASE}/repos/{repo}/pulls")
    pr_body = "\n".join(
        [
            f"### ClipForge Fix — Automated Diagnosis (Run #{parsed_log.run_id})",
            f"- **Workflow:** `{parsed_log.workflow_name}`",
            f"- **Category:** `{classification.category}`",
            f"- **Error Signature:** `{signature}`",
            f"- **Root Cause:** {patch_result.diagnosis}",
            f"- **Files Changed:** {patch_result.files_changed} ({patch_result.changed_lines} lines)",
            "",
            "### Verification Gate",
            f"- `python -m py_compile`: {'PASS' if verification.py_compile_ok else 'FAIL'}",
            f"- `pytest -v`: {'PASS' if verification.pytest_ok else 'FAIL'}",
            f"- `python scripts/secret_scan.py`: {'PASS' if verification.secret_scan_ok else 'FAIL'}",
        ]
    )
    resp = post_fn(
        pr_url_api,
        headers=_github_headers(push_token),
        json={
            "title": f"[clipforge-fix] {patch_result.diagnosis[:72]}",
            "head": branch_name,
            "base": base_branch,
            "body": pr_body,
        },
        timeout=30,
    )
    if getattr(resp, "status_code", 0) >= 400:
        err_text = redact_secrets(str(getattr(resp, "text", "") or "")[:400], secrets)
        raise GitOperationError(f"GitHub PR creation failed (HTTP {resp.status_code}): {err_text}")
    pr_html = str((resp.json() or {}).get("html_url") or "")
    return "pr_opened", sha, pr_html or None, False


def _record_healer_memory_outcome(
    mem_store: HealerMemoryStore,
    *,
    signature: str,
    run_id: int,
    workflow_name: str,
    commit_sha: str,
    diagnosis: str,
    attempted_fix_summary: str,
    modified_files: Sequence[str],
    incident_outcome: str,
    activity_status: str,
    activity_summary: str,
    failure_reason: str = "",
    details: Mapping[str, Any] | None = None,
    now: datetime | None = None,
) -> None:
    """Safely record an incident history entry and activity log event without raising."""
    try:
        mem_store.record_incident_occurrence(
            error_signature=signature,
            run_id=run_id,
            workflow=workflow_name,
            commit_sha=commit_sha,
            diagnosis=diagnosis,
            attempted_fix_summary=attempted_fix_summary,
            modified_files=modified_files,
            outcome=incident_outcome,
            failure_reason=failure_reason,
            timestamp=now,
        )
    except Exception as exc:
        logger.debug("Healer incident history record skipped safely: %s", exc)
    try:
        mem_store.append_activity(
            event_type="clipforge-fix",
            workflow=workflow_name,
            status=activity_status,
            summary=activity_summary,
            run_id=run_id,
            commit_sha=commit_sha,
            error_signature=signature,
            details=details,
            timestamp=now,
        )
    except Exception as exc:
        logger.debug("Healer activity log append skipped safely: %s", exc)


def heal_failed_run(
    *,
    cfg: AppConfig,
    repo: str,
    run_id: int,
    mode_override: str | None = None,
    repo_root: Path | None = None,
    github_token: str | None = None,
    healer_pat: str | None = None,
    raw_log_override: str | None = None,
    run_info_override: dict[str, Any] | None = None,
    llm_client: UniversalLLMClient | None = None,
    drive_state_store: DriveStateStore | None = None,
    memory_store: HealerMemoryStore | None = None,
    http_get: Callable[..., Any] | None = None,
    http_post: Callable[..., Any] | None = None,
    verification_runner: Callable[..., VerificationResult] | None = None,
    rollout_runner: Callable[..., tuple[str, str | None, str | None, bool]] | None = None,
    now: datetime | None = None,
) -> HealerReport:
    """Run the full ClipForge Fix pipeline for a failed GitHub Actions run."""
    root = (repo_root or Path.cwd()).resolve()
    healer_cfg: HealerConfig = cfg.healer
    clean_repo = validate_repo_slug(repo)
    rid = int(run_id)
    ref_now = now.astimezone(timezone.utc) if now else datetime.now(timezone.utc)

    raw_mode = (mode_override or healer_cfg.mode or "hybrid").strip().lower()
    mode = raw_mode if raw_mode in SUPPORTED_HEALER_MODES else "hybrid"

    if not healer_cfg.enabled and mode != "dry_run":
        return HealerReport(
            status="disabled",
            repo=clean_repo,
            run_id=rid,
            mode=mode,
            category="none",
            error_signature="",
            attempts_in_24h=0,
            diagnosis="",
            message="ClipForge Fix healer is disabled in config.json.",
        )

    eff_token = (github_token if github_token is not None else os.getenv("GITHUB_TOKEN", "")).strip() or None
    eff_pat = (healer_pat if healer_pat is not None else os.getenv("HEALER_PAT", "")).strip() or None

    # 1. Fetch & sanitize logs
    if raw_log_override is not None:
        from clipforge.healer.log_parser import WorkflowRunInfo, parse_log_text

        info_d = run_info_override or {}
        parsed_log = parse_log_text(
            raw_log_override,
            repo=clean_repo,
            run_id=rid,
            run_info=WorkflowRunInfo(
                run_id=rid,
                workflow_name=str(info_d.get("workflow_name") or "unknown"),
                workflow_id=info_d.get("workflow_id"),
                head_branch=str(info_d.get("head_branch") or "main"),
                head_sha=str(info_d.get("head_sha") or ""),
                html_url=str(info_d.get("html_url") or ""),
                run_attempt=int(info_d.get("run_attempt") or 1),
            ),
            failed_jobs=info_d.get("failed_jobs") or ["job"],
            failed_steps=info_d.get("failed_steps") or ["step"],
            extra_secrets=[eff_token, eff_pat],
            repo_root=root,
        )
    else:
        parsed_log = fetch_failed_run_logs(
            repo=clean_repo,
            run_id=rid,
            github_token=eff_token,
            http_get=http_get,
            extra_secrets=[eff_pat],
            repo_root=root,
        )

    client = llm_client or build_healer_llm_client(cfg.ai)

    # 2. Classify failure
    classification = classify_failure(parsed_log, llm_client=client)
    signature = compute_error_signature(parsed_log, classification)

    # 3. Sync healer state, load incident memory + playbooks, & check 24h infinite-loop lock
    drive_store = drive_state_store if drive_state_store is not None else _try_build_drive_state_store(cfg)
    mem_store = memory_store or build_healer_memory_store(
        cfg,
        repo_root=root,
        drive_state_store=drive_store,
        extra_secrets=[eff_token, eff_pat],
    )
    try:
        recent_activity = mem_store.load_activity_log(limit=DEFAULT_PROMPT_ACTIVITY_LIMIT)
    except Exception:
        recent_activity = []
    try:
        incident_history = mem_store.load_incident_history(signature)
    except Exception:
        incident_history = []
    try:
        existing_playbook = mem_store.load_playbook(signature)
    except Exception:
        existing_playbook = None

    if mode != "dry_run":
        try:
            mem_store.sync_seeded_catalog_index(now=ref_now)
        except Exception as exc:
            logger.debug("Healer seeded_catalog_index.json sync skipped safely: %s", exc)
        try:
            mem_store.write_last_context(
                error_signature=signature,
                traceback_excerpt=parsed_log.error_tail,
                activity_entries=recent_activity,
            )
        except Exception as exc:
            logger.debug("Healer last_context.txt write skipped safely: %s", exc)

    seeded_playbook = (
        match_seeded_ai_playbook(build_classification_corpus(parsed_log))
        if classification.category not in {HUMAN_ACTION_REQUIRED, AUTH_OR_CONFIG_ERROR, TRANSIENT_INFRA}
        else None
    )
    active_rule_id = (
        seeded_playbook.playbook_id if seeded_playbook is not None else classification.matched_rule
    )

    state_file = healer_cfg.state_file
    state = _sync_state_down(state_file, drive_store)
    attempts_24h = count_recent_attempts(
        repo_root=root,
        state=state,
        signature=signature,
        now=ref_now,
        window_hours=24,
    )

    if attempts_24h >= healer_cfg.max_attempts_per_error:
        alert_body = "\n".join(
            [
                f"ClipForge Fix Infinite-Loop Lock Triggered ({clean_repo} / Run #{rid})",
                f"Workflow: {parsed_log.workflow_name}",
                f"Signature: {signature}",
                f"Attempts in last 24h: {attempts_24h} (limit: {healer_cfg.max_attempts_per_error})",
                f"Category: {classification.category}",
                f"Exception: {parsed_log.exception_type}: {parsed_log.exception_message}",
                "Action: Automated patching aborted for 24 hours. Please inspect the workflow logs manually.",
            ]
        )
        alert_res = GmailAlertResult(sent=False, dry_run=False, aged_count=0, message=alert_body, status="skipped")
        if healer_cfg.notify_gmail_on_escalation and mode != "dry_run":
            alert_res = _send_healer_gmail(
                cfg,
                subject=f"[{cfg.brand_name} Fix] Loop Lock Triggered: {parsed_log.workflow_name}",
                body=alert_body,
            )
            _record_healer_memory_outcome(
                mem_store,
                signature=signature,
                run_id=rid,
                workflow_name=parsed_log.workflow_name,
                commit_sha=parsed_log.head_sha,
                diagnosis=classification.reason,
                attempted_fix_summary="Aborted due to 24h infinite-loop lock.",
                modified_files=(),
                incident_outcome="unfixed",
                activity_status="loop_locked",
                activity_summary=f"Infinite-loop lock blocked attempt #{attempts_24h + 1} for {signature}.",
                failure_reason=f"Exceeded {healer_cfg.max_attempts_per_error} attempts in 24h.",
                now=ref_now,
            )
        return HealerReport(
            status="loop_locked",
            repo=clean_repo,
            run_id=rid,
            mode=mode,
            category=classification.category,
            error_signature=signature,
            attempts_in_24h=attempts_24h,
            diagnosis=classification.reason,
            message=f"Aborted: error signature {signature} already attempted {attempts_24h} time(s) in 24h.",
            gmail_alert_status=alert_res.status,
            auto_fixable=classification.auto_fixable,
            playbook_source="none",
            matched_rule_id=active_rule_id,
        )

    # 4. Priority 1: Non-AI-Solvable Boundary (human_action_required) -> NEVER invoke AI patching or PRs
    if classification.category in {HUMAN_ACTION_REQUIRED, AUTH_OR_CONFIG_ERROR}:
        steps_text = "\n".join(f"- {step}" for step in classification.remediation_steps)
        alert_body = "\n".join(
            [
                f"ClipForge Fix paused: Human Action Required ({clean_repo} / Run #{rid})",
                f"Workflow: {parsed_log.workflow_name}",
                f"Rule: {classification.matched_rule}",
                f"Reason: {classification.reason}",
                f"Run URL: {parsed_log.html_url or 'N/A'}",
                "",
                "Required Manual Remediation (ClipForge Fix never automates logins, cookies, or credential updates):",
                steps_text or "- Check GitHub Repository Secrets, OAuth tokens, and quota/account settings.",
            ]
        )
        alert_res = GmailAlertResult(sent=False, dry_run=(mode == "dry_run"), aged_count=0, message=alert_body, status="dry_run" if mode == "dry_run" else "skipped")
        if healer_cfg.notify_gmail_on_escalation:
            alert_res = _send_healer_gmail(
                cfg,
                subject=f"[{cfg.brand_name} Fix] Action Required ({classification.matched_rule}): {parsed_log.workflow_name}",
                body=alert_body,
                dry_run=(mode == "dry_run"),
            )
        if mode != "dry_run":
            state = _record_attempt(state, signature=signature, run_id=rid, category=HUMAN_ACTION_REQUIRED, outcome="human_action_required", now=ref_now)
            _sync_state_up(state_file, state, drive_store)
            _record_healer_memory_outcome(
                mem_store,
                signature=signature,
                run_id=rid,
                workflow_name=parsed_log.workflow_name,
                commit_sha=parsed_log.head_sha,
                diagnosis=classification.reason,
                attempted_fix_summary="Matched non-AI-solvable boundary; stopped before patching and sent human remediation steps.",
                modified_files=(),
                incident_outcome="unfixed",
                activity_status="human_action_required",
                activity_summary=f"Human action required ({classification.matched_rule}).",
                failure_reason=classification.reason,
                details={"auto_fixable": False, "matched_rule_id": classification.matched_rule},
                now=ref_now,
            )
        return HealerReport(
            status="human_action_required",
            repo=clean_repo,
            run_id=rid,
            mode=mode,
            category=HUMAN_ACTION_REQUIRED,
            error_signature=signature,
            attempts_in_24h=attempts_24h,
            diagnosis=classification.reason,
            message="Non-AI-solvable external/credential/quota failure detected; skipped code patching and returned human remediation steps.",
            files_changed=0,
            gmail_alert_status=alert_res.status,
            remediation_steps=classification.remediation_steps,
            auto_fixable=False,
            playbook_source="none",
            matched_rule_id=classification.matched_rule,
        )

    # 5. Handle transient_infra -> optional single re-run without code edits
    if classification.category == TRANSIENT_INFRA:
        rerun_ok = False
        if mode != "dry_run" and healer_cfg.rerun_failed_workflow and parsed_log.run_attempt <= 1:
            rerun_ok = _retrigger_workflow_api(
                repo=clean_repo,
                parsed_log=parsed_log,
                token=eff_pat or eff_token,
                http_post=http_post,
            )
        if mode != "dry_run":
            state = _record_attempt(state, signature=signature, run_id=rid, category=classification.category, outcome="rerun_transient" if rerun_ok else "transient_escalated", now=ref_now)
            _sync_state_up(state_file, state, drive_store)
            _record_healer_memory_outcome(
                mem_store,
                signature=signature,
                run_id=rid,
                workflow_name=parsed_log.workflow_name,
                commit_sha=parsed_log.head_sha,
                diagnosis=classification.reason,
                attempted_fix_summary="Triggered workflow rerun without code edits." if rerun_ok else "Transient infra failure recorded without code edits.",
                modified_files=(),
                incident_outcome="skipped_transient",
                activity_status="rerun_transient" if rerun_ok else "transient_infra",
                activity_summary=f"Transient infra failure ({'rerun triggered' if rerun_ok else 'no rerun'}).",
                failure_reason=classification.reason,
                now=ref_now,
            )
        return HealerReport(
            status="rerun_transient" if rerun_ok else "transient_infra",
            repo=clean_repo,
            run_id=rid,
            mode=mode,
            category=classification.category,
            error_signature=signature,
            attempts_in_24h=attempts_24h,
            diagnosis=classification.reason,
            message="Transient infrastructure/network failure; triggered single workflow rerun without code edits."
            if rerun_ok
            else "Transient infrastructure/network failure detected (no code patch applied).",
            rerun_triggered=rerun_ok,
            auto_fixable=False,
            playbook_source="none",
            matched_rule_id=classification.matched_rule,
        )

    # 6. Priority 2: Learned Verified Playbook (`playbooks/<sig>.json`) before calling AI
    verify_fn = verification_runner or (lambda r, files: run_verification_gate(r, files))
    last_patch: PatchResult | None = None
    last_verification: VerificationResult | None = None
    last_edits: list[dict[str, str]] = []
    unified_diff = ""
    used_playbook = False
    playbook_source = "seeded" if seeded_playbook is not None else "none"
    playbook_hint: Mapping[str, Any] | None = None
    retry_feedback: str | None = None

    if existing_playbook is not None:
        pb_solution_type = str(existing_playbook.get("solution_type") or "code_patch")
        if (
            pb_solution_type == "workflow_rerun"
            and mode != "dry_run"
            and healer_cfg.rerun_failed_workflow
            and parsed_log.run_attempt <= 1
        ):
            pb_rerun_ok = _retrigger_workflow_api(
                repo=clean_repo,
                parsed_log=parsed_log,
                token=eff_pat or eff_token,
                http_post=http_post,
            )
            if pb_rerun_ok:
                state = _record_attempt(state, signature=signature, run_id=rid, category=classification.category, outcome="playbook_rerun", now=ref_now)
                _sync_state_up(state_file, state, drive_store)
                try:
                    mem_store.record_playbook_reuse(signature, verified_commit_sha=parsed_log.head_sha, now=ref_now)
                except Exception:
                    pass
                _record_healer_memory_outcome(
                    mem_store,
                    signature=signature,
                    run_id=rid,
                    workflow_name=parsed_log.workflow_name,
                    commit_sha=parsed_log.head_sha,
                    diagnosis=str(existing_playbook.get("root_cause") or classification.reason),
                    attempted_fix_summary="Reused verified workflow_rerun playbook.",
                    modified_files=(),
                    incident_outcome="playbook_applied",
                    activity_status="playbook_applied",
                    activity_summary=f"Applied verified rerun playbook for {signature}.",
                    details={"playbook_reused": True},
                    now=ref_now,
                )
                return HealerReport(
                    status="rerun_transient",
                    repo=clean_repo,
                    run_id=rid,
                    mode=mode,
                    category=classification.category,
                    error_signature=signature,
                    attempts_in_24h=attempts_24h + 1,
                    diagnosis=str(existing_playbook.get("root_cause") or classification.reason),
                    message="Reused verified workflow_rerun playbook and re-triggered workflow.",
                    rerun_triggered=True,
                    playbook_reused=True,
                    auto_fixable=True,
                    playbook_source="learned",
                    matched_rule_id=signature,
                )

        pb_edits = extract_search_replace_edits_from_playbook(existing_playbook)
        if pb_edits:
            try:
                pb_payload = {
                    "diagnosis": str(existing_playbook.get("root_cause") or existing_playbook.get("title") or "Apply verified playbook"),
                    "edits": pb_edits,
                }
                pb_patch = apply_search_replace_patch(root, pb_payload, allow_workflow_edits=False)
                try:
                    pb_ver = verify_fn(root, pb_patch.modified_files)
                except Exception as ver_exc:
                    _git_revert_tracked(root, pb_patch.modified_files, pb_patch)
                    pb_ver = VerificationResult(
                        passed=False,
                        py_compile_ok=False,
                        pytest_ok=False,
                        secret_scan_ok=False,
                        stage_failed="verification_exception",
                        output=scrub_log_text(f"{type(ver_exc).__name__}: {ver_exc}"),
                    )
                if pb_ver.passed:
                    last_patch = pb_patch
                    last_verification = pb_ver
                    last_edits = pb_edits
                    unified_diff = build_unified_diff_from_backups(root, pb_patch.backups)
                    used_playbook = True
                    playbook_source = "learned"
                else:
                    _git_revert_tracked(root, pb_patch.modified_files, pb_patch)
                    playbook_hint = existing_playbook
                    retry_feedback = (
                        "Previously verified playbook failed verification on current code; adapt it cleanly.\n"
                        f"Verification output:\n{pb_ver.output}"
                    )
            except (ProtectedPathError, PatchValidationError) as exc:
                _git_revert_tracked(root, (), None)
                playbook_hint = existing_playbook
                retry_feedback = (
                    f"Previously verified playbook did not match cleanly ({scrub_log_text(str(exc))}); "
                    "use the playbook reference diff & instructions below and adapt search strings to current code."
                )

    # 7. Check AI configuration if playbook did not already solve and verify the failure
    if not used_playbook and not client.is_configured:
        return HealerReport(
            status="no_ai_configured",
            repo=clean_repo,
            run_id=rid,
            mode=mode,
            category=classification.category,
            error_signature=signature,
            attempts_in_24h=attempts_24h,
            diagnosis=classification.reason,
            message="No AI provider API key is configured; skipping self-healing cleanly.",
            auto_fixable=classification.auto_fixable,
            playbook_source=playbook_source,
            matched_rule_id=active_rule_id,
        )

    # 8. Priority 3 (Seeded) & Priority 4 (Unknown) -> LLM patch generation + 3-stage verification
    if not used_playbook:
        file_context = _gather_file_context(
            root,
            parsed_log,
            allow_workflow_edits=False,
            extra_paths=seeded_playbook.target_files if seeded_playbook is not None else (),
        )
        for attempt_idx in range(2):
            try:
                payload = _request_patch_from_llm(
                    llm_client=client,
                    parsed_log=parsed_log,
                    classification=classification,
                    file_context=file_context,
                    retry_feedback=retry_feedback,
                    activity_entries=recent_activity,
                    incident_history=incident_history,
                    playbook_hint=playbook_hint,
                    seeded_playbook=seeded_playbook,
                )
                raw_payload_edits = payload.get("edits") if isinstance(payload, Mapping) else None
                last_edits = [
                    {
                        "path": str(e.get("path") or ""),
                        "search": str(e.get("search") or ""),
                        "replace": str(e.get("replace") or ""),
                    }
                    for e in (raw_payload_edits or [])
                    if isinstance(e, Mapping)
                ]
                last_patch = apply_search_replace_patch(root, payload, allow_workflow_edits=False)
            except (LLMError, ProtectedPathError, PatchValidationError) as exc:
                _git_revert_tracked(root, last_patch.modified_files if last_patch else (), last_patch)
                safe_err = scrub_log_text(str(exc), extra_secrets=[eff_token, eff_pat])
                if attempt_idx == 0 and isinstance(exc, PatchValidationError):
                    retry_feedback = f"Previous patch failed validation: {safe_err}"
                    last_patch = None
                    continue
                alert_status = "not_sent"
                if healer_cfg.notify_gmail_on_escalation and mode != "dry_run":
                    ares = _send_healer_gmail(
                        cfg,
                        subject=f"[{cfg.brand_name} Fix] Patch Rejected: {parsed_log.workflow_name}",
                        body=f"ClipForge Fix could not produce a valid guarded patch for Run #{rid}.\nReason: {safe_err}",
                    )
                    alert_status = ares.status
                if mode != "dry_run":
                    state = _record_attempt(state, signature=signature, run_id=rid, category=classification.category, outcome="patch_rejected", now=ref_now)
                    _sync_state_up(state_file, state, drive_store)
                    _record_healer_memory_outcome(
                        mem_store,
                        signature=signature,
                        run_id=rid,
                        workflow_name=parsed_log.workflow_name,
                        commit_sha=parsed_log.head_sha,
                        diagnosis=safe_err,
                        attempted_fix_summary="AI patch rejected during generation or validation.",
                        modified_files=(),
                        incident_outcome="unfixed",
                        activity_status="patch_rejected",
                        activity_summary=f"Patch rejected for {signature}: {safe_err[:120]}",
                        failure_reason=safe_err,
                        now=ref_now,
                    )
                return HealerReport(
                    status="patch_rejected",
                    repo=clean_repo,
                    run_id=rid,
                    mode=mode,
                    category=classification.category,
                    error_signature=signature,
                    attempts_in_24h=attempts_24h,
                    diagnosis=safe_err,
                    message=f"Patch generation/validation failed: {safe_err}",
                    gmail_alert_status=alert_status,
                    auto_fixable=classification.auto_fixable,
                    playbook_source=playbook_source,
                    matched_rule_id=active_rule_id,
                )

            try:
                last_verification = verify_fn(root, last_patch.modified_files)
            except Exception as ver_exc:
                _git_revert_tracked(root, last_patch.modified_files, last_patch)
                last_verification = VerificationResult(
                    passed=False,
                    py_compile_ok=False,
                    pytest_ok=False,
                    secret_scan_ok=False,
                    stage_failed="verification_exception",
                    output=scrub_log_text(f"{type(ver_exc).__name__}: {ver_exc}"),
                )
            if last_verification.passed:
                unified_diff = build_unified_diff_from_backups(root, last_patch.backups)
                break

            # Failed verification: revert cleanly before retry or final escalation
            _git_revert_tracked(root, last_patch.modified_files, last_patch)
            if attempt_idx == 0:
                retry_feedback = (
                    f"Failed stage: {last_verification.stage_failed}\n"
                    f"Previous edits: {json.dumps([{'path': p} for p in last_patch.modified_files])}\n"
                    f"Verification output:\n{last_verification.output}"
                )
                last_patch = None
                continue

        assert last_patch is not None or last_verification is not None
        if last_verification is None or not last_verification.passed or last_patch is None:
            diag_text = last_patch.diagnosis if last_patch else classification.reason
            ver_dict = last_verification.to_dict() if last_verification else None
            fail_reason = (
                f"Failed stage: {last_verification.stage_failed}"
                if last_verification
                else "Verification did not run"
            )
            alert_body = "\n".join(
                [
                    f"ClipForge Fix verification failed after retry ({clean_repo} / Run #{rid}). All changes reverted.",
                    f"Workflow: {parsed_log.workflow_name}",
                    f"Diagnosis: {diag_text}",
                    f"Failed stage: {last_verification.stage_failed if last_verification else 'unknown'}",
                    "",
                    "Verification Output:",
                    (last_verification.output if last_verification else "")[:3000],
                ]
            )
            alert_status = "not_sent"
            if healer_cfg.notify_gmail_on_escalation and mode != "dry_run":
                alert_status = _send_healer_gmail(
                    cfg,
                    subject=f"[{cfg.brand_name} Fix] Verification Failed: {parsed_log.workflow_name}",
                    body=alert_body,
                ).status
            if mode != "dry_run":
                state = _record_attempt(state, signature=signature, run_id=rid, category=classification.category, outcome="verification_failed", now=ref_now)
                _sync_state_up(state_file, state, drive_store)
                _record_healer_memory_outcome(
                    mem_store,
                    signature=signature,
                    run_id=rid,
                    workflow_name=parsed_log.workflow_name,
                    commit_sha=parsed_log.head_sha,
                    diagnosis=diag_text,
                    attempted_fix_summary="Patch failed 3-stage verification gate and was reverted.",
                    modified_files=last_patch.modified_files if last_patch else (),
                    incident_outcome="verification_failed",
                    activity_status="verification_failed",
                    activity_summary=f"Verification gate failed ({fail_reason}) for {signature}.",
                    failure_reason=fail_reason,
                    now=ref_now,
                )
            return HealerReport(
                status="verification_failed",
                repo=clean_repo,
                run_id=rid,
                mode=mode,
                category=classification.category,
                error_signature=signature,
                attempts_in_24h=attempts_24h,
                diagnosis=diag_text,
                message="Patch failed verification gate after retry and was reverted.",
                verification=ver_dict,
                gmail_alert_status=alert_status,
                auto_fixable=classification.auto_fixable,
                playbook_source=playbook_source,
                matched_rule_id=active_rule_id,
            )

    assert last_patch is not None and last_verification is not None and last_verification.passed

    # 9. Rollout (dry_run vs hybrid vs pr vs auto_push)
    if mode == "dry_run":
        _git_revert_tracked(root, last_patch.modified_files, last_patch)
        return HealerReport(
            status="dry_run_passed",
            repo=clean_repo,
            run_id=rid,
            mode=mode,
            category=classification.category,
            error_signature=signature,
            attempts_in_24h=attempts_24h,
            diagnosis=last_patch.diagnosis,
            message="Dry-run succeeded: patch passed py_compile, pytest, and secret_scan; reverted locally.",
            modified_files=last_patch.modified_files,
            files_changed=last_patch.files_changed,
            changed_lines=last_patch.changed_lines,
            touches_workflows=last_patch.touches_workflows,
            verification=last_verification.to_dict(),
            playbook_reused=used_playbook,
            auto_fixable=classification.auto_fixable,
            playbook_source=playbook_source,
            matched_rule_id=signature if used_playbook else active_rule_id,
        )

    within_hybrid_limits = (
        last_patch.files_changed <= healer_cfg.max_auto_push_files
        and last_patch.changed_lines <= healer_cfg.max_auto_push_changed_lines
        and not last_patch.touches_workflows
    )
    if mode == "pr":
        use_pr = True
    elif mode == "auto_push":
        use_pr = last_patch.touches_workflows and not eff_pat
    else:  # hybrid
        use_pr = not within_hybrid_limits

    rollout_fn = rollout_runner or (
        lambda **kw: _push_and_maybe_pr(
            repo_root=kw["repo_root"],
            repo=kw["repo"],
            parsed_log=kw["parsed_log"],
            patch_result=kw["patch_result"],
            verification=kw["verification"],
            signature=kw["signature"],
            classification=kw["classification"],
            use_pr=kw["use_pr"],
            github_token=eff_token,
            healer_pat=eff_pat,
            rerun_enabled=healer_cfg.rerun_failed_workflow,
            http_post=http_post,
        )
    )

    try:
        outcome, commit_sha, pr_url, rerun_ok = rollout_fn(
            repo_root=root,
            repo=clean_repo,
            parsed_log=parsed_log,
            patch_result=last_patch,
            verification=last_verification,
            signature=signature,
            classification=classification,
            use_pr=use_pr,
        )
    except Exception as exc:
        _git_revert_tracked(root, last_patch.modified_files, last_patch)
        safe_err = scrub_log_text(str(exc), extra_secrets=[eff_token, eff_pat])
        alert_status = "not_sent"
        if healer_cfg.notify_gmail_on_escalation:
            alert_status = _send_healer_gmail(
                cfg,
                subject=f"[{cfg.brand_name} Fix] Rollout Fallback Alert: {parsed_log.workflow_name}",
                body=(
                    f"ClipForge Fix verified a patch for Run #{rid}, but push/PR failed:\n{safe_err}\n\n"
                    f"Diagnosis: {last_patch.diagnosis}\n"
                    f"Files: {', '.join(last_patch.modified_files)}\n"
                    "If the fix touches .github/workflows/, configure HEALER_PAT with workflow scope or apply manually."
                ),
            ).status
        state = _record_attempt(state, signature=signature, run_id=rid, category=classification.category, outcome="rollout_failed", now=ref_now)
        _sync_state_up(state_file, state, drive_store)
        _record_healer_memory_outcome(
            mem_store,
            signature=signature,
            run_id=rid,
            workflow_name=parsed_log.workflow_name,
            commit_sha=parsed_log.head_sha,
            diagnosis=last_patch.diagnosis,
            attempted_fix_summary="Patch passed verification gate but git push/PR rollout failed.",
            modified_files=last_patch.modified_files,
            incident_outcome="unfixed",
            activity_status="rollout_failed",
            activity_summary=f"Rollout failed for verified patch ({safe_err[:120]}).",
            failure_reason=safe_err,
            now=ref_now,
        )
        return HealerReport(
            status="rollout_fallback_alert",
            repo=clean_repo,
            run_id=rid,
            mode=mode,
            category=classification.category,
            error_signature=signature,
            attempts_in_24h=attempts_24h,
            diagnosis=last_patch.diagnosis,
            message=f"Verified patch could not be pushed/PR'd ({safe_err}); reverted and sent alert.",
            modified_files=last_patch.modified_files,
            files_changed=last_patch.files_changed,
            changed_lines=last_patch.changed_lines,
            touches_workflows=last_patch.touches_workflows,
            verification=last_verification.to_dict(),
            gmail_alert_status=alert_status,
            playbook_reused=used_playbook,
            auto_fixable=classification.auto_fixable,
            playbook_source=playbook_source,
            matched_rule_id=signature if used_playbook else active_rule_id,
        )

    state = _record_attempt(
        state,
        signature=signature,
        run_id=rid,
        category=classification.category,
        outcome=outcome,
        now=ref_now,
        commit_sha=commit_sha,
    )
    _sync_state_up(state_file, state, drive_store)

    if used_playbook:
        try:
            mem_store.record_playbook_reuse(
                signature,
                verified_commit_sha=commit_sha or "",
                now=ref_now,
            )
        except Exception as exc:
            logger.debug("Playbook reuse update skipped safely: %s", exc)
    else:
        try:
            verified_test_files = [p for p in last_patch.modified_files if p.startswith("tests/")]
            mem_store.save_verified_playbook(
                error_signature=signature,
                category=classification.category,
                title=f"{parsed_log.exception_type or classification.matched_rule}: {last_patch.diagnosis}"[:120],
                root_cause=last_patch.diagnosis,
                solution_type="code_patch",
                target_files=last_patch.modified_files,
                patch_diff=unified_diff,
                fix_instructions=(
                    f"Root cause: {last_patch.diagnosis}. "
                    f"Update {', '.join(last_patch.modified_files)} following the verified diff and run pytest."
                ),
                verified_commit_sha=commit_sha or parsed_log.head_sha,
                verified_tests=verified_test_files or ["tests/"],
                search_replace_edits=last_edits,
                now=ref_now,
            )
        except Exception as exc:
            logger.debug("Verified playbook save skipped safely: %s", exc)

    _record_healer_memory_outcome(
        mem_store,
        signature=signature,
        run_id=rid,
        workflow_name=parsed_log.workflow_name,
        commit_sha=commit_sha or parsed_log.head_sha,
        diagnosis=last_patch.diagnosis,
        attempted_fix_summary=last_patch.diagnosis,
        modified_files=last_patch.modified_files,
        incident_outcome="playbook_applied" if used_playbook else "ai_fixed",
        activity_status=outcome,
        activity_summary=(
            f"Applied verified playbook ({outcome}) for {signature}."
            if used_playbook
            else f"Verified AI fix ({outcome}) saved new playbook for {signature}."
        ),
        details={
            "playbook_reused": used_playbook,
            "modified_files": last_patch.modified_files,
            "pr_url": pr_url or "",
        },
        now=ref_now,
    )

    alert_status = "not_sent"
    if healer_cfg.notify_gmail_on_fix:
        summary_lines = [
            f"ClipForge Fix applied a verified patch for {clean_repo} (Run #{rid}).",
            f"Workflow: {parsed_log.workflow_name}",
            f"Outcome: {outcome}",
            f"Source: {'Verified Playbook Reuse' if used_playbook else 'New Verified AI Fix'}",
            f"Diagnosis: {last_patch.diagnosis}",
            f"Modified: {', '.join(last_patch.modified_files)} ({last_patch.changed_lines} lines)",
        ]
        if commit_sha:
            summary_lines.append(f"Commit: {commit_sha}")
        if pr_url:
            summary_lines.append(f"Pull Request: {pr_url}")
        if rerun_ok:
            summary_lines.append("Failed workflow has been re-triggered.")
        alert_status = _send_healer_gmail(
            cfg,
            subject=f"[{cfg.brand_name} Fix] {outcome}: {parsed_log.workflow_name}",
            body="\n".join(summary_lines),
        ).status

    return HealerReport(
        status=outcome,
        repo=clean_repo,
        run_id=rid,
        mode=mode,
        category=classification.category,
        error_signature=signature,
        attempts_in_24h=attempts_24h + 1,
        diagnosis=last_patch.diagnosis,
        message=f"ClipForge Fix completed with outcome '{outcome}'.",
        modified_files=last_patch.modified_files,
        files_changed=last_patch.files_changed,
        changed_lines=last_patch.changed_lines,
        touches_workflows=last_patch.touches_workflows,
        commit_sha=commit_sha,
        pr_url=pr_url,
        rerun_triggered=rerun_ok,
        gmail_alert_status=alert_status,
        verification=last_verification.to_dict(),
        playbook_reused=used_playbook,
        auto_fixable=classification.auto_fixable,
        playbook_source=playbook_source,
        matched_rule_id=signature if used_playbook else active_rule_id,
    )
