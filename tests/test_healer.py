"""Unit and integration tests for ClipForge Fix (self-healing CI bug fixer)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import yaml

from clipforge.ai.client import AIConfig, UniversalLLMClient
from clipforge.cli import main as cli_main
from clipforge.config import GmailAlertConfig, HealerConfig, load_config
from clipforge.healer.agent import (
    VerificationResult,
    compute_error_signature,
    heal_failed_run,
    run_verification_gate,
)
from clipforge.healer.classifier import (
    AUTH_OR_CONFIG_ERROR,
    CODE_BUG,
    DEPENDENCY_OR_YTDLP_ERROR,
    HUMAN_ACTION_REQUIRED,
    TRANSIENT_INFRA,
    classify_failure,
)
from clipforge.healer.log_parser import fetch_failed_run_logs, parse_log_text
from clipforge.healer.memory import (
    MAX_ACTIVITY_LOG_ENTRIES,
    HealerMemoryStore,
    record_repo_activity,
)
from clipforge.healer.patcher import (
    PatchValidationError,
    ProtectedPathError,
    apply_search_replace_patch,
    is_allowed_path,
    is_protected_path,
)


def _make_mini_repo(tmp_path: Path, *, with_git: bool = False) -> Path:
    (tmp_path / "clipforge" / "scanner").mkdir(parents=True)
    (tmp_path / "clipforge" / "healer").mkdir(parents=True)
    (tmp_path / "scripts").mkdir(parents=True)
    (tmp_path / "tests").mkdir(parents=True)
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / "reeeee").mkdir(parents=True)

    (tmp_path / "clipforge" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "clipforge" / "security.py").write_text("# protected\n", encoding="utf-8")
    (tmp_path / "clipforge" / "healer" / "agent.py").write_text("# protected\n", encoding="utf-8")
    (tmp_path / "clipforge" / "scanner" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "clipforge" / "scanner" / "demo.py").write_text(
        "def divide_clips(total: int, count: int) -> float:\n"
        "    return total / count\n",
        encoding="utf-8",
    )
    (tmp_path / "scripts" / "secret_scan.py").write_text(
        "import sys\nprint('ok')\nsys.exit(0)\n",
        encoding="utf-8",
    )
    (tmp_path / "tests" / "test_demo.py").write_text(
        "from clipforge.scanner.demo import divide_clips\n\n"
        "def test_divide() -> None:\n"
        "    assert divide_clips(10, 2) == 5.0\n",
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text("GEMINI_API_KEY=secret\n", encoding="utf-8")
    (tmp_path / "reeeee" / "keys.txt").write_text("secret\n", encoding="utf-8")
    (tmp_path / ".github" / "workflows" / "clipforge-fix.yml").write_text("name: fix\n", encoding="utf-8")
    (tmp_path / "config.json").write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "healer": {
                    "enabled": True,
                    "mode": "hybrid",
                    "max_attempts_per_error": 2,
                    "max_auto_push_files": 3,
                    "max_auto_push_changed_lines": 120,
                    "state_file": str(tmp_path / "temp" / "healer_state.json"),
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    if with_git:
        subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True, capture_output=True)
        subprocess.run(
            ["git", "add", "clipforge", "scripts", "tests", "config.json"],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )
        subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)
    return tmp_path


def _mock_llm_client(responses: list[dict[str, Any]]) -> tuple[UniversalLLMClient, list[str]]:
    prompts_seen: list[str] = []
    queue = list(responses)

    def _fake_post(url: str, headers: dict, json: dict, timeout: int) -> MagicMock:  # noqa: A002
        prompts_seen.append(str(json["messages"][-1]["content"]))
        payload = queue.pop(0)
        resp = MagicMock()
        resp.status_code = 200
        resp.text = "{}"
        resp.json.return_value = {"choices": [{"message": {"content": __import__("json").dumps(payload)}}]}
        resp.raise_for_status.return_value = None
        return resp

    client = UniversalLLMClient(
        AIConfig(provider="openai", api_key="sk-" + "TestMockKey1234567890", model="gpt-4o-mini"),
        http_post=_fake_post,
        sleep_fn=lambda _: None,
    )
    return client, prompts_seen


def test_log_fetching_parsing_and_secret_scrubbing(monkeypatch: pytest.MonkeyPatch) -> None:
    secret_gh = "ghp_" + "AbCdEf1234567890GhIjKlMnOpQrStUv"
    secret_google = "AIza" + "SyFakeSecretKeyValue1234567890"
    secret_gmail = "super-secret-gmail-app-pw"
    monkeypatch.setenv("GMAIL_APP_PASSWORD", secret_gmail)

    def _fake_http_get(url: str, headers: dict | None = None, timeout: int = 30, allow_redirects: bool = True) -> MagicMock:
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        if url.endswith("/actions/runs/42"):
            resp.status_code = 200
            resp.json.return_value = {
                "id": 42,
                "name": "ClipForge Daily Edit Window (5 AM)",
                "workflow_id": 777,
                "head_branch": "main",
                "head_sha": "abc123",
                "conclusion": "failure",
                "event": "schedule",
                "html_url": "https://github.com/org/repo/actions/runs/42",
                "run_attempt": 1,
            }
            return resp
        if url.endswith("/jobs/9001/logs"):
            resp.status_code = 302
            resp.headers = {"Location": "https://pipelines.actions.githubusercontent.com/logs/1?sig=SecretSasSig123"}
            return resp
        if "/jobs?" in url:
            resp.status_code = 200
            resp.json.return_value = {
                "jobs": [
                    {
                        "id": 9001,
                        "name": "stage1-ingest",
                        "conclusion": "failure",
                        "steps": [{"name": "Run stage1", "conclusion": "failure"}],
                    }
                ]
            }
            return resp
        if "pipelines.actions.githubusercontent.com" in url:
            # Ensure Authorization header was NOT forwarded to Azure blob redirect
            assert headers is None or "Authorization" not in headers
            resp.status_code = 200
            resp.text = (
                "2026-12-26T05:00:01Z Starting step\n"
                f"2026-12-26T05:00:02Z Debug token={secret_gh} api_key={secret_google} pw={secret_gmail}\n"
                "2026-12-26T05:00:03Z Traceback (most recent call last):\n"
                '  File "/home/runner/work/ClipForge/ClipForge/clipforge/scanner/demo.py", line 2, in divide_clips\n'
                "    return total / count\n"
                "ZeroDivisionError: division by zero\n"
                "##[error]Process completed with exit code 1.\n"
            )
            return resp
        raise AssertionError(f"Unexpected URL: {url}")

    parsed = fetch_failed_run_logs(
        repo="example-org/clipforge-private",
        run_id=42,
        github_token=secret_gh,
        http_get=_fake_http_get,
    )

    assert parsed.workflow_name == "ClipForge Daily Edit Window (5 AM)"
    assert parsed.failed_jobs == ["stage1-ingest"]
    assert parsed.failed_steps == ["Run stage1"]
    assert parsed.exception_type == "ZeroDivisionError"
    assert parsed.referenced_files[0].path == "clipforge/scanner/demo.py"
    assert parsed.referenced_files[0].line == 2
    assert len(parsed.error_tail.encode("utf-8")) <= 12288

    # All secrets must be scrubbed before reaching any LLM
    for leaked in (secret_gh, secret_google, secret_gmail):
        assert leaked not in parsed.error_tail
        assert leaked not in parsed.sanitized_full_excerpt
    assert "[REDACTED]" in parsed.error_tail


def test_failure_classification_auth_vs_dep_vs_transient_vs_code() -> None:
    auth_log = parse_log_text(
        "google.auth.exceptions.RefreshError: ('invalid_grant: Token has been expired or revoked.')",
        repo="org/repo",
        run_id=1,
    )
    auth_cls = classify_failure(auth_log)
    assert auth_cls.category == HUMAN_ACTION_REQUIRED
    assert auth_cls.auto_fixable is False
    assert auth_cls.should_patch is False
    assert auth_cls.should_alert is True
    assert auth_cls.remediation_steps

    bot_log = parse_log_text(
        "ERROR: [youtube] Sign in to confirm you're not a bot. Use --cookies-from-browser",
        repo="org/repo",
        run_id=2,
    )
    bot_cls = classify_failure(bot_log)
    assert bot_cls.category == HUMAN_ACTION_REQUIRED
    assert bot_cls.auto_fixable is False

    dep_log = parse_log_text(
        "yt_dlp.utils.ExtractorError: Unable to extract JS player URL",
        repo="org/repo",
        run_id=3,
    )
    dep_cls = classify_failure(dep_log)
    assert dep_cls.category == DEPENDENCY_OR_YTDLP_ERROR
    assert dep_cls.should_patch is True

    net_log = parse_log_text(
        "requests.exceptions.ReadTimeout: HTTPSConnectionPool(host='api.github.com'): Read timed out.",
        repo="org/repo",
        run_id=4,
    )
    net_cls = classify_failure(net_log)
    assert net_cls.category == TRANSIENT_INFRA
    assert net_cls.should_rerun is True

    bug_log = parse_log_text(
        'File "clipforge/scanner/demo.py", line 2\nKeyError: \'items\'',
        repo="org/repo",
        run_id=5,
    )
    bug_cls = classify_failure(bug_log)
    assert bug_cls.category == CODE_BUG
    assert bug_cls.should_patch is True


def test_auth_error_skips_patching_and_sends_gmail_alert(tmp_path: Path) -> None:
    repo_root = _make_mini_repo(tmp_path)
    cfg = load_config(repo_root / "config.json")
    cfg = replace(
        cfg,
        gmail_alert=GmailAlertConfig(
            email="bot@example.com",
            app_password="app-pw-value",
            to_email="owner@example.com",
        ),
    )

    llm_client, prompts = _mock_llm_client([])
    sent_alerts: list[tuple[str, str]] = []

    def _fake_send_gmail(gmail_cfg: object, message: str, **kwargs: object) -> Any:
        sent_alerts.append((str(kwargs.get("subject") or ""), message))
        from clipforge.scheduler.alerts import GmailAlertResult

        return GmailAlertResult(sent=True, dry_run=False, aged_count=0, message=message, status="sent")

    with patch("clipforge.healer.agent.send_gmail_alert", side_effect=_fake_send_gmail):
        report = heal_failed_run(
            cfg=cfg,
            repo="example-org/clipforge-private",
            run_id=101,
            repo_root=repo_root,
            raw_log_override="google.auth.exceptions.RefreshError: invalid_grant: Token has been expired or revoked.",
            run_info_override={"workflow_name": "ClipForge Upload Scheduler (7 AM, 10-Min Cadence)"},
            llm_client=llm_client,
        )

    assert report.status == "human_action_required"
    assert report.category == HUMAN_ACTION_REQUIRED
    assert report.auto_fixable is False
    assert report.files_changed == 0
    assert report.gmail_alert_status == "sent"
    assert prompts == []  # LLM never called to edit code
    assert len(sent_alerts) == 1
    assert "Never automates logins" in sent_alerts[0][1] or "never automates logins" in sent_alerts[0][1].lower()


def test_protected_paths_hard_blocked_and_search_replace_validation(tmp_path: Path) -> None:
    repo_root = _make_mini_repo(tmp_path)

    blocked_targets = [
        ".env",
        ".env.production",
        "web/.env.local",
        "reeeee/keys.txt",
        "my_keys.txt",
        "credentials.json",
        "credentials_prod.json",
        "token.json",
        "youtube_token.json",
        "cookies.txt",
        "yt.cookies.txt",
        "scripts/secret_scan.py",
        ".github/workflows/clipforge-fix.yml",
        "clipforge/healer/agent.py",
        "clipforge/healer/patcher.py",
        "clipforge/security.py",
        "../outside.py",
        "web/src/App.tsx",
    ]
    for path in blocked_targets:
        assert is_allowed_path(path) is False
        with pytest.raises(ProtectedPathError):
            apply_search_replace_patch(
                repo_root,
                {"diagnosis": "bad", "edits": [{"path": path, "search": "a", "replace": "b"}]},
            )

    assert is_protected_path("clipforge/scanner/demo.py") is False
    assert is_allowed_path("clipforge/scanner/demo.py") is True

    # Non-matching search block rejected
    with pytest.raises(PatchValidationError, match="not found"):
        apply_search_replace_patch(
            repo_root,
            {
                "diagnosis": "missing snippet",
                "edits": [{"path": "clipforge/scanner/demo.py", "search": "nonexistent()", "replace": "x()"}],
            },
        )

    # Ambiguous search block rejected
    (repo_root / "clipforge" / "scanner" / "dup.py").write_text("x = 1\nx = 1\n", encoding="utf-8")
    with pytest.raises(PatchValidationError, match="Ambiguous"):
        apply_search_replace_patch(
            repo_root,
            {
                "diagnosis": "ambiguous",
                "edits": [{"path": "clipforge/scanner/dup.py", "search": "x = 1", "replace": "x = 2"}],
            },
        )


def test_infinite_loop_lock_blocks_third_attempt_in_24h(tmp_path: Path) -> None:
    repo_root = _make_mini_repo(tmp_path, with_git=True)
    cfg = load_config(repo_root / "config.json")
    cfg = replace(
        cfg,
        healer=replace(cfg.healer, max_attempts_per_error=2),
        gmail_alert=GmailAlertConfig(email="bot@example.com", app_password="pw"),
    )
    now_utc = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    log_text = (
        "Traceback (most recent call last):\n"
        '  File "clipforge/scanner/demo.py", line 2, in divide_clips\n'
        "    return total / count\n"
        "ZeroDivisionError: division by zero\n"
    )
    parsed = parse_log_text(log_text, repo="org/repo", run_id=200)
    cls = classify_failure(parsed)
    sig = compute_error_signature(parsed, cls)

    # Attempt 1 in state file, Attempt 2 in git commit history -> total 2 in 24h!
    cfg.healer.state_file.parent.mkdir(parents=True, exist_ok=True)
    cfg.healer.state_file.write_text(
        json.dumps(
            {
                "attempts": [
                    {
                        "signature": sig,
                        "run_id": 198,
                        "category": CODE_BUG,
                        "outcome": "auto_pushed",
                        "timestamp": (now_utc - timedelta(hours=3)).isoformat(),
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    subprocess.run(
        [
            "git",
            "commit",
            "--allow-empty",
            "-m",
            f"[clipforge-fix] prior attempt\n\nHealer-Signature: {sig}\nRun-ID: 199",
        ],
        cwd=repo_root,
        check=True,
        capture_output=True,
    )

    llm_client, prompts = _mock_llm_client([])
    alerts: list[str] = []

    def _fake_send(*_args: object, **kwargs: object) -> Any:
        alerts.append(str(kwargs.get("subject") or ""))
        from clipforge.scheduler.alerts import GmailAlertResult

        return GmailAlertResult(sent=True, dry_run=False, aged_count=0, message="locked", status="sent")

    with patch("clipforge.healer.agent.send_gmail_alert", side_effect=_fake_send):
        report = heal_failed_run(
            cfg=cfg,
            repo="org/repo",
            run_id=200,
            repo_root=repo_root,
            raw_log_override=log_text,
            llm_client=llm_client,
            now=now_utc,
        )

    assert report.status == "loop_locked"
    assert report.attempts_in_24h == 2
    assert prompts == []
    assert len(alerts) == 1
    assert "Loop Lock" in alerts[0]


def test_verification_gate_reverts_on_failure_and_succeeds_on_retry(tmp_path: Path) -> None:
    repo_root = _make_mini_repo(tmp_path, with_git=True)
    cfg = load_config(repo_root / "config.json")
    cfg = replace(cfg, gmail_alert=GmailAlertConfig(email="bot@example.com", app_password="pw"))

    demo_path = repo_root / "clipforge" / "scanner" / "demo.py"
    original_src = demo_path.read_text(encoding="utf-8")

    # Case A: Both attempts fail pytest -> must revert cleanly & send Gmail alert
    llm_fail, _ = _mock_llm_client(
        [
            {
                "diagnosis": "bad fix 1",
                "edits": [
                    {
                        "path": "clipforge/scanner/demo.py",
                        "search": "    return total / count",
                        "replace": "    return 0.0 if count == 0 else total / count + 1",
                    }
                ],
            },
            {
                "diagnosis": "bad fix 2",
                "edits": [
                    {
                        "path": "clipforge/scanner/demo.py",
                        "search": "    return total / count",
                        "replace": "    return 0.0 if count == 0 else total / count + 2",
                    }
                ],
            },
        ]
    )

    fail_alerts: list[str] = []

    def _fake_fail_gmail(*_args: object, **kwargs: object) -> Any:
        fail_alerts.append(str(kwargs.get("subject") or ""))
        from clipforge.scheduler.alerts import GmailAlertResult

        return GmailAlertResult(sent=True, dry_run=False, aged_count=0, message="fail", status="sent")

    with patch("clipforge.healer.agent.send_gmail_alert", side_effect=_fake_fail_gmail):
        rep_fail = heal_failed_run(
            cfg=cfg,
            repo="org/repo",
            run_id=301,
            repo_root=repo_root,
            raw_log_override='File "clipforge/scanner/demo.py", line 2\nZeroDivisionError: division by zero',
            llm_client=llm_fail,
            verification_runner=lambda r, files: run_verification_gate(r, files),
        )

    assert rep_fail.status == "verification_failed"
    assert demo_path.read_text(encoding="utf-8") == original_src
    assert len(fail_alerts) == 1

    # Case B: Attempt 1 fails pytest, Attempt 2 receives failure output & passes!
    llm_retry, prompts_retry = _mock_llm_client(
        [
            {
                "diagnosis": "broken attempt",
                "edits": [
                    {
                        "path": "clipforge/scanner/demo.py",
                        "search": "    return total / count",
                        "replace": "    return 999.0",
                    }
                ],
            },
            {
                "diagnosis": "guard count == 0",
                "edits": [
                    {
                        "path": "clipforge/scanner/demo.py",
                        "search": "    return total / count",
                        "replace": "    return 0.0 if count == 0 else total / count",
                    }
                ],
            },
        ]
    )

    rep_ok = heal_failed_run(
        cfg=cfg,
        repo="org/repo",
        run_id=302,
        mode_override="dry_run",
        repo_root=repo_root,
        raw_log_override='File "clipforge/scanner/demo.py", line 2\nZeroDivisionError: division by zero',
        llm_client=llm_retry,
        verification_runner=lambda r, files: run_verification_gate(r, files),
    )

    assert rep_ok.status == "dry_run_passed"
    assert len(prompts_retry) == 2
    assert "PREVIOUS PATCH FAILED VERIFICATION" in prompts_retry[1]
    assert "test_divide" in prompts_retry[1] or "pytest" in prompts_retry[1].lower()
    # dry_run reverts working tree after passing verification
    assert demo_path.read_text(encoding="utf-8") == original_src


def test_hybrid_rollout_auto_push_vs_pr_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo_root = _make_mini_repo(tmp_path, with_git=True)
    cfg = load_config(repo_root / "config.json")

    # Small patch (1 file, <=120 lines) -> hybrid chooses auto_push (use_pr=False)
    llm_small, _ = _mock_llm_client(
        [
            {
                "diagnosis": "handle zero count",
                "edits": [
                    {
                        "path": "clipforge/scanner/demo.py",
                        "search": "    return total / count",
                        "replace": "    return 0.0 if count == 0 else total / count",
                    }
                ],
            }
        ]
    )
    rollout_calls: list[dict[str, Any]] = []

    def _fake_rollout(**kw: Any) -> tuple[str, str | None, str | None, bool]:
        rollout_calls.append(kw)
        if kw["use_pr"]:
            return "pr_opened", "sha_pr", "https://github.com/org/repo/pull/99", False
        return "auto_pushed", "sha_push", None, True

    rep_small = heal_failed_run(
        cfg=cfg,
        repo="org/repo",
        run_id=401,
        repo_root=repo_root,
        raw_log_override='File "clipforge/scanner/demo.py", line 2\nZeroDivisionError: division by zero',
        llm_client=llm_small,
        verification_runner=lambda r, files: VerificationResult(True, True, True, True),
        rollout_runner=_fake_rollout,
    )
    assert rep_small.status == "auto_pushed"
    assert rep_small.rerun_triggered is True
    assert rollout_calls[-1]["use_pr"] is False

    # Large patch (>3 files -> exceeds max_auto_push_files=3) -> hybrid falls back to PR (use_pr=True)
    for idx in range(1, 5):
        (repo_root / "clipforge" / f"mod_{idx}.py").write_text(f"VAL = {idx}\n", encoding="utf-8")

    llm_large, _ = _mock_llm_client(
        [
            {
                "diagnosis": "multi-file refactor",
                "edits": [
                    {"path": f"clipforge/mod_{idx}.py", "search": f"VAL = {idx}", "replace": f"VAL = {idx * 10}"}
                    for idx in range(1, 5)
                ],
            }
        ]
    )
    rep_large = heal_failed_run(
        cfg=cfg,
        repo="org/repo",
        run_id=402,
        repo_root=repo_root,
        raw_log_override='File "clipforge/mod_1.py", line 1\nValueError: bad val',
        llm_client=llm_large,
        verification_runner=lambda r, files: VerificationResult(True, True, True, True),
        rollout_runner=_fake_rollout,
    )
    assert rep_large.status == "pr_opened"
    assert rep_large.pr_url == "https://github.com/org/repo/pull/99"
    assert rollout_calls[-1]["use_pr"] is True

    # CLI heal-run exits cleanly (0) when no AI API key is configured
    with (
        patch("clipforge.healer.agent.fetch_failed_run_logs") as mock_fetch,
        patch.dict("os.environ", {"GEMINI_API_KEY": "", "OPENAI_API_KEY": "", "GROQ_API_KEY": ""}, clear=False),
    ):
        from clipforge.healer.log_parser import WorkflowRunInfo

        mock_fetch.return_value = parse_log_text(
            "KeyError: 'foo'",
            repo="org/repo",
            run_id=500,
            run_info=WorkflowRunInfo(run_id=500, workflow_name="ClipForge Daily Edit Window (5 AM)"),
        )
        rc = cli_main(
            [
                "--config",
                str(repo_root / "config.json"),
                "heal-run",
                "--repo",
                "org/repo",
                "--run-id",
                "500",
                "--mode",
                "dry_run",
            ]
        )
    assert rc == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert cli_out["status"] == "no_ai_configured"


def test_config_healer_section_and_workflow_yaml_security() -> None:
    root = Path(__file__).resolve().parent.parent
    cfg = load_config(root / "config.json")
    assert isinstance(cfg.healer, HealerConfig)
    assert cfg.healer.enabled is True
    assert cfg.healer.mode == "hybrid"
    assert cfg.healer.max_attempts_per_error == 2
    assert cfg.healer.max_auto_push_files == 3
    assert cfg.healer.max_auto_push_changed_lines == 120

    wf_path = root / ".github" / "workflows" / "clipforge-fix.yml"
    assert wf_path.is_file()
    raw = wf_path.read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw)
    assert isinstance(parsed, dict)

    on_section = parsed.get("on") if "on" in parsed else parsed.get(True)
    assert isinstance(on_section, dict)
    assert "workflow_run" in on_section
    assert "workflow_dispatch" in on_section
    assert parsed.get("permissions") == {
        "contents": "write",
        "actions": "write",
        "pull-requests": "write",
    }

    job = parsed["jobs"]["clipforge-fix"]
    job_if = str(job["if"])
    assert "github.event.repository.private == true" in job_if
    assert "github.event.workflow_run.conclusion == 'failure'" in job_if
    assert "github.event.workflow_run.head_branch == 'main'" in job_if

    for step in job.get("steps", []):
        run_script = step.get("run", "")
        if run_script:
            assert "${{" not in run_script, f"Expression injection risk in run block: {run_script}"
    for line in raw.splitlines():
        if re.search(r"\$\{\{\s*(?:inputs|secrets|github\.event)\.", line):
            assert not line.strip().startswith(("run:", "- run:", "echo ", "python "))

    # Ensure lazy CLI import does not pull cv2/mediapipe
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, clipforge.cli; assert 'cv2' not in sys.modules and 'mediapipe' not in sys.modules",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_healer_survives_gemini_503_via_flash_and_provider_failover(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ClipForge Fix survives Gemini HTTP 503 UNAVAILABLE via model + fallback provider failover (<=45s)."""
    repo_root = _make_mini_repo(tmp_path, with_git=True)
    # Simulate an older config.json with timeout_seconds=90 & provider="gemini"
    cfg_data = json.loads((repo_root / "config.json").read_text(encoding="utf-8"))
    cfg_data["ai"] = {"provider": "gemini", "timeout_seconds": 90, "fallback_providers": []}
    (repo_root / "config.json").write_text(json.dumps(cfg_data, indent=2), encoding="utf-8")
    cfg = load_config(repo_root / "config.json")

    for var in (
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "LLM_MODEL",
        "LLM_BASE_URL",
        "FREELLM_API_KEY",
        "FREELLM_BASE_URL",
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "AIza" + "SyHealerGemini503Key12345")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_" + "HealerFallbackGroq123456")

    seen_calls: list[tuple[str, float]] = []

    def _post_gemini_503_then_groq(url: str, **kwargs: object) -> MagicMock:
        seen_calls.append((url, float(kwargs.get("timeout", 0))))
        resp = MagicMock()
        if "generativelanguage.googleapis.com" in url:
            resp.status_code = 503
            resp.text = '{"error":{"code":503,"message":"This model is currently experiencing high demand","status":"UNAVAILABLE"}}'
            return resp
        resp.status_code = 200
        resp.raise_for_status.return_value = None
        resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "diagnosis": "Guard count == 0",
                                "edits": [
                                    {
                                        "path": "clipforge/scanner/demo.py",
                                        "search": "    return total / count",
                                        "replace": "    return 0.0 if count == 0 else total / count",
                                    }
                                ],
                            }
                        )
                    }
                }
            ]
        }
        resp.text = "{}"
        return resp

    with patch("clipforge.ai.client.requests.post", side_effect=_post_gemini_503_then_groq):
        report = heal_failed_run(
            cfg=cfg,
            repo="example-org/clipforge-private",
            run_id=777,
            mode_override="dry_run",
            repo_root=repo_root,
            raw_log_override='File "clipforge/scanner/demo.py", line 2\nZeroDivisionError: division by zero',
            verification_runner=lambda r, files: VerificationResult(True, True, True, True),
        )

    assert report.status == "dry_run_passed"
    assert report.modified_files == ["clipforge/scanner/demo.py"]
    assert any("generativelanguage.googleapis.com" in u for u, _t in seen_calls)
    assert any("api.groq.com" in u for u, _t in seen_calls)
    assert all(t <= 45 for _u, t in seen_calls)

    # Also verify clipforge-fix.yml passes cloud provider secrets/vars via env: with zero ${{ in run:
    # and zero FREELLM_API_KEY references across any .github/workflows/*.yml
    root = Path(__file__).resolve().parent.parent
    wf_raw = (root / ".github" / "workflows" / "clipforge-fix.yml").read_text(encoding="utf-8")
    wf_doc = yaml.safe_load(wf_raw)
    healer_step = next(
        s for s in wf_doc["jobs"]["clipforge-fix"]["steps"] if "self-healing agent" in s.get("name", "")
    )
    for key_name in (
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "DEEPSEEK_API_KEY",
        "NVIDIA_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "LLM_API_KEY",
        "HEALER_PROVIDER_ORDER",
        "AI_PROVIDER_ORDER",
    ):
        assert key_name in healer_step["env"]

    for wf_file in (root / ".github" / "workflows").glob("*.yml"):
        content = wf_file.read_text(encoding="utf-8")
        assert "FREELLM_API_KEY" not in content, f"FREELLM_API_KEY must remain local-only ({wf_file.name})"


