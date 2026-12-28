"""GitHub Actions log fetcher, traceback extractor, and secret sanitizer for ClipForge Fix."""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

import requests

from clipforge.security import (
    _SENSITIVE_ENV_EXACT,
    _SENSITIVE_ENV_SUBSTRINGS,
    redact_secrets,
    validate_http_url,
)

GITHUB_API_BASE = "https://api.github.com"
MAX_ERROR_TAIL_BYTES = 12288  # ~12 KB bounded tail sent to classifier / LLM

_REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_GHA_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z\s?")
_TRACEBACK_HEADER_RE = re.compile(r"^Traceback \(most recent call last\):\s*$")
_EXCEPTION_LINE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception|Exit|Interrupt|Warning))(?::\s*(.*))?$")
_PY_FILE_LINE_RE = re.compile(r'File\s+"([^"]+)",\s+line\s+(\d+)')
_REPO_REL_LINE_RE = re.compile(
    r"(?<![A-Za-z0-9_./\\-])"
    r"((?:clipforge|scripts|tests|\.github/workflows)/[A-Za-z0-9_./\\-]+|config\.json|requirements\.txt|pyproject\.toml)"
    r"(?::(\d+))?"
)


@dataclass(frozen=True)
class WorkflowRunInfo:
    """Metadata for a GitHub Actions workflow run."""

    run_id: int
    workflow_name: str
    workflow_id: int | None = None
    head_branch: str = "main"
    head_sha: str = ""
    conclusion: str = "failure"
    event: str = "schedule"
    html_url: str = ""
    run_attempt: int = 1


@dataclass(frozen=True)
class ReferencedLocation:
    """Repository-relative file path and optional line number referenced in logs."""

    path: str
    line: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ParsedFailureLog:
    """Sanitized, structured summary of a failed GitHub Actions workflow run."""

    repo: str
    run_id: int
    workflow_name: str
    workflow_id: int | None = None
    head_branch: str = "main"
    head_sha: str = ""
    html_url: str = ""
    run_attempt: int = 1
    failed_jobs: list[str] = field(default_factory=list)
    failed_steps: list[str] = field(default_factory=list)
    tracebacks: list[str] = field(default_factory=list)
    exception_type: str = ""
    exception_message: str = ""
    referenced_files: list[ReferencedLocation] = field(default_factory=list)
    error_tail: str = ""
    sanitized_full_excerpt: str = ""
    raw_log_bytes: int = 0

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["referenced_files"] = [loc.to_dict() for loc in self.referenced_files]
        return data


def validate_repo_slug(repo: str) -> str:
    """Validate owner/repo format to prevent URL path injection."""
    cleaned = str(repo or "").strip()
    if not _REPO_SLUG_RE.match(cleaned):
        raise ValueError(f"Invalid GitHub repository slug '{repo}' (expected owner/repo).")
    return cleaned


def collect_env_secrets(environ: Mapping[str, str] | None = None) -> list[str]:
    """Collect sensitive environment variable values so they are scrubbed before LLM calls."""
    env = os.environ if environ is None else environ
    secrets: list[str] = []
    for key, value in env.items():
        if not value or len(value.strip()) < 4:
            continue
        upper = key.upper()
        if (
            upper in _SENSITIVE_ENV_EXACT
            or key in _SENSITIVE_ENV_EXACT
            or any(marker in upper for marker in _SENSITIVE_ENV_SUBSTRINGS)
        ):
            secrets.append(value.strip())
    return secrets


_JSON_CREDENTIAL_FIELD_RE = re.compile(
    r"(?i)"
    r"([\"']?"
    r"(?:access_token|refresh_token|id_token|client_secret|api_key|apikey|"
    r"app_password|password|passwd|secret|private_key|ssh_key|auth_token|"
    r"oauth_token|bearer_token|session_token|token|authorization|x-api-key|x-goog-api-key)"
    r"[\"']?\s*[:=]\s*)"
    r"(?:\"([^\"]*)\"|'([^']*)'|([^\s,}\]]+))"
)


