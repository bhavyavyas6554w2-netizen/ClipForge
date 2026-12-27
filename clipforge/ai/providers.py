"""Provider registry, env auto-detection, and configuration models for ClipForge's multi-provider AI layer."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Mapping

logger = logging.getLogger(__name__)

DEFAULT_TEMPERATURE = 0.2
DEFAULT_MAX_TOKENS = 2048
DEFAULT_TIMEOUT_SECONDS = 45
DEFAULT_ANTHROPIC_VERSION = "2023-06-01"
GEMINI_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3.8-flash",
    "gemini-flash-latest",
    "gemini-2.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-2.0-flash",
)


@dataclass(frozen=True)
class ProviderSpec:
    """Static metadata for a supported LLM provider."""

    name: str
    display_name: str
    protocol: str  # "gemini" | "anthropic" | "openai"
    env_var: str
    default_base_url: str
    default_model: str
    notes: str = ""


PROVIDER_SPECS: dict[str, ProviderSpec] = {
    "gemini": ProviderSpec(
        name="gemini",
        display_name="Google Gemini",
        protocol="gemini",
        env_var="GEMINI_API_KEY",
        default_base_url="https://generativelanguage.googleapis.com/v1beta",
        default_model="gemini-3.8-flash",
        notes="Official Gemini generateContent REST API via x-goog-api-key header.",
    ),
    "openai": ProviderSpec(
        name="openai",
        display_name="OpenAI",
        protocol="openai",
        env_var="OPENAI_API_KEY",
        default_base_url="https://api.openai.com/v1",
        default_model="gpt-4o-mini",
        notes="Official OpenAI Chat Completions API.",
    ),
    "anthropic": ProviderSpec(
        name="anthropic",
        display_name="Anthropic Claude",
        protocol="anthropic",
        env_var="ANTHROPIC_API_KEY",
        default_base_url="https://api.anthropic.com/v1",
        default_model="claude-sonnet-4-20250514",
        notes="Official Anthropic Messages API with x-api-key and anthropic-version headers.",
    ),
    "nvidia": ProviderSpec(
        name="nvidia",
        display_name="NVIDIA NIM",
        protocol="openai",
        env_var="NVIDIA_API_KEY",
        default_base_url="https://integrate.api.nvidia.com/v1",
        default_model="meta/llama-3.3-70b-instruct",
        notes="NVIDIA NIM OpenAI-compatible inference endpoint.",
    ),
    "groq": ProviderSpec(
        name="groq",
        display_name="Groq",
        protocol="openai",
        env_var="GROQ_API_KEY",
        default_base_url="https://api.groq.com/openai/v1",
        default_model="llama-3.3-70b-versatile",
        notes="Ultra-fast Groq OpenAI-compatible inference endpoint.",
    ),
    "openrouter": ProviderSpec(
        name="openrouter",
        display_name="OpenRouter",
        protocol="openai",
        env_var="OPENROUTER_API_KEY",
        default_base_url="https://openrouter.ai/api/v1",
        default_model="openai/gpt-4o-mini",
        notes="Multi-model router via OpenRouter OpenAI-compatible API.",
    ),
    "deepseek": ProviderSpec(
        name="deepseek",
        display_name="DeepSeek",
        protocol="openai",
        env_var="DEEPSEEK_API_KEY",
        default_base_url="https://api.deepseek.com/v1",
        default_model="deepseek-chat",
        notes="Official DeepSeek OpenAI-compatible chat API.",
    ),
    "mistral": ProviderSpec(
        name="mistral",
        display_name="Mistral",
        protocol="openai",
        env_var="MISTRAL_API_KEY",
        default_base_url="https://api.mistral.ai/v1",
        default_model="mistral-small-latest",
        notes="Official Mistral OpenAI-compatible chat API.",
    ),
    "xai": ProviderSpec(
        name="xai",
        display_name="xAI Grok",
        protocol="openai",
        env_var="XAI_API_KEY",
        default_base_url="https://api.x.ai/v1",
        default_model="grok-3-mini",
        notes="Official xAI Grok OpenAI-compatible API.",
    ),
    "custom": ProviderSpec(
        name="custom",
        display_name="Custom OpenAI-Compatible",
        protocol="openai",
        env_var="LLM_API_KEY",
        default_base_url="",
        default_model="gpt-4o-mini",
        notes="Self-hosted vLLM, Ollama, LM Studio, or any OpenAI-compatible endpoint.",
    ),
}

AUTO_DETECTION_ORDER: tuple[str, ...] = (
    "gemini",
    "openai",
    "anthropic",
    "nvidia",
    "groq",
    "openrouter",
    "deepseek",
    "mistral",
    "xai",
)

SUPPORTED_AI_PROVIDERS: tuple[str, ...] = ("auto",) + AUTO_DETECTION_ORDER + ("custom",)

PROVIDER_ALIASES: dict[str, str] = {
    "google": "gemini",
    "google_gemini": "gemini",
    "claude": "anthropic",
    "nim": "nvidia",
    "nvidia_nim": "nvidia",
    "grok": "xai",
    "openai_compatible": "custom",
    "ollama": "custom",
    "vllm": "custom",
    "freellm": "custom",
}


def normalize_provider_name(raw: str | None, *, default: str = "auto") -> str:
    """Normalize a provider identifier or alias into a supported provider name."""
    cleaned = str(raw or "").strip().lower().replace("-", "_")
    if not cleaned:
        return default
    cleaned = PROVIDER_ALIASES.get(cleaned, cleaned)
    if cleaned in SUPPORTED_AI_PROVIDERS:
        return cleaned
    logger.warning("Unknown AI provider '%s'; falling back to '%s'.", raw, default)
    return default


def split_api_keys(raw: str | None) -> tuple[str, ...]:
    """Split an optional comma-separated API key string into deduplicated non-empty keys."""
    if not raw:
        return ()
    seen: list[str] = []
    for part in str(raw).split(","):
        cleaned = part.strip()
        if cleaned and cleaned not in seen:
            seen.append(cleaned)
    return tuple(seen)


def _infer_provider_from_key(api_key: str) -> str:
    """Infer a likely provider from an explicit key prefix when provider='auto'."""
    key = api_key.strip()
    if key.startswith("AIza"):
        return "gemini"
    if key.startswith("sk-ant-"):
        return "anthropic"
    if key.startswith("nvapi-"):
        return "nvidia"
    if key.startswith("gsk_"):
        return "groq"
    if key.startswith("sk-or-"):
        return "openrouter"
    if key.startswith("xai-"):
        return "xai"
    return "openai"


@dataclass(frozen=True)
class ResolvedProviderTarget:
    """Concrete, ready-to-invoke provider target (never serialized to config.json)."""

    provider: str
    protocol: str
    api_key: str
    base_url: str
    model: str


@dataclass(frozen=True)
class AIConfig:
    """Top-level configuration for ClipForge's multi-provider LLM client."""

    provider: str = "auto"
    model: str = ""
    base_url: str = ""
    temperature: float = DEFAULT_TEMPERATURE
    max_tokens: int = DEFAULT_MAX_TOKENS
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS
    fallback_providers: tuple[str, ...] = ()
    api_key: str | None = None
    extra_api_keys: tuple[str, ...] = ()
    legacy_freellm_model: str | None = None

    @property
    def is_configured(self) -> bool:
        """Return True if at least one usable provider target is available."""
        return len(self.resolve_targets()) > 0

    def resolve_targets(
        self,
        environ: Mapping[str, str] | None = None,
        *,
        include_env_fallbacks: bool = False,
    ) -> list[ResolvedProviderTarget]:
        """Resolve ordered primary + fallback provider targets from config and env vars."""
        return resolve_provider_chain(
            self,
            environ=environ,
            include_env_fallbacks=include_env_fallbacks,
        )

    def all_known_secrets(
        self,
        environ: Mapping[str, str] | None = None,
    ) -> list[str]:
        """Return all configured API key strings for secret redaction."""
        env = os.environ if environ is None else environ
        secrets: list[str] = []
        for candidate in (
            self.api_key,
            *self.extra_api_keys,
            env.get("LLM_API_KEY"),
            env.get("FREELLM_API_KEY"),
            *(env.get(PROVIDER_SPECS[p].env_var) for p in AUTO_DETECTION_ORDER),
        ):
            for key in split_api_keys(candidate):
                if key not in secrets:
                    secrets.append(key)
        return secrets