def _clear_all_ai_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "HEALER_PROVIDER_ORDER",
        "AI_PROVIDER_ORDER",
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "LLM_MODEL",
        "LLM_BASE_URL",
        "FREELLM_API_KEY",
        "FREELLM_BASE_URL",
        "FREELLM_MODEL",
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
        "OPENAI_API_KEY",
        "OPENAI_MODEL",
        "OPENAI_BASE_URL",
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_MODEL",
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_MODEL",
        "DEEPSEEK_BASE_URL",
        "NVIDIA_API_KEY",
        "NVIDIA_MODEL",
        "NVIDIA_BASE_URL",
        "GROQ_API_KEY",
        "GROQ_MODEL",
        "OPENROUTER_API_KEY",
        "OPENROUTER_MODEL",
        "MISTRAL_API_KEY",
        "XAI_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)


def test_healer_custom_provider_order_deepseek_to_nvidia_failover(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HEALER_PROVIDER_ORDER='deepseek,nvidia' tries DeepSeek first and fails over to NVIDIA on 402/503/timeout."""
    import requests as _req

    repo_root = _make_mini_repo(tmp_path, with_git=True)
    cfg = load_config(repo_root / "config.json")
    _clear_all_ai_env(monkeypatch)

    deepseek_key = "sk-" + "DeepSeekHealerKey1234567890"
    nvidia_key = "nvapi-" + "NvidiaHealerKey1234567890"
    monkeypatch.setenv("HEALER_PROVIDER_ORDER", "deepseek,nvidia")
    monkeypatch.setenv("DEEPSEEK_API_KEY", deepseek_key)
    monkeypatch.setenv("NVIDIA_API_KEY", nvidia_key)

    patch_json = json.dumps(
        {
            "diagnosis": "Guard count == 0",
            "edits": [
                {
                    "path": "clipforge/scanner/demo.py",
                    "search": "    return total / count",
                    "replace": "    return 0.0 if count == 0 else total / count",
                }
            ],
        }
    )

    for mode_label, failure in [
        ("http_402", 402),
        ("http_503", 503),
        ("timeout", "timeout"),
    ]:
        seen_urls: list[str] = []

        def _fake_post(url: str, **_kwargs: object) -> MagicMock:
            seen_urls.append(url)
            if "api.deepseek.com" in url:
                if failure == "timeout":
                    raise _req.Timeout("DeepSeek timed out")
                resp_err = MagicMock()
                resp_err.status_code = int(failure)
                resp_err.text = f"DeepSeek failed ({mode_label})"
                return resp_err
            resp_ok = MagicMock()
            resp_ok.status_code = 200
            resp_ok.raise_for_status.return_value = None
            resp_ok.text = "{}"
            resp_ok.json.return_value = {"choices": [{"message": {"content": patch_json}}]}
            return resp_ok

        with patch("clipforge.ai.client.requests.post", side_effect=_fake_post):
            report = heal_failed_run(
                cfg=cfg,
                repo="example-org/clipforge-private",
                run_id=801,
                mode_override="dry_run",
                repo_root=repo_root,
                raw_log_override='File "clipforge/scanner/demo.py", line 2\nZeroDivisionError: division by zero',
                verification_runner=lambda r, files: VerificationResult(True, True, True, True),
            )

        assert report.status == "dry_run_passed", mode_label
        assert seen_urls[0] == "https://api.deepseek.com/v1/chat/completions"
        assert seen_urls[-1] == "https://integrate.api.nvidia.com/v1/chat/completions"


def test_healer_custom_provider_order_anthropic_to_openai_failover(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HEALER_PROVIDER_ORDER='anthropic,openai' tries Claude first and fails over to GPT cleanly."""
    repo_root = _make_mini_repo(tmp_path, with_git=True)
    cfg = load_config(repo_root / "config.json")
    _clear_all_ai_env(monkeypatch)

    monkeypatch.setenv("HEALER_PROVIDER_ORDER", "anthropic,openai")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-" + "AnthropicHealerKey123456")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-" + "OpenAIHealerKey1234567890")

    seen_calls: list[tuple[str, dict[str, str]]] = []
    patch_json = json.dumps(
        {
            "diagnosis": "Guard count == 0",
            "edits": [
                {
                    "path": "clipforge/scanner/demo.py",
                    "search": "    return total / count",
                    "replace": "    return 0.0 if count == 0 else total / count",
                }
            ],
        }
    )

    def _fake_post(url: str, **kwargs: object) -> MagicMock:
        headers = dict(kwargs.get("headers") or {})
        seen_calls.append((url, headers))
        if "api.anthropic.com" in url:
            resp_err = MagicMock()
            resp_err.status_code = 429
            resp_err.text = "rate_limit_error"
            return resp_err
        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.raise_for_status.return_value = None
        resp_ok.text = "{}"
        resp_ok.json.return_value = {"choices": [{"message": {"content": patch_json}}]}
        return resp_ok

    with patch("clipforge.ai.client.requests.post", side_effect=_fake_post):
        report = heal_failed_run(
            cfg=cfg,
            repo="example-org/clipforge-private",
            run_id=802,
            mode_override="dry_run",
            repo_root=repo_root,
            raw_log_override='File "clipforge/scanner/demo.py", line 2\nZeroDivisionError: division by zero',
            verification_runner=lambda r, files: VerificationResult(True, True, True, True),
        )

    assert report.status == "dry_run_passed"
    assert seen_calls[0][0] == "https://api.anthropic.com/v1/messages"
    assert "x-api-key" in seen_calls[0][1]
    assert seen_calls[-1][0] == "https://api.openai.com/v1/chat/completions"