def scrub_log_text(
    text: str | None,
    *,
    extra_secrets: Iterable[str | None] = (),
    environ: Mapping[str, str] | None = None,
) -> str:
    """Scrub API keys, OAuth tokens, passwords, JSON secret fields, and env values from log text."""
    if not text:
        return ""
    combined_secrets = [*collect_env_secrets(environ), *extra_secrets]
    cleaned = redact_secrets(text, extra_secrets=combined_secrets)
    # Scrub JSON/dict/key-value credential fields even when values lack known token prefixes.
    def _mask_json_field(match: re.Match[str]) -> str:
        prefix = match.group(1)
        if match.group(2) is not None:
            return f'{prefix}"[REDACTED]"'
        if match.group(3) is not None:
            return f"{prefix}'[REDACTED]'"
        return f"{prefix}[REDACTED]"

    cleaned = _JSON_CREDENTIAL_FIELD_RE.sub(_mask_json_field, cleaned)
    # Scrub Azure SAS / signed query parameters that can appear in GitHub log redirect URLs.
    cleaned = re.sub(r"([?&](?:sig|se|sp|sv|sr|skoid|sktid|skt|ske|sks|skv)=)[^&\s'\"]+", r"\1[REDACTED]", cleaned)
    return cleaned


def _strip_log_noise(line: str) -> str:
    no_ansi = _ANSI_ESCAPE_RE.sub("", line)
    return _GHA_TIMESTAMP_RE.sub("", no_ansi)


def _normalize_repo_path(raw_path: str, repo_root: Path | None = None) -> str | None:
    """Normalize an absolute runner/local path or relative path to repo-relative POSIX format."""
    norm = str(raw_path or "").strip().replace("\\", "/")
    if not norm:
        return None
    while norm.startswith("./"):
        norm = norm[2:]

    if repo_root is not None:
        root_posix = repo_root.resolve().as_posix().rstrip("/") + "/"
        if norm.lower().startswith(root_posix.lower()):
            norm = norm[len(root_posix) :]

    # Strip GitHub Actions / generic workspace prefixes before known ClipForge roots
    for marker in ("/clipforge/", "/scripts/", "/tests/", "/.github/workflows/"):
        idx = norm.find(marker)
        if idx >= 0:
            norm = norm[idx + 1 :]
            break

    for root_file in ("config.json", "requirements.txt", "pyproject.toml"):
        if norm == root_file or norm.endswith(f"/{root_file}"):
            return root_file

    if norm.startswith(("clipforge/", "scripts/", "tests/", ".github/workflows/")):
        return norm
    return None


def extract_tracebacks(text: str) -> list[str]:
    """Extract Python traceback blocks from sanitized log text."""
    lines = [_strip_log_noise(ln) for ln in text.splitlines()]
    blocks: list[str] = []
    i = 0
    while i < len(lines):
        if _TRACEBACK_HEADER_RE.match(lines[i].strip()):
            block = [lines[i]]
            j = i + 1
            while j < len(lines):
                raw_ln = lines[j]
                stripped = raw_ln.strip()
                if not stripped:
                    break
                if stripped.startswith("##["):
                    break
                block.append(raw_ln)
                if not raw_ln.startswith((" ", "\t")) and _EXCEPTION_LINE_RE.match(stripped):
                    j += 1
                    break
                j += 1
            blocks.append("\n".join(block))
            i = j
            continue
        i += 1
    return blocks


def extract_referenced_files(
    text: str,
    repo_root: Path | None = None,
) -> list[ReferencedLocation]:
    """Extract deduplicated repository-relative file paths and line numbers from logs."""
    found: list[ReferencedLocation] = []
    seen: set[tuple[str, int | None]] = set()

    for raw_line in text.splitlines():
        line = _strip_log_noise(raw_line)
        for match in _PY_FILE_LINE_RE.finditer(line):
            rel = _normalize_repo_path(match.group(1), repo_root=repo_root)
            if rel:
                line_no = int(match.group(2))
                key = (rel, line_no)
                if key not in seen:
                    seen.add(key)
                    found.append(ReferencedLocation(path=rel, line=line_no))

        for match in _REPO_REL_LINE_RE.finditer(line):
            rel = _normalize_repo_path(match.group(1), repo_root=repo_root)
            if rel:
                line_no = int(match.group(2)) if match.group(2) else None
                key = (rel, line_no)
                if key not in seen:
                    seen.add(key)
                    found.append(ReferencedLocation(path=rel, line=line_no))

    return found


def extract_exception_info(tracebacks: Sequence[str], text: str) -> tuple[str, str]:
    """Return (exception_type, exception_message) from tracebacks or error lines."""
    for tb in reversed(tracebacks):
        for ln in reversed(tb.splitlines()):
            stripped = ln.strip()
            m = _EXCEPTION_LINE_RE.match(stripped)
            if m:
                return m.group(1), (m.group(2) or "").strip()

    for raw_ln in reversed(text.splitlines()):
        stripped = _strip_log_noise(raw_ln).strip()
        if stripped.startswith("##[error]"):
            stripped = stripped[len("##[error]") :].strip()
        m = _EXCEPTION_LINE_RE.match(stripped)
        if m:
            return m.group(1), (m.group(2) or "").strip()
        if stripped.startswith(("E   ", "ERROR:", "FAILED ")):
            return "TestOrCommandFailure", stripped[:240]

    return "", ""


