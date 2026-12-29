"""Pass 1C Hotfix Regression Tests (Timezone Parsing/Guard, LLM JSON Fallback, CodeQL Fixes)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml

from clipforge.ai.client import UniversalLLMClient
from clipforge.ai.providers import AIConfig
from clipforge.analytics.server import _allowed_cors_origin
from clipforge.campaigns.models import normalize_marketplace
from clipforge.config import resolve_timezone_value
from clipforge.healer.agent import _request_patch_from_llm
from clipforge.healer.classifier import FailureClassification
from clipforge.healer.log_parser import ParsedFailureLog
from scripts.secret_scan import scan_repository


def test_resolve_timezone_value_and_workflow_cron_guards(tmp_path: Path) -> None:
    cfg = tmp_path / "config.json"
    cfg.write_text(
        json.dumps({"schedule": {"timezone": "America/New_York"}}),
        encoding="utf-8",
    )

    # 1. Empty env falls back to config.json schedule.timezone
    assert resolve_timezone_value("", cfg) == "America/New_York"

    # 2. Pasted full JSON or "schedule": { ... } block extracts ONLY schedule.timezone string
    pasted_schedule = '"schedule": {\n  "edit_start_time": "05:00",\n  "timezone": "America/New_York"\n}'
    assert resolve_timezone_value(pasted_schedule, cfg) == "America/New_York"
    assert resolve_timezone_value('{"schedule": {"timezone": "Europe/London"}}', cfg) == "Europe/London"
    assert resolve_timezone_value("Asia/Tokyo", cfg) == "Asia/Tokyo"

    # 3. Verify edit-pipeline.yml & upload-scheduler.yml parse timezone via resolve_timezone_value
    # and allow private repos cleanly on aligned crons while keeping public guards strict.
    for wf_name in ("edit-pipeline.yml", "upload-scheduler.yml"):
        raw = Path(".github/workflows", wf_name).read_text(encoding="utf-8")
        doc = yaml.safe_load(raw)
        assert isinstance(doc, dict)
        assert "resolve_timezone_value" in raw
        assert 'IS_PRIVATE_REPO: ${{ github.event.repository.private }}' in raw
        assert '[ "${IS_PRIVATE_REPO:-false}" != "true" ]' in raw


def test_nvidia_invalid_json_falls_back_to_deepseek_and_gemini(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for key in (
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "DEEPSEEK_API_KEY",
        "NVIDIA_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "MISTRAL_API_KEY",
        "XAI_API_KEY",
        "LLM_API_KEY",
        "LLM_PROVIDER",
        "LLM_BASE_URL",
        "LLM_MODEL",
        "FREELLM_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)

    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-" + "InvalidJsonProviderKey12345")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-" + "DeepSeekFallbackKey12345")
    monkeypatch.setenv("GEMINI_API_KEY", "AIza" + "GeminiFallbackKey1234567890")
    monkeypatch.setenv("AI_PROVIDER_ORDER", "nvidia,deepseek,gemini")

    called: list[str] = []

    def _fake_post(url: str, **_kw: object) -> MagicMock:
        called.append(url)
        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status.return_value = None
        if "nvidia.com" in url:
            resp.json.return_value = {
                "choices": [{"message": {"content": "Sorry, I cannot output JSON right now."}}]
            }
            return resp
        if "deepseek.com" in url:
            # Valid JSON but missing required "edits" key -> should still fall back to gemini
            resp.json.return_value = {
                "choices": [{"message": {"content": '{"diagnosis": "incomplete"}'}}]
            }
            return resp
        resp.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": '{"diagnosis": "fixed on fallback", "edits": []}'}
                        ]
                    }
                }
            ]
        }
        return resp

    client = UniversalLLMClient(
        AIConfig(provider="auto"),
        max_retries=1,
        retry_backoff_seconds=0.0,
        http_post=_fake_post,
        sleep_fn=lambda _: None,
    )
    parsed_log = ParsedFailureLog(
        repo="owner/repo",
        run_id=999,
        workflow_name="ClipForge CI",
        failed_jobs=["test"],
        failed_steps=["pytest"],
        error_tail="AssertionError: boom",
    )
    classification = FailureClassification(
        category="code_bug",
        confidence=0.9,
        reason="Test failure",
        should_patch=True,
    )
    result = _request_patch_from_llm(
        llm_client=client,
        parsed_log=parsed_log,
        classification=classification,
        file_context="--- FILE: a.py ---\nx = 1",
    )
    assert result["diagnosis"] == "fixed on fallback"
    assert any("nvidia.com" in u for u in called)
    assert any("deepseek.com" in u for u in called)
    assert any("generativelanguage.googleapis.com" in u for u in called)


def test_campaigns_models_strict_hostname_and_server_crlf_origin_guard(tmp_path: Path) -> None:
    # 1. Incomplete URL substring sanitization fixed with urlparse hostname matching
    assert normalize_marketplace("", "https://evil.example/https://whop.com/offer") == "other"
    assert normalize_marketplace("", "https://whop.com/redirect?to=vyro") == "whop"
    assert normalize_marketplace("", "https://app.vyro.ai/campaigns/123") == "vyro"
    assert normalize_marketplace("whop", "") == "whop"

    # 2. HTTP Response Splitting / CRLF origin guard + reconstruction
    assert _allowed_cors_origin("http://localhost:5173\r\nX-Injected: evil") is None
    assert _allowed_cors_origin("http://127.0.0.1:8765\nSet-Cookie: bad=1") is None
    assert _allowed_cors_origin("https://evil.example") is None
    assert _allowed_cors_origin("http://localhost:5173") == "http://localhost:5173"
    assert _allowed_cors_origin("http://127.0.0.1:8765") == "http://127.0.0.1:8765"

    # 3. secret_scan emits zero secret characters or slices
    tok = "sk-" + "SuperSecretTokenValue999999"
    (tmp_path / "bad.py").write_text(f'X = "{tok}"\n', encoding="utf-8")
    hits = scan_repository(tmp_path)
    assert len(hits) == 1
    assert tok not in hits[0]
    assert "SuperSecret" not in hits[0]
    assert "<redacted count=" in hits[0]