@pytest.mark.parametrize(
    ("env_var", "api_key", "expected_url"),
    [
        ("OPENAI_API_KEY", "sk-" + "OnlyOpenAIKey1234567890", "https://api.openai.com/v1/chat/completions"),
        ("NVIDIA_API_KEY", "nvapi-" + "OnlyNvidiaKey1234567890", "https://integrate.api.nvidia.com/v1/chat/completions"),
    ],
)
def test_healer_auto_mode_works_without_gemini_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    env_var: str,
    api_key: str,
    expected_url: str,
) -> None:
    """Auto mode (HEALER_PROVIDER_ORDER unset) works with ONLY OPENAI_API_KEY or ONLY NVIDIA_API_KEY."""
    repo_root = _make_mini_repo(tmp_path, with_git=True)
    # Even if config.json had provider="gemini", missing GEMINI_API_KEY must auto-detect other keys.
    cfg_data = json.loads((repo_root / "config.json").read_text(encoding="utf-8"))
    cfg_data["ai"] = {"provider": "gemini"}
    (repo_root / "config.json").write_text(json.dumps(cfg_data, indent=2), encoding="utf-8")
    cfg = load_config(repo_root / "config.json")

    _clear_all_ai_env(monkeypatch)
    monkeypatch.setenv(env_var, api_key)

    seen_urls: list[str] = []
    patch_json = json.dumps(
        {
            "diagnosis": "Guard count == 0",
            "edits": [
                {
                    "path": "clipforge/scanner/demo.py",
                    "search": "    return total / count",
                    "replace": "    return 0.0 if count == 0 else total / count",
                }
            ],
        }
    )

    def _fake_post(url: str, **_kwargs: object) -> MagicMock:
        seen_urls.append(url)
        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.raise_for_status.return_value = None
        resp_ok.text = "{}"
        resp_ok.json.return_value = {"choices": [{"message": {"content": patch_json}}]}
        return resp_ok

    with patch("clipforge.ai.client.requests.post", side_effect=_fake_post):
        report = heal_failed_run(
            cfg=cfg,
            repo="example-org/clipforge-private",
            run_id=803,
            mode_override="dry_run",
            repo_root=repo_root,
            raw_log_override='File "clipforge/scanner/demo.py", line 2\nZeroDivisionError: division by zero',
            verification_runner=lambda r, files: VerificationResult(True, True, True, True),
        )

    assert report.status == "dry_run_passed"
    assert seen_urls == [expected_url]


