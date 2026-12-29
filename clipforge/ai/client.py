"""Universal multi-provider HTTP LLM client with retry, fallback, and strict JSON hygiene."""

from __future__ import annotations

import inspect
import json
import logging
import re
import time
from dataclasses import dataclass, replace
from typing import Any, Callable, Mapping, Sequence

import requests

from clipforge.ai.providers import (
    AIConfig,
    DEFAULT_ANTHROPIC_VERSION,
    DEFAULT_MAX_TOKENS,
    DEFAULT_TEMPERATURE,
    DEFAULT_TIMEOUT_SECONDS,
    GEMINI_FALLBACK_MODELS,
    ResolvedProviderTarget,
)
from clipforge.security import redact_secrets, validate_credentialed_url, validate_http_url

logger = logging.getLogger(__name__)

_DEFAULT_HTTP_POST = requests.post
_DEFAULT_HTTP_GET = requests.get
RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({408, 429, 500, 502, 503, 504})
_FENCE_BLOCK_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


class LLMError(RuntimeError):
    """Raised when all configured LLM providers fail (with secrets redacted)."""


@dataclass(frozen=True)
class LLMResponse:
    """Normalized response from any supported LLM provider."""

    text: str
    provider: str
    model: str
    parsed_json: dict[str, Any] | None = None
    status_code: int = 200
    attempts: int = 1