def bound_error_tail(text: str, max_bytes: int = MAX_ERROR_TAIL_BYTES) -> str:
    """Build a bounded (~12 KB) excerpt preserving ##[error] lines, tracebacks, and log tail."""
    cleaned_lines = [_strip_log_noise(ln) for ln in text.splitlines()]
    cleaned_text = "\n".join(cleaned_lines).strip()
    if not cleaned_text:
        return ""

    encoded = cleaned_text.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return cleaned_text

    # Prioritize explicit ##[error] lines and tracebacks, then fill remaining budget with tail.
    priority_parts: list[str] = []
    error_markers = [ln for ln in cleaned_lines if "##[error]" in ln or ln.lstrip().startswith("FAILED ")]
    if error_markers:
        priority_parts.append("=== Error Markers ===\n" + "\n".join(error_markers[-25:]))

    tracebacks = extract_tracebacks(cleaned_text)
    if tracebacks:
        priority_parts.append("=== Tracebacks ===\n" + "\n\n".join(tracebacks[-3:]))

    header = "\n\n".join(priority_parts).strip()
    header_bytes = header.encode("utf-8", errors="replace")
    if len(header_bytes) >= max_bytes:
        return header_bytes[-max_bytes:].decode("utf-8", errors="ignore")

    remaining = max_bytes - len(header_bytes) - 32
    if remaining <= 256:
        return header

    tail_prefix = "\n\n=== Log Tail ===\n"
    tail_bytes = encoded[-remaining:]
    tail_str = tail_bytes.decode("utf-8", errors="ignore")
    # Drop partial first line when sliced mid-line
    if "\n" in tail_str:
        tail_str = tail_str.split("\n", 1)[1]
    return f"{header}{tail_prefix}{tail_str}".strip()


