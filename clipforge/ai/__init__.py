"""Universal multi-provider AI/LLM client package for ClipForge."""

from clipforge.ai.client import (
    LLMError,
    LLMResponse,
    UniversalLLMClient,
    extract_json_payload,
)
from clipforge.ai.providers import (
    AIConfig,
    AUTO_DETECTION_ORDER,
    GEMINI_FALLBACK_MODELS,
    PROVIDER_SPECS,
    ProviderSpec,
    ResolvedProviderTarget,
    SUPPORTED_AI_PROVIDERS,
    coerce_ai_config,
    normalize_provider_name,
    parse_provider_order,
    resolve_provider_chain,
    split_api_keys,
)

__all__ = [
    "AIConfig",
    "AUTO_DETECTION_ORDER",
    "GEMINI_FALLBACK_MODELS",
    "LLMError",
    "LLMResponse",
    "PROVIDER_SPECS",
    "ProviderSpec",
    "ResolvedProviderTarget",
    "SUPPORTED_AI_PROVIDERS",
    "UniversalLLMClient",
    "coerce_ai_config",
    "extract_json_payload",
    "normalize_provider_name",
    "parse_provider_order",
    "resolve_provider_chain",
    "split_api_keys",
]