def test_security_redacts_all_provider_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """All provider API keys (DeepSeek, NVIDIA, Anthropic, OpenAI, Gemini, Groq, OpenRouter) are redacted."""
    from clipforge.security import redact_secrets

    _clear_all_ai_env(monkeypatch)
    keys = {
        "DEEPSEEK_API_KEY": "sk-" + "DeepSeekSecretRedaction1234",
        "NVIDIA_API_KEY": "nvapi-" + "NvidiaSecretRedaction1234",
        "ANTHROPIC_API_KEY": "sk-ant-" + "AnthropicSecretRedaction1234",
        "OPENAI_API_KEY": "sk-proj-" + "OpenAISecretRedaction1234",
        "GEMINI_API_KEY": "AIza" + "SyGeminiSecretRedaction123456",
        "GROQ_API_KEY": "gsk_" + "GroqSecretRedaction123456",
        "OPENROUTER_API_KEY": "sk-or-" + "OpenRouterSecretRedaction1234",
        "MISTRAL_API_KEY": "mistral-arbitrary-secret-99887766",
    }
    for env_name, val in keys.items():
        monkeypatch.setenv(env_name, val)

    blob = " ".join(f"{k}={v}" for k, v in keys.items())
    masked = redact_secrets(blob)
    for env_name, val in keys.items():
        assert val not in masked, f"{env_name} leaked!"
    assert "[REDACTED]" in masked