def parse_log_text(
    raw_log: str,
    *,
    repo: str,
    run_id: int,
    run_info: WorkflowRunInfo | None = None,
    failed_jobs: Sequence[str] = (),
    failed_steps: Sequence[str] = (),
    extra_secrets: Iterable[str | None] = (),
    environ: Mapping[str, str] | None = None,
    repo_root: Path | None = None,
    max_bytes: int = MAX_ERROR_TAIL_BYTES,
) -> ParsedFailureLog:
    """Scrub secrets from raw log text and extract structured failure context."""
    raw_bytes = len((raw_log or "").encode("utf-8", errors="replace"))
    sanitized = scrub_log_text(raw_log, extra_secrets=extra_secrets, environ=environ)
    tracebacks = extract_tracebacks(sanitized)
    exc_type, exc_msg = extract_exception_info(tracebacks, sanitized)
    referenced = extract_referenced_files(sanitized, repo_root=repo_root)
    error_tail = bound_error_tail(sanitized, max_bytes=max_bytes)

    info = run_info or WorkflowRunInfo(run_id=run_id, workflow_name="unknown")
    return ParsedFailureLog(
        repo=repo,
        run_id=int(run_id),
        workflow_name=info.workflow_name,
        workflow_id=info.workflow_id,
        head_branch=info.head_branch,
        head_sha=info.head_sha,
        html_url=info.html_url,
        run_attempt=info.run_attempt,
        failed_jobs=list(failed_jobs),
        failed_steps=list(failed_steps),
        tracebacks=tracebacks,
        exception_type=exc_type,
        exception_message=exc_msg,
        referenced_files=referenced,
        error_tail=error_tail,
        sanitized_full_excerpt=error_tail,
        raw_log_bytes=raw_bytes,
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


def _fetch_job_log_text(
    *,
    repo: str,
    job_id: int,
    token: str | None,
    http_get: Callable[..., Any],
    timeout_seconds: int,
) -> str:
    url = validate_http_url(f"{GITHUB_API_BASE}/repos/{repo}/actions/jobs/{int(job_id)}/logs")
    resp = http_get(
        url,
        headers=_github_headers(token),
        timeout=timeout_seconds,
        allow_redirects=False,
    )
    status = getattr(resp, "status_code", 200)
    if status in (301, 302, 303, 307, 308):
        location = (getattr(resp, "headers", {}) or {}).get("Location") or (
            getattr(resp, "headers", {}) or {}
        ).get("location")
        if not location:
            return ""
        redirect_url = validate_http_url(str(location), require_https=True)
        # Never forward GitHub Authorization header to external log blob storage
        blob_resp = http_get(redirect_url, timeout=timeout_seconds)
        blob_resp.raise_for_status()
        return str(getattr(blob_resp, "text", "") or "")
    resp.raise_for_status()
    return str(getattr(resp, "text", "") or "")


def fetch_failed_run_logs(
    *,
    repo: str,
    run_id: int,
    github_token: str | None = None,
    http_get: Callable[..., Any] | None = None,
    timeout_seconds: int = 30,
    max_jobs: int = 3,
    extra_secrets: Iterable[str | None] = (),
    repo_root: Path | None = None,
    max_bytes: int = MAX_ERROR_TAIL_BYTES,
) -> ParsedFailureLog:
    """Fetch failed GitHub Actions job logs via REST API, scrub secrets, and parse."""
    clean_repo = validate_repo_slug(repo)
    rid = int(run_id)
    if rid <= 0:
        raise ValueError(f"Invalid GitHub Actions run_id: {run_id}")

    token = (github_token if github_token is not None else os.getenv("GITHUB_TOKEN", "")).strip() or None
    get_fn = http_get or requests.get
    headers = _github_headers(token)
    secrets_to_scrub = [token, *extra_secrets]

    run_url = validate_http_url(f"{GITHUB_API_BASE}/repos/{clean_repo}/actions/runs/{rid}")
    run_resp = get_fn(run_url, headers=headers, timeout=timeout_seconds)
    run_resp.raise_for_status()
    run_data = run_resp.json() or {}

    run_info = WorkflowRunInfo(
        run_id=rid,
        workflow_name=str(run_data.get("name") or "unknown"),
        workflow_id=int(run_data["workflow_id"]) if run_data.get("workflow_id") is not None else None,
        head_branch=str(run_data.get("head_branch") or "main"),
        head_sha=str(run_data.get("head_sha") or ""),
        conclusion=str(run_data.get("conclusion") or "failure"),
        event=str(run_data.get("event") or "schedule"),
        html_url=str(run_data.get("html_url") or ""),
        run_attempt=int(run_data.get("run_attempt") or 1),
    )

    jobs_url = validate_http_url(
        f"{GITHUB_API_BASE}/repos/{clean_repo}/actions/runs/{rid}/jobs?per_page=100"
    )
    jobs_resp = get_fn(jobs_url, headers=headers, timeout=timeout_seconds)
    jobs_resp.raise_for_status()
    jobs_data = jobs_resp.json() or {}
    all_jobs = jobs_data.get("jobs") or []

    failed_job_objs: list[dict[str, Any]] = []
    failed_steps: list[str] = []
    for job in all_jobs:
        if not isinstance(job, dict):
            continue
        j_concl = str(job.get("conclusion") or "").lower()
        steps = [s for s in (job.get("steps") or []) if isinstance(s, dict)]
        job_bad_steps = [
            str(s.get("name") or "unnamed-step")
            for s in steps
            if str(s.get("conclusion") or "").lower() in {"failure", "timed_out"}
        ]
        if j_concl in {"failure", "timed_out"} or job_bad_steps:
            failed_job_objs.append(job)
            for step_name in job_bad_steps:
                if step_name not in failed_steps:
                    failed_steps.append(step_name)

    if not failed_job_objs and all_jobs:
        failed_job_objs = [j for j in all_jobs if isinstance(j, dict)][:max_jobs]

    failed_jobs = [str(j.get("name") or f"job-{j.get('id')}") for j in failed_job_objs]
    log_sections: list[str] = []
    for job in failed_job_objs[:max_jobs]:
        jid = job.get("id")
        if jid is None:
            continue
        jname = str(job.get("name") or jid)
        try:
            jtext = _fetch_job_log_text(
                repo=clean_repo,
                job_id=int(jid),
                token=token,
                http_get=get_fn,
                timeout_seconds=timeout_seconds,
            )
            if jtext.strip():
                log_sections.append(f"=== Job: {jname} ===\n{jtext}")
        except Exception as exc:
            safe_exc = scrub_log_text(str(exc), extra_secrets=secrets_to_scrub)
            log_sections.append(f"=== Job: {jname} (log fetch error: {safe_exc}) ===")

    combined_raw = "\n\n".join(log_sections)
    return parse_log_text(
        combined_raw,
        repo=clean_repo,
        run_id=rid,
        run_info=run_info,
        failed_jobs=failed_jobs,
        failed_steps=failed_steps,
        extra_secrets=secrets_to_scrub,
        repo_root=repo_root,
        max_bytes=max_bytes,
    )