def _dedupe_keys(*groups: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    for grp in groups:
        for key in grp:
            if key and key not in out:
                out.append(key)
    return out


def resolve_provider_chain(
    ai_cfg: AIConfig,
    environ: Mapping[str, str] | None = None,
    *,
    include_env_fallbacks: bool = False,
) -> list[ResolvedProviderTarget]:
    """Build ordered list of concrete provider targets (primary keys -> fallback providers).

    Auto-detection order (when provider == 'auto'):
      1. Explicit LLM_PROVIDER + LLM_API_KEY
      2. GEMINI_API_KEY -> openai -> anthropic -> nvidia -> groq -> openrouter -> deepseek -> mistral -> xai
      3. LLM_API_KEY + LLM_BASE_URL -> custom
      4. Legacy FREELLM_API_KEY + FREELLM_BASE_URL -> custom
    """
    env = os.environ if environ is None else environ

    env_provider_raw = (env.get("LLM_PROVIDER") or "").strip()
    env_provider = normalize_provider_name(env_provider_raw, default="auto") if env_provider_raw else ""
    env_api_keys = split_api_keys(env.get("LLM_API_KEY"))
    env_base_url = (env.get("LLM_BASE_URL") or "").strip()
    env_model = (env.get("LLM_MODEL") or "").strip()

    freellm_keys = split_api_keys(env.get("FREELLM_API_KEY"))
    freellm_base_url = (env.get("FREELLM_BASE_URL") or "").strip()
    freellm_model = (env.get("FREELLM_MODEL") or "").strip()

    cfg_provider = normalize_provider_name(ai_cfg.provider, default="auto")
    effective_provider = env_provider or cfg_provider
    cfg_base_url = (ai_cfg.base_url or "").strip()
    cfg_model = (ai_cfg.model or "").strip()
    explicit_cfg_keys = _dedupe_keys(split_api_keys(ai_cfg.api_key), ai_cfg.extra_api_keys)

    targets: list[ResolvedProviderTarget] = []

    def _keys_for_provider(prov: str, *, is_primary: bool) -> list[str]:
        spec = PROVIDER_SPECS[prov]
        dedicated = split_api_keys(env.get(spec.env_var))
        if is_primary:
            if prov == "custom":
                return _dedupe_keys(explicit_cfg_keys, env_api_keys, freellm_keys)
            if env_provider == prov and env_api_keys:
                return _dedupe_keys(explicit_cfg_keys, env_api_keys, dedicated)
            if cfg_provider == prov and env_api_keys:
                return _dedupe_keys(explicit_cfg_keys, env_api_keys, dedicated)
            return _dedupe_keys(explicit_cfg_keys, dedicated)
        if prov == "custom":
            return _dedupe_keys(env_api_keys, freellm_keys)
        return list(dedicated)

    def _base_url_for_provider(prov: str, *, is_primary: bool) -> str:
        spec = PROVIDER_SPECS[prov]
        if is_primary:
            if cfg_base_url:
                return cfg_base_url
            if (env_provider == prov or cfg_provider == prov or prov == "custom") and env_base_url:
                return env_base_url
            if prov == "custom" and freellm_base_url:
                return freellm_base_url
            return spec.default_base_url
        if prov == "custom":
            return cfg_base_url or env_base_url or freellm_base_url
        return spec.default_base_url

    def _model_for_provider(prov: str, *, is_primary: bool) -> str:
        spec = PROVIDER_SPECS[prov]
        if is_primary:
            if env_model:
                return env_model
            if cfg_model:
                return cfg_model
            if prov == "custom":
                if freellm_model:
                    return freellm_model
                if ai_cfg.legacy_freellm_model:
                    return ai_cfg.legacy_freellm_model
            return spec.default_model
        if prov == "custom":
            if freellm_model:
                return freellm_model
            if env_model and (not env_provider or env_provider == "custom"):
                return env_model
            return ai_cfg.legacy_freellm_model or spec.default_model
        return spec.default_model

    def _append_provider(prov: str, *, is_primary: bool) -> bool:
        if prov not in PROVIDER_SPECS:
            return False
        spec = PROVIDER_SPECS[prov]
        base_url = _base_url_for_provider(prov, is_primary=is_primary)
        keys = _keys_for_provider(prov, is_primary=is_primary)
        if prov == "custom":
            if not base_url:
                return False
            # Allow local unauthenticated servers (e.g. Ollama) only when custom is explicitly selected
            if not keys:
                if is_primary and effective_provider == "custom":
                    keys = [""]
                else:
                    return False
        elif not keys:
            return False

        model = _model_for_provider(prov, is_primary=is_primary)
        for key in keys:
            target = ResolvedProviderTarget(
                provider=prov,
                protocol=spec.protocol,
                api_key=key,
                base_url=base_url,
                model=model,
            )
            if target not in targets:
                targets.append(target)
        return True

    primary_prov: str | None = None
    if effective_provider != "auto":
        if _append_provider(effective_provider, is_primary=True):
            primary_prov = effective_provider
    else:
        # 1. Explicit AIConfig key (standalone Python construction)
        if explicit_cfg_keys:
            inferred = "custom" if (cfg_base_url or env_base_url) else _infer_provider_from_key(explicit_cfg_keys[0])
            if _append_provider(inferred, is_primary=True):
                primary_prov = inferred
        # 2. Explicit LLM_PROVIDER + LLM_API_KEY already handled when effective_provider != "auto"
        # 3. Standard provider env vars in priority order
        if primary_prov is None:
            for cand_prov in AUTO_DETECTION_ORDER:
                if _append_provider(cand_prov, is_primary=True):
                    primary_prov = cand_prov
                    break
        # 4. Generic custom OpenAI-compatible env vars (LLM_API_KEY + LLM_BASE_URL)
        if primary_prov is None and env_api_keys and (cfg_base_url or env_base_url):
            if _append_provider("custom", is_primary=True):
                primary_prov = "custom"
        # 5. Legacy FreeLLMAPI env vars (FREELLM_API_KEY + FREELLM_BASE_URL)
        if primary_prov is None and freellm_keys and (cfg_base_url or freellm_base_url):
            if _append_provider("custom", is_primary=True):
                primary_prov = "custom"

    # Append explicit fallback_providers if configured
    for raw_fb in ai_cfg.fallback_providers:
        fb_prov = normalize_provider_name(raw_fb, default="auto")
        if fb_prov in {"auto", primary_prov or ""}:
            continue
        _append_provider(fb_prov, is_primary=False)

    # When provider is "auto" (or un-constrained "gemini" without explicit fallback_providers),
    # or when include_env_fallbacks=True (e.g. healer), allow other env-configured providers
    # (including custom/FreeLLM) as automatic fallback targets.
    if (
        not ai_cfg.fallback_providers
        and primary_prov is not None
        and (
            include_env_fallbacks
            or effective_provider == "auto"
            or (not env_provider and cfg_provider == "gemini")
        )
    ):
        for cand_prov in AUTO_DETECTION_ORDER:
            if cand_prov != primary_prov:
                _append_provider(cand_prov, is_primary=False)
        if primary_prov != "custom" and (
            (env_api_keys and (cfg_base_url or env_base_url))
            or (freellm_keys and (cfg_base_url or freellm_base_url))
        ):
            _append_provider("custom", is_primary=False)

    return targets


def coerce_ai_config(
    ai_cfg: AIConfig | None = None,
    freellm_cfg: object | None = None,
) -> AIConfig | None:
    """Resolve an active AIConfig from either ``ai_cfg`` or legacy ``freellm_cfg``."""
    if ai_cfg is not None and ai_cfg.is_configured:
        return ai_cfg

    if freellm_cfg is not None:
        if isinstance(freellm_cfg, AIConfig):
            return freellm_cfg
        if getattr(freellm_cfg, "is_configured", False):
            base_url = str(getattr(freellm_cfg, "base_url", "") or "").strip()
            api_key = getattr(freellm_cfg, "api_key", None)
            if base_url and api_key:
                return AIConfig(
                    provider="custom",
                    api_key=str(api_key),
                    base_url=base_url,
                    model=str(getattr(freellm_cfg, "model", "") or ""),
                    timeout_seconds=int(
                        getattr(freellm_cfg, "timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
                        or DEFAULT_TIMEOUT_SECONDS
                    ),
                )

    return ai_cfg

