"""Unit tests for ClipForge's universal multi-provider AI/LLM client (zero live API calls)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from clipforge.ai import (
    AIConfig,
    AUTO_DETECTION_ORDER,
    LLMError,
    PROVIDER_SPECS,
    UniversalLLMClient,
    extract_json_payload,
)
from clipforge.campaigns.models import CampaignBrief
from clipforge.campaigns.policy_judge import evaluate_clip_compliance
from clipforge.config import load_config
from clipforge.scanner.moment_extractor import (
    MomentCandidate,
    score_candidates_with_freellm,
    score_candidates_with_llm,
)
from clipforge.security import build_sanitized_subprocess_env, redact_secrets


def _clear_ai_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "LLM_MODEL",
        "LLM_BASE_URL",
        "FREELLM_API_KEY",
        "FREELLM_BASE_URL",
        "FREELLM_MODEL",
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "NVIDIA_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "DEEPSEEK_API_KEY",
        "MISTRAL_API_KEY",
        "XAI_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)


def _mock_response(
    payload: dict,
    *,
    status_code: int = 200,
    text: str = "",
) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text or json.dumps(payload)
    resp.json.return_value = payload
    resp.raise_for_status.return_value = None
    return resp


def test_auto_detection_order_and_explicit_override(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_ai_env(monkeypatch)
    cfg = AIConfig(provider="auto")
    assert cfg.resolve_targets() == []
    assert cfg.is_configured is False

    # Reverse-populate all named env keys; auto-detection must follow priority order
    for prov in reversed(AUTO_DETECTION_ORDER):
        spec = PROVIDER_SPECS[prov]
        monkeypatch.setenv(spec.env_var, f"test-{prov}-key-123456")

    targets = cfg.resolve_targets()
    assert targets[0].provider == "gemini"
    assert targets[0].model == PROVIDER_SPECS["gemini"].default_model
    assert [t.provider for t in targets] == list(AUTO_DETECTION_ORDER)

    # Removing Gemini promotes OpenAI
    monkeypatch.delenv("GEMINI_API_KEY")
    assert cfg.resolve_targets()[0].provider == "openai"

    # Explicit LLM_PROVIDER + LLM_API_KEY overrides auto-detection order
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    explicit_groq_key = "gsk_" + "explicitOverrideKey123456"
    monkeypatch.setenv("LLM_API_KEY", explicit_groq_key)
    explicit_targets = cfg.resolve_targets()
    assert explicit_targets[0].provider == "groq"
    assert explicit_targets[0].api_key == explicit_groq_key
    assert explicit_targets[0].model == PROVIDER_SPECS["groq"].default_model


def test_custom_and_legacy_freellm_env_autodetect(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("LLM_API_KEY", "custom-key-xyz")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("LLM_MODEL", "llama3.2:latest")

    targets = AIConfig(provider="auto").resolve_targets()
    assert len(targets) == 1
    assert targets[0].provider == "custom"
    assert targets[0].base_url == "http://localhost:11434/v1"
    assert targets[0].model == "llama3.2:latest"

    # Legacy FreeLLMAPI backward compatibility
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("FREELLM_API_KEY", "legacy-key-123")
    monkeypatch.setenv("FREELLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("FREELLM_MODEL", "legacy-model-70b")
    legacy_targets = AIConfig(provider="auto").resolve_targets()
    assert len(legacy_targets) == 1
    assert legacy_targets[0].provider == "custom"
    assert legacy_targets[0].api_key == "legacy-key-123"
    assert legacy_targets[0].base_url == "https://api.example.com/v1"
    assert legacy_targets[0].model == "legacy-model-70b"


def test_gemini_payload_headers_and_thought_part_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_ai_env(monkeypatch)
    fake_gem_key = "AIza" + "SyTestFakeGeminiKey0123456789"
    monkeypatch.setenv("GEMINI_API_KEY", fake_gem_key)

    captured: dict = {}

    def fake_post(url: str, **kwargs: object) -> MagicMock:
        captured["url"] = url
        captured["headers"] = kwargs.get("headers")
        captured["json"] = kwargs.get("json")
        return _mock_response(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "internal thought...", "thought": True},
                                {"text": '```json\n{"ok": true, "score": 0.91}\n```'},
                            ]
                        }
                    }
                ]
            }
        )

    client = UniversalLLMClient(AIConfig(provider="auto"), http_post=fake_post)
    resp = client.chat_json(system_prompt="Return JSON", user_prompt="Score clip")

    assert captured["url"] == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
    )
    assert captured["headers"]["x-goog-api-key"] == fake_gem_key
    assert "key=" not in captured["url"]
    assert captured["json"]["systemInstruction"]["parts"][0]["text"] == "Return JSON"
    assert captured["json"]["generationConfig"]["responseMimeType"] == "application/json"
    assert resp.provider == "gemini"
    assert resp.parsed_json == {"ok": True, "score": 0.91}


def test_anthropic_claude_payload_and_response_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_ai_env(monkeypatch)
    fake_ant_key = "sk-ant-" + "FakeAnthropicKey0123456789"
    monkeypatch.setenv("ANTHROPIC_API_KEY", fake_ant_key)

    captured: dict = {}

    def fake_post(url: str, **kwargs: object) -> MagicMock:
        captured["url"] = url
        captured["headers"] = kwargs.get("headers")
        captured["json"] = kwargs.get("json")
        return _mock_response(
            {
                "id": "msg_123",
                "content": [
                    {"type": "thinking", "thinking": "analyzing..."},
                    {"type": "text", "text": 'Here is the JSON:\n{"passed": true, "score": 92}'},
                ],
            }
        )

    client = UniversalLLMClient(AIConfig(provider="anthropic"), http_post=fake_post)
    resp = client.chat_json(system_prompt="Be strict", user_prompt="Judge clip")

    assert captured["url"] == "https://api.anthropic.com/v1/messages"
    assert captured["headers"]["x-api-key"] == fake_ant_key
    assert captured["headers"]["anthropic-version"] == "2023-06-01"
    assert captured["json"]["system"] == "Be strict"
    assert captured["json"]["messages"] == [{"role": "user", "content": "Judge clip"}]
    assert resp.provider == "anthropic"
    assert resp.parsed_json == {"passed": True, "score": 92}


@pytest.mark.parametrize(
    ("provider", "env_var", "expected_url", "expected_model"),
    [
        (
            "openai",
            "OPENAI_API_KEY",
            "https://api.openai.com/v1/chat/completions",
            "gpt-4o-mini",
        ),
        (
            "nvidia",
            "NVIDIA_API_KEY",
            "https://integrate.api.nvidia.com/v1/chat/completions",
            "meta/llama-3.3-70b-instruct",
        ),
        (
            "groq",
            "GROQ_API_KEY",
            "https://api.groq.com/openai/v1/chat/completions",
            "llama-3.3-70b-versatile",
        ),
        (
            "openrouter",
            "OPENROUTER_API_KEY",
            "https://openrouter.ai/api/v1/chat/completions",
            "openai/gpt-4o-mini",
        ),
        (
            "deepseek",
            "DEEPSEEK_API_KEY",
            "https://api.deepseek.com/v1/chat/completions",
            "deepseek-chat",
        ),
        (
            "mistral",
            "MISTRAL_API_KEY",
            "https://api.mistral.ai/v1/chat/completions",
            "mistral-small-latest",
        ),
        (
            "xai",
            "XAI_API_KEY",
            "https://api.x.ai/v1/chat/completions",
            "grok-3-mini",
        ),
    ],
)
def test_openai_compatible_providers_payload_and_defaults(
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    env_var: str,
    expected_url: str,
    expected_model: str,
) -> None:
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv(env_var, f"test-secret-{provider}-123456")

    captured: dict = {}

    def fake_post(url: str, **kwargs: object) -> MagicMock:
        captured["url"] = url
        captured["headers"] = kwargs.get("headers")
        captured["json"] = kwargs.get("json")
        return _mock_response(
            {"choices": [{"message": {"content": '{"status": "ok"}'}}]}
        )

    client = UniversalLLMClient(AIConfig(provider=provider), http_post=fake_post)
    resp = client.chat_json(system_prompt="sys", user_prompt="usr")

    assert captured["url"] == expected_url
    assert captured["headers"]["Authorization"] == f"Bearer test-secret-{provider}-123456"
    assert captured["json"]["model"] == expected_model
    assert resp.provider == provider
    assert resp.parsed_json == {"status": "ok"}


def test_custom_openai_compatible_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_ai_env(monkeypatch)
    captured: dict = {}

    def fake_post(url: str, **kwargs: object) -> MagicMock:
        captured["url"] = url
        captured["headers"] = kwargs.get("headers")
        captured["json"] = kwargs.get("json")
        return _mock_response(
            {"choices": [{"message": {"content": [{"type": "text", "text": '{"ok": 1}'}]}}]}
        )

    cfg = AIConfig(
        provider="custom",
        base_url="http://127.0.0.1:8000/v1",
        model="qwen2.5-14b-instruct",
        api_key="local-vllm-tok",
    )
    resp = UniversalLLMClient(cfg, http_post=fake_post).chat_json(
        system_prompt="sys",
        user_prompt="usr",
    )
    assert captured["url"] == "http://127.0.0.1:8000/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer local-vllm-tok"
    assert captured["json"]["model"] == "qwen2.5-14b-instruct"
    assert resp.parsed_json == {"ok": 1}


def test_extract_json_payload_hygiene() -> None:
    fenced = 'Sure! Here is your JSON:\n```json\n{"scores": [{"candidate_id": "c1", "score": 0.8}]}\n```\nHope that helps!'
    assert extract_json_payload(fenced, required_keys=("scores",)) == {
        "scores": [{"candidate_id": "c1", "score": 0.8}]
    }

    array_only = '```json\n[{"candidate_id": "c1", "score": 0.7}]\n```'
    assert extract_json_payload(array_only, array_wrapper_key="scores") == {
        "scores": [{"candidate_id": "c1", "score": 0.7}]
    }

    with pytest.raises(ValueError, match="missing required key"):
        extract_json_payload('{"wrong": 1}', required_keys=("scores",))


def test_retry_backoff_multi_key_and_fallback_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_ai_env(monkeypatch)
    gem_k1 = "AIza" + "FakePrimaryKey111111111"
    gem_k2 = "AIza" + "FakeSecondaryKey222222"
    groq_fb = "gsk_" + "FallbackGroqKey333333333"
    monkeypatch.setenv("GEMINI_API_KEY", f"{gem_k1},{gem_k2}")
    monkeypatch.setenv("GROQ_API_KEY", groq_fb)

    calls: list[tuple[str, str, str]] = []
    sleeps: list[float] = []

    def fake_post(url: str, **kwargs: object) -> MagicMock:
        headers = kwargs.get("headers") or {}
        payload = kwargs.get("json") or {}
        key_used = headers.get("x-goog-api-key") or headers.get("Authorization", "")
        calls.append((url, key_used, payload.get("model", "")))
        # First 4 calls hit 429 / 503 across both Gemini keys; 5th call (Groq) succeeds
        if "generativelanguage.googleapis.com" in url:
            status = 429 if len(calls) <= 2 else 503
            return _mock_response({}, status_code=status, text="rate limited")
        return _mock_response(
            {"choices": [{"message": {"content": '{"scores": [{"candidate_id": "c1", "score": 0.9}]}'}}]}
        )

    cfg = AIConfig(
        provider="gemini",
        fallback_providers=("groq",),
    )
    client = UniversalLLMClient(
        cfg,
        max_retries=1,
        retry_backoff_seconds=0.5,
        http_post=fake_post,
        sleep_fn=sleeps.append,
    )
    resp = client.chat_json(system_prompt="sys", user_prompt="usr")

    assert resp.provider == "groq"
    assert resp.model == PROVIDER_SPECS["groq"].default_model
    assert resp.parsed_json == {"scores": [{"candidate_id": "c1", "score": 0.9}]}
    # 2 attempts on Gemini key 1, 2 attempts on Gemini key 2, 1 attempt on Groq
    assert len(calls) == 5
    assert calls[0][1] == gem_k1
    assert calls[2][1] == gem_k2
    assert calls[4][2] == PROVIDER_SPECS["groq"].default_model
    assert sleeps == [0.5, 0.5]


def test_secret_redaction_and_no_key_leak_in_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_ai_env(monkeypatch)
    secret_nv = "nvapi-" + "SuperSecretNvidiaToken987654321"
    secret_gem = "AIza" + "SySuperSecretGeminiKey987654321"
    secret_ant = "sk-ant-" + "SecretKey1234567890"
    monkeypatch.setenv("NVIDIA_API_KEY", secret_nv)
    monkeypatch.setenv("GEMINI_API_KEY", secret_gem)

    def failing_post(url: str, **kwargs: object) -> MagicMock:
        return _mock_response(
            {},
            status_code=500,
            text=f"Upstream error with x-goog-api-key: {secret_gem} and Bearer {secret_nv}",
        )

    client = UniversalLLMClient(
        AIConfig(provider="gemini", fallback_providers=("nvidia",)),
        max_retries=0,
        retry_backoff_seconds=0.0,
        http_post=failing_post,
    )
    with pytest.raises(LLMError) as exc_info:
        client.chat_json(system_prompt="sys", user_prompt="usr")

    err_text = str(exc_info.value)
    assert secret_gem not in err_text
    assert secret_nv not in err_text
    assert "[REDACTED]" in err_text

    # Security helper checks
    masked_headers = redact_secrets(
        f"x-goog-api-key: {secret_gem} x-api-key: {secret_ant}"
    )
    assert secret_gem not in masked_headers
    assert secret_ant not in masked_headers

    clean_env = build_sanitized_subprocess_env()
    assert "NVIDIA_API_KEY" not in clean_env
    assert "GEMINI_API_KEY" not in clean_env


def test_backward_compat_legacy_config_with_gemini_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _clear_ai_env(monkeypatch)
    # Older config.json: no "ai" section, only moments.freellm_model="gpt-4o-mini"
    legacy_cfg = {
        "brand_name": "ClipForge",
        "channels": [],
        "scanner": {},
        "download": {},
        "moments": {
            "clips_dir": "temp/aclips",
            "freellm_model": "gpt-4o-mini",
            "freellm_timeout_seconds": 90,
        },
        "ai": {
            "api_key": "should-never-be-read-from-config-json",
        },
    }
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(legacy_cfg), encoding="utf-8")
    env_path = tmp_path / ".env"
    env_path.write_text(
        "GEMINI_API_KEY=" + "AIza" + "SyLegacyRepoGeminiKey12345678\n",
        encoding="utf-8",
    )

    with caplog.at_level(logging.WARNING):
        cfg = load_config(config_path=cfg_path, env_path=env_path)

    assert "Ignoring 'ai.api_key'" in caplog.text
    targets = cfg.ai.resolve_targets()
    assert len(targets) == 1
    assert targets[0].provider == "gemini"
    # Must NOT send legacy moments.freellm_model ("gpt-4o-mini") to Gemini
    assert targets[0].model == "gemini-3.8-flash"


def test_moment_extractor_and_policy_judge_with_gemini_and_claude(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "AIza" + "SyMomentTestKey1234567890")

    cand = MomentCandidate(
        candidate_id="cand_001",
        start_seconds=5.0,
        end_seconds=35.0,
        duration_seconds=30.0,
        audio_score=0.82,
        speech_score=0.76,
        transcript="Oh my god that clutch was insane!",
        peak_time=15.0,
    )

    def gemini_post(url: str, **kwargs: object) -> MagicMock:
        return _mock_response(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "scores": [
                                                {
                                                    "candidate_id": "cand_001",
                                                    "score": 0.94,
                                                    "hook_title": "Insane Clutch!",
                                                    "reason": "High hype payoff",
                                                    "tags": ["gaming", "clutch"],
                                                }
                                            ]
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            }
        )

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("clipforge.scanner.moment_extractor.requests.post", gemini_post)
        scored = score_candidates_with_llm([cand], ai_cfg=AIConfig(provider="auto"))
    assert len(scored) == 1
    assert scored[0].scoring_mode == "hybrid_llm"
    assert scored[0].llm_score == pytest.approx(0.94, abs=1e-4)
    assert scored[0].hook_title == "Insane Clutch!"

    # Also verify legacy alias score_candidates_with_freellm works with ai_cfg
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("clipforge.scanner.moment_extractor.requests.post", gemini_post)
        scored_alias = score_candidates_with_freellm([cand], ai_cfg=AIConfig(provider="auto"))
    assert scored_alias[0].llm_score == pytest.approx(0.94, abs=1e-4)

    # Policy Judge with Anthropic Claude
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-" + "PolicyJudgeTestKey123456")
    campaign = CampaignBrief(
        id="camp_1",
        name="Gaming Clips",
        marketplace="whop",
        cpm_usd=2.0,
        budget_remaining_usd=1000.0,
        brief_text="High energy gaming clutch moments",
        required_hashtags=("gaming",),
        min_seconds=15.0,
        max_seconds=60.0,
        banned_keywords=("sponsor",),
        allowed_platforms=("youtube",),
        enabled=True,
    )

    def claude_post(url: str, **kwargs: object) -> MagicMock:
        return _mock_response(
            {
                "content": [
                    {
                        "type": "text",
                        "text": '```json\n{"score": 91, "passed": true, "violations": [], "reason": "Matches gaming brief."}\n```',
                    }
                ]
            }
        )

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("clipforge.campaigns.policy_judge.requests.post", claude_post)
        verdict = evaluate_clip_compliance(
            {
                "title": "Insane Clutch #Shorts",
                "description": "Watch this #gaming clip",
                "duration_seconds": 30.0,
                "tags": ["gaming"],
                "platforms": ["youtube"],
            },
            "Oh my god that gaming clutch was insane!",
            campaign,
            ai_cfg=AIConfig(provider="anthropic"),
        )
    assert verdict["passed"] is True
    assert verdict["score"] == 91
    assert verdict["reason"] == "Matches gaming brief."


def test_gemini_404_model_auto_fallback_and_dynamic_discovery(monkeypatch: pytest.MonkeyPatch) -> None:
    """Live Gemini 404 fix: retries fallback flash models and /v1beta/models discovery on HTTP 404."""
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("GEMINI_API_KEY", "AIza" + "SyGemini404FallbackKey123456")

    seen_urls: list[str] = []

    # Case 1: Primary 404 -> static fallback model succeeds
    def fake_post_static(url: str, **_kwargs: object) -> MagicMock:
        seen_urls.append(url)
        if "gemini-2.5-flash:generateContent" in url:
            resp404 = MagicMock()
            resp404.status_code = 404
            resp404.text = '{"error":{"code":404,"message":"model not found"}}'
            return resp404
        return _mock_response(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": json.dumps({"ok": True, "recovered": True})}]
                        }
                    }
                ]
            }
        )

    client = UniversalLLMClient(
        AIConfig(provider="gemini", model="gemini-2.5-flash"),
        http_post=fake_post_static,
    )
    res = client.chat_json(system_prompt="Return JSON", user_prompt="Test 404")
    assert res.model == "gemini-3.8-flash"
    assert res.parsed_json == {"ok": True, "recovered": True}
    assert any("gemini-2.5-flash:generateContent" in u for u in seen_urls)
    assert seen_urls[-1].endswith("/models/gemini-3.8-flash:generateContent")

    # Case 2: All static fallback models 404 -> /v1beta/models discovery picks active flash model
    discovered_calls: list[str] = []

    def fake_post_discovery(url: str, **_kwargs: object) -> MagicMock:
        discovered_calls.append(url)
        if "gemini-4.0-flash:generateContent" in url:
            return _mock_response(
                {"candidates": [{"content": {"parts": [{"text": '{"via":"discovery"}'}]}}]}
            )
        resp404 = MagicMock()
        resp404.status_code = 404
        resp404.text = "Not Found"
        return resp404

    def fake_get_models(url: str, **_kwargs: object) -> MagicMock:
        assert url.endswith("/v1beta/models")
        return _mock_response(
            {
                "models": [
                    {
                        "name": "models/gemini-4.0-flash",
                        "supportedGenerationMethods": ["generateContent"],
                    }
                ]
            }
        )

    client_disc = UniversalLLMClient(
        AIConfig(provider="gemini", model="gemini-deprecated-model"),
        http_post=fake_post_discovery,
        http_get=fake_get_models,
    )
    res_disc = client_disc.chat_json(system_prompt="JSON", user_prompt="Discover")
    assert res_disc.model == "gemini-4.0-flash"
    assert res_disc.parsed_json == {"via": "discovery"}
    assert discovered_calls[-1].endswith("/models/gemini-4.0-flash:generateContent")


def test_reasoning_content_and_provider_model_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-" + "DeepSeekTestKey1234567890")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-reasoner")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-" + "NvidiaNimTestKey1234567890")
    monkeypatch.setenv("NVIDIA_MODEL", "deepseek-ai/deepseek-r1")
    monkeypatch.setenv("AI_PROVIDER_ORDER", "deepseek,nvidia")

    seen: list[tuple[str, str]] = []

    def fake_post(url: str, **kwargs: object) -> MagicMock:
        payload = kwargs.get("json") or {}
        seen.append((url, str(payload.get("model"))))
        return _mock_response(
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "reasoning_content": "Thinking step by step about the clip...",
                            "content": '{"status": "reasoned", "score": 0.88}',
                        }
                    }
                ]
            }
        )

    client = UniversalLLMClient(AIConfig(provider="auto"), http_post=fake_post)
    targets = client.resolve_targets()
    assert [t.provider for t in targets] == ["deepseek", "nvidia"]
    assert targets[0].model == "deepseek-reasoner"
    assert targets[1].model == "deepseek-ai/deepseek-r1"

    resp = client.chat_json(system_prompt="sys", user_prompt="usr")
    assert resp.provider == "deepseek"
    assert resp.model == "deepseek-reasoner"
    assert resp.parsed_json == {"status": "reasoned", "score": 0.88}
    assert seen == [("https://api.deepseek.com/v1/chat/completions", "deepseek-reasoner")]

    # Fallback to reasoning_content only when content is empty/null
    def fake_empty_content(url: str, **_kwargs: object) -> MagicMock:
        return _mock_response(
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "reasoning_content": '{"fallback_from": "reasoning_content"}',
                        }
                    }
                ]
            }
        )

    resp2 = UniversalLLMClient(AIConfig(provider="auto"), http_post=fake_empty_content).chat_json(
        system_prompt="sys",
        user_prompt="usr",
    )
    assert resp2.parsed_json == {"fallback_from": "reasoning_content"}


@pytest.mark.parametrize("fail_status", [401, 402, 404, 429, 500, 502, 503, 504])
def test_failover_on_all_error_status_codes_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
    fail_status: int,
) -> None:
    import requests as _req

    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-" + "DeepSeekFailKey1234567890")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-" + "NvidiaRecoverKey1234567890")
    monkeypatch.setenv("AI_PROVIDER_ORDER", "deepseek,nvidia")

    called_urls: list[str] = []

    def fake_post(url: str, **_kwargs: object) -> MagicMock:
        called_urls.append(url)
        if "api.deepseek.com" in url:
            return _mock_response({}, status_code=fail_status, text=f"HTTP {fail_status} error")
        return _mock_response({"choices": [{"message": {"content": '{"recovered": true}'}}]})

    client = UniversalLLMClient(
        AIConfig(provider="auto"),
        max_retries=1,
        retry_backoff_seconds=0.0,
        http_post=fake_post,
        sleep_fn=lambda _: None,
    )
    resp = client.chat_json(system_prompt="sys", user_prompt="usr")
    assert resp.provider == "nvidia"
    assert resp.parsed_json == {"recovered": True}
    assert any("api.deepseek.com" in u for u in called_urls)
    assert called_urls[-1] == "https://integrate.api.nvidia.com/v1/chat/completions"

    # Also verify requests.Timeout fails over cleanly
    timeout_urls: list[str] = []

    def fake_timeout_post(url: str, **_kwargs: object) -> MagicMock:
        timeout_urls.append(url)
        if "api.deepseek.com" in url:
            raise _req.Timeout("Read timed out after 45s")
        return _mock_response({"choices": [{"message": {"content": '{"recovered": "timeout"}'}}]})

    resp_to = UniversalLLMClient(
        AIConfig(provider="auto"),
        max_retries=1,
        retry_backoff_seconds=0.0,
        http_post=fake_timeout_post,
        sleep_fn=lambda _: None,
    ).chat_json(system_prompt="sys", user_prompt="usr")
    assert resp_to.provider == "nvidia"
    assert resp_to.parsed_json == {"recovered": "timeout"}
    assert any("api.deepseek.com" in u for u in timeout_urls)
    assert timeout_urls[-1] == "https://integrate.api.nvidia.com/v1/chat/completions"