def test_redirect_missing_location_classified_as_code_bug() -> None:
    """Google Drive 308 RedirectMissingLocation must be classified as code_bug, never transient_infra."""
    log_text = (
        "WARNING clipforge.storage.gdrive: Google Drive resumable upload transient error "
        "(RedirectMissingLocation, chunk retry 1/5)\n"
        "Traceback (most recent call last):\n"
        '  File "clipforge/storage/gdrive.py", line 410, in _execute_single_request\n'
        "    _, response = req.next_chunk(http=self._current_http())\n"
        "httplib2.error.RedirectMissingLocation: Redirected but the response is missing a Location: header.\n"
    )
    parsed = parse_log_text(log_text, repo="example-org/clipforge-private", run_id=901)
    classification = classify_failure(parsed)
    assert classification.category == CODE_BUG
    assert classification.should_patch is True
    assert classification.should_rerun is False


def test_healer_memory_store_activity_cap_redaction_and_drive_nested_fallback(
    tmp_path: Path,
) -> None:
    """HealerMemoryStore caps activity_log at 150, scrubs secrets, and syncs nested Drive folders."""
    from clipforge.config import DriveConfig
    from clipforge.storage.gdrive import GoogleDriveClient
    from clipforge.storage.state_store import DriveStateStore
    from tests.test_phase2 import _FakeDriveService, _FakeMediaDownloader

    class _NestedDriveService(_FakeDriveService):
        def list(self, **kwargs: object) -> Any:
            q = str(kwargs.get("q") or "")
            if "mimeType = 'application/vnd.google-apps.folder'" in q:
                matched = []
                for item in self.items.values():
                    if item.get("trashed") or item.get("mimeType") != "application/vnd.google-apps.folder":
                        continue
                    if f"name = '{item['name']}'" not in q:
                        continue
                    if "in parents" in q:
                        if not any(f"'{p}' in parents" in q for p in (item.get("parents") or [])):
                            continue
                    matched.append(item)
                return _FakeDriveService._Req({"files": matched})
            return super().list(**kwargs)

        def create(self, **kwargs: object) -> Any:
            body = dict(kwargs.get("body") or {})  # type: ignore[arg-type]
            media_body = kwargs.get("media_body")
            item_resp = super().create(**kwargs)
            fid = item_resp.execute()["id"]
            if media_body is not None and not self.contents.get(fid):
                stream = getattr(media_body, "_fd", None)
                if stream is not None and hasattr(stream, "getvalue"):
                    self.contents[fid] = stream.getvalue()
            return item_resp

        def update(self, **kwargs: object) -> Any:
            fid = str(kwargs["fileId"])
            media_body = kwargs.get("media_body")
            resp = super().update(**kwargs)
            if media_body is not None:
                stream = getattr(media_body, "_fd", None)
                if stream is not None and hasattr(stream, "getvalue"):
                    self.contents[fid] = stream.getvalue()
            return resp

    fake_svc = _NestedDriveService()
    drive_cfg = DriveConfig(
        credentials_file=tmp_path / "credentials.json",
        token_file=tmp_path / "token.json",
    )
    drive_client = GoogleDriveClient(fake_svc, drive_cfg)
    drive_store = DriveStateStore(drive_client)

    leaked_tokens = [
        "ghp_" + "1234567890abcdefghijklmnop",
        "github_" + "pat_9876543210abcdefghijklmnop",
        "nvapi-" + "SecretNvidiaToken1234567890",
        "sk-" + "SecretOpenAIToken1234567890",
        "AIza" + "SySecretGeminiKey1234567890ab",
        "1//" + "04OAuthRefreshTokenSecretValue",
    ]
    gocsp_secret = "GOCSPX-" + "secretValue1234"
    mem = HealerMemoryStore(
        drive_state_store=drive_store,
        local_root=tmp_path / "temp" / "healer_memory",
    )

    with patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader):
        # 1. Rolling 150-entry cap + strict redaction
        for i in range(160):
            mem.append_activity(
                event_type="stage2-edit",
                workflow="ClipForge Daily Edit Window (5 AM)",
                status="success",
                summary=f"run {i} Bearer mySuperSecretBearerToken999 token={' '.join(leaked_tokens)}",
                run_id=1000 + i,
                details={"oauth": json.dumps({"client_secret": gocsp_secret}), "Cookie": "SID=secretCookie"},
            )
        entries = mem.load_activity_log()
        assert len(entries) == MAX_ACTIVITY_LOG_ENTRIES
        assert entries[0]["run_id"] == "1010"
        assert entries[-1]["run_id"] == "1159"

        # 2. Incident history + last_context + verified playbook on Drive
        mem.record_incident_occurrence(
            error_signature="sig308test",
            run_id=501,
            workflow="Upload Scheduler",
            commit_sha="deadbeef",
            diagnosis="Bearer token leaked in debug trace: " + leaked_tokens[0],
            attempted_fix_summary="Patched transport",
            modified_files=["clipforge/storage/gdrive.py"],
            outcome="ai_fixed",
        )
        mem.write_last_context(
            error_signature="sig308test",
            traceback_excerpt="Authorization: Bearer VerySecretBearer12345\n" + leaked_tokens[2],
            activity_entries=entries[-5:],
        )
        mem.save_verified_playbook(
            error_signature="sig308test",
            category=CODE_BUG,
            title="Fix 308",
            root_cause="Strip 308 from redirect_codes " + leaked_tokens[4],
            solution_type="code_patch",
            target_files=["clipforge/storage/gdrive.py"],
            patch_diff="--- a/clipforge/storage/gdrive.py\n+++ b/clipforge/storage/gdrive.py\n",
            fix_instructions="Strip 308",
            verified_commit_sha="abc1234",
            verified_tests=["tests/test_storage_and_quota.py"],
        )

        # Verify all Drive & local files exist AND contain zero leaked tokens
        raw_local_dump = "\n".join(
            p.read_text(encoding="utf-8", errors="replace")
            for p in (tmp_path / "temp" / "healer_memory").rglob("*")
            if p.is_file()
        )
        for tok in leaked_tokens + [gocsp_secret, "mySuperSecretBearerToken999", "VerySecretBearer12345", "SID=secretCookie"]:
            assert tok not in raw_local_dump, f"Secret leaked in local healer_memory: {tok}"

        # Fresh HealerMemoryStore with empty local dir recovers from Drive nested folders
        fresh_mem = HealerMemoryStore(
            drive_state_store=drive_store,
            local_root=tmp_path / "empty_local_cache",
        )
        assert len(fresh_mem.load_activity_log()) == MAX_ACTIVITY_LOG_ENTRIES
        assert len(fresh_mem.load_incident_history("sig308test")) == 1
        assert fresh_mem.load_playbook("sig308test") is not None

    # 3. Local-only fallback + fail-safe record_repo_activity (never raises)
    broken_store = MagicMock()
    broken_store.pull_text.side_effect = RuntimeError("Drive offline")
    broken_store.push_text.side_effect = RuntimeError("Drive offline")
    res = record_repo_activity(
        event_type="manual-clip",
        workflow="ClipForge Manual Single-Video Clip",
        status="success",
        summary="Recorded safely offline",
        repo_root=tmp_path,
        drive_state_store=broken_store,
    )
    assert res is not None
    assert (tmp_path / "temp" / "healer_memory" / "activity_log.jsonl").is_file()