def _normalize_content_to_text(content: Any) -> str:
    """Normalize string or list-of-blocks content into a single plain string."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                if item.get("thought") is True or item.get("type") in ("thinking", "reasoning"):
                    continue
                txt = item.get("text")
                if isinstance(txt, str):
                    parts.append(txt)
        return "\n".join(parts)
    if content is None:
        return ""
    return str(content)


def extract_json_payload(
    content: Any,
    *,
    array_wrapper_key: str | None = None,
    required_keys: Sequence[str] = (),
) -> dict[str, Any]:
    """Extract and validate a JSON object from raw provider output.

    Strips markdown ````json fences, handles commentary around JSON blocks,
    and optionally wraps top-level JSON arrays under ``array_wrapper_key``.
    """
    text = _normalize_content_to_text(content).strip()
    if not text:
        raise ValueError("LLM response was empty; expected a JSON object.")

    candidates: list[str] = []
    fenced_matches = _FENCE_BLOCK_RE.findall(text)
    if fenced_matches:
        candidates.extend(m.strip() for m in fenced_matches if m.strip())

    stripped = text
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\s*```$", "", stripped).strip()
    if stripped not in candidates:
        candidates.append(stripped)
    if text not in candidates:
        candidates.append(text)

    decoder = json.JSONDecoder()
    for cand in candidates:
        try:
            loaded = json.loads(cand)
            if isinstance(loaded, dict):
                _validate_required_keys(loaded, required_keys)
                return loaded
            if isinstance(loaded, list) and array_wrapper_key:
                wrapped = {array_wrapper_key: loaded}
                _validate_required_keys(wrapped, required_keys)
                return wrapped
        except json.JSONDecodeError:
            pass

        # Scan balanced JSON objects/arrays embedded in prose
        for idx, ch in enumerate(cand):
            if ch not in "{[":
                continue
            try:
                loaded, _ = decoder.raw_decode(cand, idx)
            except json.JSONDecodeError:
                continue
            if isinstance(loaded, dict):
                _validate_required_keys(loaded, required_keys)
                return loaded
            if isinstance(loaded, list) and array_wrapper_key:
                wrapped = {array_wrapper_key: loaded}
                _validate_required_keys(wrapped, required_keys)
                return wrapped

    raise ValueError("LLM response did not contain a valid JSON object.")


def _validate_required_keys(payload: dict[str, Any], required_keys: Sequence[str]) -> None:
    missing = [k for k in required_keys if k not in payload]
    if missing:
        raise ValueError(f"LLM JSON response missing required key(s): {', '.join(missing)}")


def _build_openai_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if cleaned.endswith("/chat/completions"):
        return cleaned
    return f"{cleaned}/chat/completions"


def _build_anthropic_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if cleaned.endswith("/messages"):
        return cleaned
    return f"{cleaned}/messages"


def _build_gemini_url(base_url: str, model: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if cleaned.endswith(":generateContent"):
        return cleaned
    model_path = model.strip()
    if model_path.startswith("models/"):
        model_path = model_path[len("models/") :]
    return f"{cleaned}/models/{model_path}:generateContent"


def _build_gemini_models_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if "/models/" in cleaned:
        cleaned = cleaned.split("/models/", 1)[0]
    if cleaned.endswith("/models"):
        return cleaned
    return f"{cleaned}/models"


def _call_without_redirects(fn: Callable[..., Any], url: str, **kwargs: Any) -> Any:
    """Invoke HTTP request callable with allow_redirects=False when supported."""
    call_kwargs = dict(kwargs)
    try:
        sig = inspect.signature(fn)
        accepts_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD or p.name == "allow_redirects"
            for p in sig.parameters.values()
        )
        if accepts_kw:
            call_kwargs["allow_redirects"] = False
    except (TypeError, ValueError):
        pass
    resp = fn(url, **call_kwargs)
    status_code = getattr(resp, "status_code", None)
    if isinstance(status_code, int) and 300 <= status_code < 400:
        raise RuntimeError(f"HTTP redirect ({status_code}) rejected to protect provider credentials.")
    return resp


def _discover_gemini_models(
    base_url: str,
    api_key: str,
    *,
    timeout: int,
    get_fn: Callable[..., Any],
) -> list[str]:
    """Query Gemini GET /v1beta/models to discover active generateContent Flash models."""
    try:
        url = validate_credentialed_url(
            _build_gemini_models_url(base_url),
            has_credentials=bool(api_key),
            allow_loopback_http=True,
        )
        resp = _call_without_redirects(
            get_fn,
            url,
            headers={"x-goog-api-key": api_key},
            timeout=min(20, max(5, timeout)),
        )
        if getattr(resp, "status_code", 200) >= 400:
            return []
        payload = resp.json()
    except Exception:
        return []

    raw_models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(raw_models, list):
        return []

    flash_candidates: list[str] = []
    other_candidates: list[str] = []
    for item in raw_models:
        if not isinstance(item, dict):
            continue
        methods = item.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        name = str(item.get("name") or "").strip()
        if name.startswith("models/"):
            name = name[len("models/") :]
        if not name or "embedding" in name.lower() or "aqa" in name.lower():
            continue
        if "flash" in name.lower():
            flash_candidates.append(name)
        elif "gemini" in name.lower():
            other_candidates.append(name)
    # Prefer newer Flash models first (lexicographic descending favors 3.8 > 3.5 > 2.5)
    flash_candidates.sort(reverse=True)
    return flash_candidates + other_candidates


def _build_provider_request(
    target: ResolvedProviderTarget,
    *,
    system_prompt: str,
    user_prompt: str,
    temperature: float,
    max_tokens: int,
    json_mode: bool,
) -> tuple[str, dict[str, str], dict[str, Any]]:
    """Build (validated_url, headers, json_payload) for a specific provider target."""
    if target.protocol == "gemini":
        url = validate_credentialed_url(
            _build_gemini_url(target.base_url, target.model),
            has_credentials=bool(target.api_key),
            allow_loopback_http=True,
        )
        headers = {
            "x-goog-api-key": target.api_key,
            "Content-Type": "application/json",
        }
        gen_cfg: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        }
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_cfg,
        }
        if system_prompt.strip():
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        return url, headers, payload

    if target.protocol == "anthropic":
        url = validate_credentialed_url(
            _build_anthropic_url(target.base_url),
            has_credentials=bool(target.api_key),
            allow_loopback_http=True,
        )
        headers = {
            "x-api-key": target.api_key,
            "anthropic-version": DEFAULT_ANTHROPIC_VERSION,
            "Content-Type": "application/json",
        }
        payload = {
            "model": target.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        if system_prompt.strip():
            payload["system"] = system_prompt
        return url, headers, payload

    # Default: OpenAI-compatible protocol (openai, nvidia, groq, openrouter, deepseek, mistral, xai, custom)
    url = validate_credentialed_url(
        _build_openai_url(target.base_url),
        has_credentials=bool(target.api_key),
        allow_loopback_http=True,
    )
    headers = {"Content-Type": "application/json"}
    if target.api_key:
        headers["Authorization"] = f"Bearer {target.api_key}"
    if target.provider == "openrouter":
        headers["X-Title"] = "ClipForge"

    messages: list[dict[str, str]] = []
    if system_prompt.strip():
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": user_prompt})
    payload = {
        "model": target.model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": messages,
    }
    return url, headers, payload


def _parse_provider_response(target: ResolvedProviderTarget, body: dict[str, Any]) -> str:
    """Extract raw assistant text from Gemini, Anthropic, or OpenAI-compatible JSON."""
    if not isinstance(body, dict):
        raise ValueError(f"Expected JSON object response from {target.provider}.")

    if target.protocol == "gemini":
        candidates = body.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise ValueError("Gemini response contained no candidates.")
        first = candidates[0] if isinstance(candidates[0], dict) else {}
        content = first.get("content") if isinstance(first.get("content"), dict) else {}
        parts = content.get("parts")
        if not isinstance(parts, list):
            raise ValueError("Gemini response candidate contained no parts.")
        text = _normalize_content_to_text(parts)
        if not text.strip():
            raise ValueError("Gemini response parts contained no text.")
        return text

    if target.protocol == "anthropic":
        content_blocks = body.get("content")
        text = _normalize_content_to_text(content_blocks)
        if not text.strip():
            raise ValueError("Anthropic response contained no text content.")
        return text

    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError(f"{target.provider} response contained no choices.")
    first_choice = choices[0] if isinstance(choices[0], dict) else {}
    message = first_choice.get("message")
    if isinstance(message, dict) and (
        "content" in message or "reasoning_content" in message or "reasoning" in message
    ):
        text = _normalize_content_to_text(message.get("content"))
        if not text.strip():
            fallback_reasoning = message.get("reasoning_content")
            if fallback_reasoning is None:
                fallback_reasoning = message.get("reasoning")
            text = _normalize_content_to_text(fallback_reasoning)
    elif isinstance(first_choice.get("text"), str):
        text = first_choice["text"]
    else:
        raise ValueError(f"{target.provider} response choice missing message.content.")
    if not text.strip():
        raise ValueError(f"{target.provider} response message content was empty.")
    return text


class UniversalLLMClient:
    """Multi-provider LLM client with exponential-backoff retries and provider fallback."""

    def __init__(
        self,
        config: AIConfig | None = None,
        *,
        environ: Mapping[str, str] | None = None,
        max_retries: int = 2,
        retry_backoff_seconds: float = 1.0,
        http_post: Callable[..., Any] | None = None,
        http_get: Callable[..., Any] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        include_env_fallbacks: bool = False,
        provider_order: Sequence[str] | str | None = None,
        order_env_vars: Sequence[str] = ("AI_PROVIDER_ORDER",),
    ) -> None:
        self.config = config or AIConfig()
        self._environ = environ
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))
        self._http_post = http_post
        self._http_get = http_get
        self._sleep = sleep_fn or time.sleep
        self._include_env_fallbacks = bool(include_env_fallbacks)
        self._provider_order = provider_order
        self._order_env_vars = tuple(order_env_vars)

    def resolve_targets(self) -> list[ResolvedProviderTarget]:
        return self.config.resolve_targets(
            environ=self._environ,
            include_env_fallbacks=self._include_env_fallbacks,
            provider_order=self._provider_order,
            order_env_vars=self._order_env_vars,
        )

    @property
    def is_configured(self) -> bool:
        return len(self.resolve_targets()) > 0

    def chat_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout_seconds: int | None = None,
        json_mode: bool = False,
        http_post: Callable[..., Any] | None = None,
        http_get: Callable[..., Any] | None = None,
    ) -> LLMResponse:
        """Send a chat completion request across the resolved primary + fallback chain."""
        return self._execute_chat(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
            json_mode=json_mode,
            http_post=http_post,
            http_get=http_get,
        )

    def _execute_chat(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout_seconds: int | None = None,
        json_mode: bool = False,
        response_validator: Callable[[str], dict[str, Any]] | None = None,
        http_post: Callable[..., Any] | None = None,
        http_get: Callable[..., Any] | None = None,
    ) -> LLMResponse:
        targets = self.resolve_targets()
        if not targets:
            raise LLMError("No AI provider API key or custom endpoint is configured.")

        eff_temp = (
            float(temperature)
            if temperature is not None
            else float(
                self.config.temperature
                if self.config.temperature is not None
                else DEFAULT_TEMPERATURE
            )
        )
        eff_max_tokens = max(
            64,
            int(
                max_tokens
                if max_tokens is not None
                else (self.config.max_tokens or DEFAULT_MAX_TOKENS)
            ),
        )
        raw_timeout = max(
            10,
            int(
                timeout_seconds
                if timeout_seconds is not None
                else (self.config.timeout_seconds or DEFAULT_TIMEOUT_SECONDS)
            ),
        )
        has_fallback_path = len(targets) > 1 or any(t.protocol == "gemini" for t in targets)
        # Keep single-attempt wait bounded to 45s when fallback models or providers exist
        # so an overloaded upstream endpoint cannot stall 90s x retries before failing over.
        eff_timeout = (
            min(raw_timeout, DEFAULT_TIMEOUT_SECONDS)
            if has_fallback_path
            else raw_timeout
        )
        post_fn = http_post or self._http_post or requests.post
        explicit_get_fn = http_get or self._http_get
        can_auto_discover = explicit_get_fn is not None or (
            post_fn is _DEFAULT_HTTP_POST and requests.post is _DEFAULT_HTTP_POST
        )
        get_fn = explicit_get_fn or _DEFAULT_HTTP_GET
        secrets = self.config.all_known_secrets(environ=self._environ)
        explicit_fallbacks = bool(self.config.fallback_providers)

        errors: list[str] = []
        total_attempts = 0
        tried_by_target_idx: list[set[str]] = []

        for target_idx, target in enumerate(targets):
            has_later_target = target_idx < (len(targets) - 1)
            max_gemini_transient_hops = 2 if has_later_target else len(GEMINI_FALLBACK_MODELS)
            model_queue: list[str] = [target.model]
            tried_models: set[str] = set()
            tried_by_target_idx.append(tried_models)
            queued_static_fallbacks = False
            discovered_models = False
            transient_hops = 0

            def _enqueue_gemini_fallbacks(*, allow_discovery: bool = True) -> bool:
                nonlocal queued_static_fallbacks, discovered_models
                added = False
                if not queued_static_fallbacks:
                    queued_static_fallbacks = True
                    for fb in GEMINI_FALLBACK_MODELS:
                        norm_fb = fb.strip().removeprefix("models/")
                        if fb not in model_queue and norm_fb not in tried_models:
                            model_queue.append(fb)
                            added = True
                if (
                    allow_discovery
                    and not any(
                        m.strip().removeprefix("models/") not in tried_models
                        for m in model_queue
                    )
                    and not discovered_models
                ):
                    discovered_models = True
                    if can_auto_discover:
                        for disc in _discover_gemini_models(
                            target.base_url,
                            target.api_key,
                            timeout=eff_timeout,
                            get_fn=get_fn,
                        ):
                            norm_disc = disc.strip().removeprefix("models/")
                            if disc not in model_queue and norm_disc not in tried_models:
                                model_queue.append(disc)
                                added = True
                return added

            while model_queue:
                model_name = model_queue.pop(0)
                norm_model = model_name.strip().removeprefix("models/")
                if norm_model in tried_models:
                    continue
                tried_models.add(norm_model)
                cur_target = replace(target, model=model_name)

                try:
                    url, headers, payload = _build_provider_request(
                        cur_target,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        temperature=eff_temp,
                        max_tokens=eff_max_tokens,
                        json_mode=json_mode,
                    )
                except Exception as exc:
                    safe_msg = redact_secrets(str(exc), secrets)
                    errors.append(f"{cur_target.provider}: invalid request config ({safe_msg})")
                    continue

                for attempt in range(self.max_retries + 1):
                    total_attempts += 1
                    try:
                        resp = _call_without_redirects(
                            post_fn,
                            url,
                            headers=headers,
                            json=payload,
                            timeout=eff_timeout,
                        )
                        status_code = getattr(resp, "status_code", None)
                        if cur_target.protocol == "gemini" and status_code == 404:
                            err_snippet = redact_secrets(
                                str(getattr(resp, "text", "") or "")[:300], secrets
                            )
                            errors.append(
                                f"{cur_target.provider} ({cur_target.model}): HTTP 404 {err_snippet}".strip()
                            )
                            _enqueue_gemini_fallbacks()
                            if model_queue:
                                logger.warning(
                                    "Gemini model '%s' returned HTTP 404; trying fallback model '%s'.",
                                    cur_target.model,
                                    model_queue[0],
                                )
                            break
                        if isinstance(status_code, int) and status_code in RETRYABLE_STATUS_CODES:
                            err_snippet = redact_secrets(
                                str(getattr(resp, "text", "") or "")[:300], secrets
                            )
                            msg = f"{cur_target.provider} ({cur_target.model}) HTTP {status_code}: {err_snippet}".strip()
                            if (
                                cur_target.protocol == "gemini"
                                and not explicit_fallbacks
                                and transient_hops < max_gemini_transient_hops
                            ):
                                _enqueue_gemini_fallbacks(allow_discovery=False)
                                next_untried = next(
                                    (
                                        m
                                        for m in model_queue
                                        if m.strip().removeprefix("models/") not in tried_models
                                    ),
                                    None,
                                )
                                if next_untried is not None:
                                    transient_hops += 1
                                    errors.append(msg)
                                    logger.warning(
                                        "Gemini model '%s' returned HTTP %d; failing over immediately to '%s' (%d/%d).",
                                        cur_target.model,
                                        status_code,
                                        next_untried,
                                        transient_hops,
                                        max_gemini_transient_hops,
                                    )
                                    break
                            has_later_target = target_idx < (len(targets) - 1)
                            if (
                                cur_target.protocol == "gemini"
                                and not explicit_fallbacks
                                and transient_hops >= max_gemini_transient_hops
                                and has_later_target
                            ):
                                errors.append(msg)
                                logger.warning(
                                    "Gemini exhausted %d model failover attempts; advancing to next configured AI provider.",
                                    transient_hops + 1,
                                )
                                break
                            if attempt < self.max_retries:
                                delay = self.retry_backoff_seconds * (2**attempt)
                                logger.warning(
                                    "AI provider %s returned HTTP %d (attempt %d/%d); retrying in %.1fs.",
                                    cur_target.provider,
                                    status_code,
                                    attempt + 1,
                                    self.max_retries + 1,
                                    delay,
                                )
                                if delay > 0:
                                    self._sleep(delay)
                                continue
                            errors.append(msg)
                            break
                        if isinstance(status_code, int) and status_code >= 400:
                            err_snippet = redact_secrets(
                                str(getattr(resp, "text", "") or "")[:300], secrets
                            )
                            errors.append(
                                f"{cur_target.provider} ({cur_target.model}) HTTP {status_code}: {err_snippet}".strip()
                            )
                            logger.warning(
                                "AI provider %s (%s) returned HTTP %d; failing over to next target.",
                                cur_target.provider,
                                cur_target.model,
                                status_code,
                            )
                            break

                        resp.raise_for_status()
                        body = resp.json()
                        text = _parse_provider_response(cur_target, body)
                        parsed_json: dict[str, Any] | None = None
                        if response_validator is not None:
                            try:
                                parsed_json = response_validator(text)
                            except Exception as exc:
                                safe_err = redact_secrets(str(exc), secrets)
                                logger.warning(
                                    "AI provider %s (%s) returned invalid JSON (%s); failing over to next target.",
                                    cur_target.provider,
                                    cur_target.model,
                                    safe_err,
                                )
                                errors.append(
                                    f"{cur_target.provider} ({cur_target.model}): invalid JSON ({safe_err})"
                                )
                                break
                        return LLMResponse(
                            text=text,
                            provider=cur_target.provider,
                            model=cur_target.model,
                            parsed_json=parsed_json,
                            status_code=status_code if isinstance(status_code, int) else 200,
                            attempts=total_attempts,
                        )
                    except requests.HTTPError as exc:
                        resp_obj = getattr(exc, "response", None)
                        err_status = getattr(resp_obj, "status_code", None)
                        safe_err = redact_secrets(str(exc), secrets)
                        if cur_target.protocol == "gemini" and err_status == 404:
                            errors.append(f"{cur_target.provider} ({cur_target.model}): {safe_err}")
                            _enqueue_gemini_fallbacks(allow_discovery=True)
                            if model_queue:
                                logger.warning(
                                    "Gemini model '%s' returned HTTP 404; trying fallback model '%s'.",
                                    cur_target.model,
                                    model_queue[0],
                                )
                            break
                        if isinstance(err_status, int) and err_status in RETRYABLE_STATUS_CODES:
                            if (
                                cur_target.protocol == "gemini"
                                and not explicit_fallbacks
                                and transient_hops < max_gemini_transient_hops
                            ):
                                _enqueue_gemini_fallbacks(allow_discovery=False)
                                next_untried = next(
                                    (
                                        m
                                        for m in model_queue
                                        if m.strip().removeprefix("models/") not in tried_models
                                    ),
                                    None,
                                )
                                if next_untried is not None:
                                    transient_hops += 1
                                    errors.append(f"{cur_target.provider} ({cur_target.model}): {safe_err}")
                                    logger.warning(
                                        "Gemini model '%s' hit HTTP %d; failing over immediately to '%s' (%d/%d).",
                                        cur_target.model,
                                        err_status,
                                        next_untried,
                                        transient_hops,
                                        max_gemini_transient_hops,
                                    )
                                    break
                            has_later_target = target_idx < (len(targets) - 1)
                            if (
                                cur_target.protocol == "gemini"
                                and not explicit_fallbacks
                                and transient_hops >= max_gemini_transient_hops
                                and has_later_target
                            ):
                                errors.append(f"{cur_target.provider} ({cur_target.model}): {safe_err}")
                                break
                        if isinstance(err_status, int) and err_status in RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                            delay = self.retry_backoff_seconds * (2**attempt)
                            logger.warning(
                                "AI provider %s hit retryable HTTP %d (attempt %d/%d); retrying in %.1fs.",
                                cur_target.provider,
                                err_status,
                                attempt + 1,
                                self.max_retries + 1,
                                delay,
                            )
                            if delay > 0:
                                self._sleep(delay)
                            continue
                        errors.append(f"{cur_target.provider}: {safe_err}")
                        break
                    except requests.RequestException as exc:
                        safe_err = redact_secrets(str(exc), secrets)
                        if (
                            cur_target.protocol == "gemini"
                            and not explicit_fallbacks
                            and transient_hops < max_gemini_transient_hops
                        ):
                            _enqueue_gemini_fallbacks(allow_discovery=False)
                            next_untried = next(
                                (
                                    m
                                    for m in model_queue
                                    if m.strip().removeprefix("models/") not in tried_models
                                ),
                                None,
                            )
                            if next_untried is not None:
                                transient_hops += 1
                                errors.append(f"{cur_target.provider} ({cur_target.model}): {safe_err}")
                                logger.warning(
                                    "Gemini model '%s' failed (%s); failing over immediately to '%s' (%d/%d).",
                                    cur_target.model,
                                    safe_err,
                                    next_untried,
                                    transient_hops,
                                    max_gemini_transient_hops,
                                )
                                break
                        has_later_target = target_idx < (len(targets) - 1)
                        if (
                            cur_target.protocol == "gemini"
                            and not explicit_fallbacks
                            and transient_hops >= max_gemini_transient_hops
                            and has_later_target
                        ):
                            errors.append(f"{cur_target.provider} ({cur_target.model}): {safe_err}")
                            break
                        if attempt < self.max_retries:
                            delay = self.retry_backoff_seconds * (2**attempt)
                            logger.warning(
                                "AI provider %s network error (%s) (attempt %d/%d); retrying in %.1fs.",
                                cur_target.provider,
                                safe_err,
                                attempt + 1,
                                self.max_retries + 1,
                                delay,
                            )
                            if delay > 0:
                                self._sleep(delay)
                            continue
                        errors.append(f"{cur_target.provider}: {safe_err}")
                        break
                    except Exception as exc:
                        safe_err = redact_secrets(str(exc), secrets)
                        errors.append(f"{cur_target.provider}: {safe_err}")
                        break
                if (
                    cur_target.protocol == "gemini"
                    and not explicit_fallbacks
                    and has_later_target
                    and transient_hops >= max_gemini_transient_hops
                ):
                    break

        # Final safety pass: if explicit fallback_providers were configured and every target failed,
        # try alternate Gemini Flash models once on Gemini targets before giving up.
        if explicit_fallbacks:
            for target_idx, target in enumerate(targets):
                if target.protocol != "gemini":
                    continue
                tried_set = tried_by_target_idx[target_idx]
                for fb_model in GEMINI_FALLBACK_MODELS[:3]:
                    norm_fb = fb_model.strip().removeprefix("models/")
                    if norm_fb in tried_set:
                        continue
                    tried_set.add(norm_fb)
                    cur_target = replace(target, model=fb_model)
                    try:
                        url, headers, payload = _build_provider_request(
                            cur_target,
                            system_prompt=system_prompt,
                            user_prompt=user_prompt,
                            temperature=eff_temp,
                            max_tokens=eff_max_tokens,
                            json_mode=json_mode,
                        )
                        total_attempts += 1
                        resp = _call_without_redirects(
                            post_fn,
                            url,
                            headers=headers,
                            json=payload,
                            timeout=eff_timeout,
                        )
                        status_code = getattr(resp, "status_code", None)
                        if isinstance(status_code, int) and status_code in RETRYABLE_STATUS_CODES:
                            err_snippet = redact_secrets(
                                str(getattr(resp, "text", "") or "")[:300], secrets
                            )
                            errors.append(
                                f"{cur_target.provider} ({cur_target.model}) HTTP {status_code}: {err_snippet}".strip()
                            )
                            continue
                        resp.raise_for_status()
                        text = _parse_provider_response(cur_target, resp.json())
                        parsed_json: dict[str, Any] | None = None
                        if response_validator is not None:
                            parsed_json = response_validator(text)
                        return LLMResponse(
                            text=text,
                            provider=cur_target.provider,
                            model=cur_target.model,
                            parsed_json=parsed_json,
                            status_code=status_code if isinstance(status_code, int) else 200,
                            attempts=total_attempts,
                        )
                    except Exception as exc:
                        errors.append(
                            f"{cur_target.provider} ({cur_target.model}): {redact_secrets(str(exc), secrets)}"
                        )

        summary = " | ".join(errors) if errors else "Unknown AI provider failure"
        raise LLMError(redact_secrets(summary, secrets))

    def chat_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout_seconds: int | None = None,
        array_wrapper_key: str | None = None,
        required_keys: Sequence[str] = (),
        http_post: Callable[..., Any] | None = None,
        http_get: Callable[..., Any] | None = None,
    ) -> LLMResponse:
        """Send a chat completion request and return an LLMResponse with validated parsed_json."""
        return self._execute_chat(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
            json_mode=True,
            response_validator=lambda text: extract_json_payload(
                text,
                array_wrapper_key=array_wrapper_key,
                required_keys=required_keys,
            ),
            http_post=http_post,
            http_get=http_get,
        )