def test_healer_playbook_first_lookup_auto_learning_and_offset_shift_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Failed fixes NEVER create playbooks; verified fixes save & reuse playbooks before calling AI."""
    repo_root = _make_mini_repo(tmp_path)
    cfg = load_config(repo_root / "config.json")
    cfg = replace(cfg, healer=replace(cfg.healer, mode="auto_push", max_attempts_per_error=10, notify_gmail_on_fix=False, notify_gmail_on_escalation=False))
    _clear_all_ai_env(monkeypatch)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-proj-" + "fake-key-for-test-only")

    mem_store = HealerMemoryStore(local_root=repo_root / "temp" / "healer_memory")
    mem_store.append_activity(
        event_type="stage1-ingest",
        workflow="ClipForge Daily Edit Window (5 AM)",
        status="success",
        summary="Ingested 2 clips prior to failure",
        run_id=10,
    )

    fail_log = (
        'Traceback (most recent call last):\n'
        '  File "clipforge/scanner/demo.py", line 2, in divide\n'
        "    return total / count\n"
        "ZeroDivisionError: division by zero\n"
    )
    bad_patch = json.dumps(
        {
            "diagnosis": "Broken fix",
            "edits": [
                {
                    "path": "clipforge/scanner/demo.py",
                    "search": "    return total / count",
                    "replace": "    return total / (count - 1)",
                }
            ],
        }
    )
    good_patch = json.dumps(
        {
            "diagnosis": "Guard count == 0 before division",
            "edits": [
                {
                    "path": "clipforge/scanner/demo.py",
                    "search": "    return total / count",
                    "replace": "    return 0.0 if count == 0 else total / count",
                }
            ],
        }
    )

    prompts_seen: list[str] = []

    def _make_llm(payload_json: str) -> UniversalLLMClient:
        def _fake_chat_json(*, system_prompt: str, user_prompt: str, **_kw: object) -> Any:
            prompts_seen.append(user_prompt)
            m = MagicMock()
            m.parsed_json = json.loads(payload_json)
            return m

        c = UniversalLLMClient(AIConfig(provider="openai", api_key="sk-proj-" + "fake"))
        c.chat_json = _fake_chat_json  # type: ignore[method-assign]
        return c

    parsed_probe = parse_log_text(fail_log, repo="example-org/clipforge-private", run_id=1)
    sig = compute_error_signature(parsed_probe, classify_failure(parsed_probe))

    # 1. Failed verification MUST NOT create a playbook
    rep_fail = heal_failed_run(
        cfg=cfg,
        repo="example-org/clipforge-private",
        run_id=101,
        repo_root=repo_root,
        raw_log_override=fail_log,
        llm_client=_make_llm(bad_patch),
        memory_store=mem_store,
        verification_runner=lambda r, files: VerificationResult(False, True, False, True, "pytest", "AssertionError"),
    )
    assert rep_fail.status == "verification_failed"
    assert mem_store.load_playbook(sig) is None
    assert mem_store.load_incident_history(sig)[-1]["outcome"] == "verification_failed"

    # 2. Passed AI fix saves a verified playbook and records repo activity + incident context
    rep_ai = heal_failed_run(
        cfg=cfg,
        repo="example-org/clipforge-private",
        run_id=102,
        repo_root=repo_root,
        raw_log_override=fail_log,
        llm_client=_make_llm(good_patch),
        memory_store=mem_store,
        verification_runner=lambda r, files: VerificationResult(True, True, True, True),
        rollout_runner=lambda **_kw: ("auto_pushed", "sha_ai_fix", None, True),
    )
    assert rep_ai.status == "auto_pushed"
    assert rep_ai.playbook_reused is False
    # Prompt saw both prior activity timeline and prior verification_failed incident
    assert "Ingested 2 clips prior to failure" in prompts_seen[-1]
    assert "outcome=verification_failed" in prompts_seen[-1]

    saved_pb = mem_store.load_playbook(sig)
    assert saved_pb is not None
    assert saved_pb["success_count"] == 1
    assert saved_pb["verified_commit_sha"] == "sha_ai_fix"
    assert "-    return total / count" in saved_pb["patch_diff"]

    # 3. Reset buggy demo.py -> recurring run reuses verified playbook WITHOUT calling AI!
    (repo_root / "clipforge" / "scanner" / "demo.py").write_text(
        "def divide(total: float, count: int) -> float:\n    return total / count\n",
        encoding="utf-8",
    )
    unconfigured_llm = MagicMock()
    unconfigured_llm.is_configured = False
    unconfigured_llm.chat_json.side_effect = AssertionError("LLM must not be called when playbook matches!")

    rep_pb = heal_failed_run(
        cfg=cfg,
        repo="example-org/clipforge-private",
        run_id=103,
        repo_root=repo_root,
        raw_log_override=fail_log,
        llm_client=unconfigured_llm,
        memory_store=mem_store,
        verification_runner=lambda r, files: VerificationResult(True, True, True, True),
        rollout_runner=lambda **_kw: ("auto_pushed", "sha_pb_reuse", None, True),
    )
    assert rep_pb.status == "auto_pushed"
    assert rep_pb.playbook_reused is True
    assert "0.0 if count == 0" in (repo_root / "clipforge" / "scanner" / "demo.py").read_text(encoding="utf-8")
    assert mem_store.load_playbook(sig)["success_count"] == 2
    assert mem_store.load_incident_history(sig)[-1]["outcome"] == "playbook_applied"

    # 4. Line/text shifted so playbook snippet fails -> falls back to AI with playbook_hint
    (repo_root / "clipforge" / "scanner" / "demo.py").write_text(
        "# refactored signature\ndef divide(total: float, count: int) -> float:\n    return total / int(count)\n",
        encoding="utf-8",
    )
    adapted_patch = json.dumps(
        {
            "diagnosis": "Adapted playbook guard to int(count)",
            "edits": [
                {
                    "path": "clipforge/scanner/demo.py",
                    "search": "    return total / int(count)",
                    "replace": "    return 0.0 if int(count) == 0 else total / int(count)",
                }
            ],
        }
    )
    rep_adapt = heal_failed_run(
        cfg=cfg,
        repo="example-org/clipforge-private",
        run_id=104,
        repo_root=repo_root,
        raw_log_override=fail_log,
        llm_client=_make_llm(adapted_patch),
        memory_store=mem_store,
        verification_runner=lambda r, files: VerificationResult(True, True, True, True),
        rollout_runner=lambda **_kw: ("auto_pushed", "sha_adapt", None, True),
    )
    assert rep_adapt.status == "auto_pushed"
    assert rep_adapt.playbook_reused is False
    assert "Previously Verified Playbook" in prompts_seen[-1]
    assert mem_store.load_playbook(sig)["success_count"] == 3


@pytest.mark.parametrize(
    ("log_text", "expected_rule_id"),
    [
        (
            "ERROR: [youtube] dQw4w9WgXcQ: Sign in to confirm you're not a bot. Use --cookies for authentication.",
            "youtube_cookies_bot_check",
        ),
        (
            "google.auth.exceptions.RefreshError: ('invalid_grant: Token has been expired or revoked.')",
            "google_oauth_expired_or_revoked",
        ),
        (
            'googleapiclient.errors.HttpError 403: {"error": {"errors": [{"reason": "quotaExceeded"}]}}',
            "api_quota_billing_or_storage_full",
        ),
        (
            'GraphMethodException / OAuthException (#190): Error validating access token: Session has expired',
            "meta_access_token_or_permissions",
        ),
    ],
)
def test_non_ai_solvable_rules_block_llm_patching_and_record_incident(
    tmp_path: Path,
    log_text: str,
    expected_rule_id: str,
) -> None:
    """cookies.txt bot-check, invalid_grant, quotaExceeded, and Meta code 190 hit human_action_required cleanly."""
    repo_root = _make_mini_repo(tmp_path)
    cfg = load_config(repo_root / "config.json")
    cfg = replace(cfg, healer=replace(cfg.healer, notify_gmail_on_escalation=False))
    mem_store = HealerMemoryStore(local_root=repo_root / "temp" / "healer_memory")

    llm_client = MagicMock()
    llm_client.is_configured = True
    llm_client.chat_json.side_effect = AssertionError("LLM must NOT be invoked for non-AI-solvable rules!")

    report = heal_failed_run(
        cfg=cfg,
        repo="example-org/clipforge-private",
        run_id=205,
        repo_root=repo_root,
        raw_log_override=log_text,
        run_info_override={"workflow_name": "ClipForge Upload Scheduler (7 AM, 10-Min Cadence)"},
        llm_client=llm_client,
        memory_store=mem_store,
    )

    assert report.status == "human_action_required"
    assert report.category == HUMAN_ACTION_REQUIRED
    assert report.auto_fixable is False
    assert report.files_changed == 0
    assert report.playbook_source == "none"
    assert report.matched_rule_id == expected_rule_id
    assert len(report.remediation_steps) >= 2
    assert llm_client.chat_json.call_count == 0
    assert mem_store.load_incident_history(report.error_signature)[-1]["outcome"] == "unfixed"
    assert mem_store.load_activity_log()[-1]["status"] == "human_action_required"


@pytest.mark.parametrize(
    ("log_text", "expected_playbook_id"),
    [
        (
            "httplib2.error.RedirectMissingLocation: Redirected but the response is missing a Location: header.",
            "gdrive_http_308_redirect_missing_location",
        ),
        (
            'File "clipforge/storage/gdrive.py", line 410\nBrokenPipeError: [Errno 32] Broken pipe',
            "gdrive_resumable_socket_reset",
        ),
        (
            "ImportError: libGL.so.1: cannot open shared object file during cv2 import",
            "eager_cv2_mediapipe_cli_import",
        ),
        (
            "[libx264 @ 0x1] height not divisible by 2 (1080x1919)\nFFmpeg render failed.",
            "ffmpeg_odd_dimension_or_yuv420p",
        ),
        (
            "Stream specifier ':a' matches no streams in filtergraph.",
            "ffmpeg_missing_audio_stream",
        ),
        (
            'File "clipforge/uploader/direct_upload.py", line 180\njson.JSONDecodeError: Expecting value',
            "state_store_corrupt_json_or_folder_race",
        ),
    ],
)
def test_seeded_ai_playbooks_match_past_and_scanned_bugs_and_inject_prompt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    log_text: str,
    expected_playbook_id: str,
) -> None:
    """Seeded AI playbooks match past & scanned codebase bugs, inject prompt guidance, and promote to learned."""
    repo_root = _make_mini_repo(tmp_path)
    cfg = load_config(repo_root / "config.json")
    cfg = replace(cfg, healer=replace(cfg.healer, mode="auto_push", notify_gmail_on_fix=False))
    _clear_all_ai_env(monkeypatch)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-proj-" + "seeded-test-key")

    mem_store = HealerMemoryStore(local_root=repo_root / "temp" / "healer_memory")
    prompts_seen: list[str] = []

    def _fake_chat_json(*, system_prompt: str, user_prompt: str, **_kw: object) -> Any:
        prompts_seen.append(user_prompt)
        m = MagicMock()
        m.parsed_json = {
            "diagnosis": f"Resolved via seeded guidance ({expected_playbook_id})",
            "edits": [
                {
                    "path": "clipforge/scanner/demo.py",
                    "search": "    return total / count",
                    "replace": "    return 0.0 if count == 0 else total / count",
                }
            ],
        }
        return m

    llm_client = UniversalLLMClient(AIConfig(provider="openai", api_key="sk-proj-" + "seeded-test-key"))
    llm_client.chat_json = _fake_chat_json  # type: ignore[method-assign]

    report = heal_failed_run(
        cfg=cfg,
        repo="example-org/clipforge-private",
        run_id=301,
        repo_root=repo_root,
        raw_log_override=log_text,
        llm_client=llm_client,
        memory_store=mem_store,
        verification_runner=lambda r, files: VerificationResult(True, True, True, True),
        rollout_runner=lambda **_kw: ("auto_pushed", "sha_seeded_learned", None, True),
    )

    assert report.status == "auto_pushed"
    assert report.auto_fixable is True
    assert report.playbook_source == "seeded"
    assert report.matched_rule_id == expected_playbook_id
    assert len(prompts_seen) == 1
    assert f"Playbook ID: {expected_playbook_id}" in prompts_seen[0]
    assert "Known Root Cause:" in prompts_seen[0]
    assert "Recommended Fix Instructions:" in prompts_seen[0]

    # Learned playbook created after verified resolution
    learned = mem_store.load_playbook(report.error_signature)
    assert learned is not None
    assert learned["verified_commit_sha"] == "sha_seeded_learned"


def test_sync_seeded_catalog_index_preserves_learned_playbooks(tmp_path: Path) -> None:
    """sync_seeded_catalog_index writes seeded_catalog_index.json without clobbering learned playbooks."""
    from clipforge.healer.seeded_playbooks import NON_AI_SOLVABLE_RULES, SEEDED_AI_SOLVABLE_PLAYBOOKS

    mem_store = HealerMemoryStore(local_root=tmp_path / "temp" / "healer_memory")
    learned = mem_store.save_verified_playbook(
        error_signature="customsig1234",
        category=CODE_BUG,
        title="Custom learned fix",
        root_cause="Division guard",
        solution_type="code_patch",
        target_files=["clipforge/scanner/demo.py"],
        patch_diff="--- a/clipforge/scanner/demo.py\n+++ b/clipforge/scanner/demo.py\n",
        fix_instructions="Check count == 0",
        verified_commit_sha="deadbeef",
    )

    catalog = mem_store.sync_seeded_catalog_index()
    idx_file = tmp_path / "temp" / "healer_memory" / "seeded_catalog_index.json"
    assert idx_file.is_file()
    loaded = json.loads(idx_file.read_text(encoding="utf-8"))
    assert len(loaded["ai_solvable_playbooks"]) == len(SEEDED_AI_SOLVABLE_PLAYBOOKS)
    assert len(loaded["non_ai_solvable_rules"]) == len(NON_AI_SOLVABLE_RULES)
    assert catalog["schema_version"] == 1

    # Verify learned playbook remained intact and zero private repo slugs exist in catalog
    assert mem_store.load_playbook("customsig1234") == learned
    serialized = idx_file.read_text(encoding="utf-8").lower()
    assert ("clipforge" + "6677") not in serialized
    assert ("bhavya" + "vyas") not in serialized
