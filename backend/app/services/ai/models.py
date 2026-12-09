"""One place that turns an `ai_models` row into a pydantic-ai model.

Used by the chat agent, the processing pipeline and the model "Test" button,
so every LLM call goes through pydantic-ai: retries, thinking and usage
tracking work the same everywhere.

Cloud providers (OpenAI, Anthropic, Gemini) use pydantic-ai's own model
profiles. Open models served through OpenAI-compatible APIs (Ollama, vLLM,
Groq) are unknown to those profiles. pydantic-ai doesn't know gpt-oss always
reasons, and claims every one of them can read images. So their profile is
corrected from the capabilities stored on the row, which come from Ollama's
`/api/show` or the name rules below.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import httpx
from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings

from app.config import settings as app_settings
from app.logging import get_logger
from app.models.ai_model import AIModelProvider

logger = get_logger(__name__)

# Long read timeout: local models can take minutes for the first token.
_HTTP_TIMEOUT = httpx.Timeout(connect=10.0, read=600.0, write=30.0, pool=10.0)
_http_clients: dict[str, httpx.AsyncClient] = {}

_OPEN_PROVIDERS = {
    AIModelProvider.OLLAMA,
    AIModelProvider.VLLM,
    AIModelProvider.GROQ,
    AIModelProvider.OPENROUTER,
    AIModelProvider.LOCAL,
}
_GROQ_URL = "https://api.groq.com/openai/v1"

# Capability flags stored in ai_models.capabilities (the UI reads these too).
THINKING = "thinking"
THINKING_BUDGET = "thinking_budget"
THINKING_ALWAYS_ON = "thinking_always_on"
VISION = "vision"


def _http_client(base_url: str) -> httpx.AsyncClient:
    if base_url not in _http_clients:
        _http_clients[base_url] = httpx.AsyncClient(timeout=_HTTP_TIMEOUT)
    return _http_clients[base_url]


async def close_http_clients() -> None:
    for client in _http_clients.values():
        await client.aclose()
    _http_clients.clear()


def _v1(url: str) -> str:
    url = url.rstrip("/")
    return url if url.endswith("/v1") else f"{url}/v1"


# ---------------------------------------------------------------------------
# Capabilities
# ---------------------------------------------------------------------------


def name_rule_capabilities(model_name: str) -> list[str]:
    """Capabilities of well-known open models, by name.

    gpt-oss always reasons and takes low/medium/high effort. qwen3 and
    deepseek-r1 style models can think. Used for vLLM and Groq, where there's
    no `/api/show` to ask.
    """
    name = model_name.lower()
    if "gpt-oss" in name:
        return [THINKING, THINKING_BUDGET, THINKING_ALWAYS_ON]
    if any(k in name for k in ("qwen3", "deepseek-r1", "qwq", "magistral")):
        return [THINKING]
    return []


async def detect_capabilities(
    provider: AIModelProvider,
    model_name: str,
    base_url: str = "",
    api_key: str = "",
    org_id: uuid.UUID | None = None,
) -> list[str]:
    """Capabilities for a model, for storing on its ai_models row."""
    if provider == AIModelProvider.LOCAL and org_id:
        # Ollama answers /api/show through the bridge; LM Studio and
        # llama-server don't have it, so name rules are the fallback.
        from app.services.ai.bridge import bridge_client

        try:
            return await _ollama_capabilities(
                model_name,
                base_url or "http://localhost:11434",
                client=bridge_client(org_id, _HTTP_TIMEOUT),
            )
        except (httpx.HTTPError, ValueError):
            return name_rule_capabilities(model_name)
    if provider == AIModelProvider.OLLAMA:
        return await _ollama_capabilities(model_name, base_url, api_key)
    if provider == AIModelProvider.OPENROUTER:
        return await _openrouter_capabilities(model_name)
    if provider in _OPEN_PROVIDERS:
        return name_rule_capabilities(model_name)
    # Cloud: ask pydantic-ai's profile.
    profile = _build(provider, model_name, base_url, api_key="unused", caps=None).profile
    caps: list[str] = []
    if profile.get("supports_thinking"):
        caps += [THINKING, THINKING_BUDGET]
        if profile.get("thinking_always_enabled"):
            caps.append(THINKING_ALWAYS_ON)
    if profile.get("supports_image_input"):
        caps.append(VISION)
    return caps


async def _ollama_capabilities(
    model_name: str, base_url: str, api_key: str = "", client: httpx.AsyncClient | None = None,
) -> list[str]:
    base = (base_url or app_settings.llm.ollama_base_url).rstrip("/").removesuffix("/v1")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}  # Ollama Cloud
    if client is not None:
        resp = await client.post(f"{base}/api/show", json={"model": model_name}, headers=headers)
    else:
        async with httpx.AsyncClient(timeout=10) as own:
            resp = await own.post(f"{base}/api/show", json={"model": model_name}, headers=headers)
    resp.raise_for_status()
    data = resp.json()
    ollama_caps = data.get("capabilities", []) or []
    caps = name_rule_capabilities(model_name)
    if "thinking" in ollama_caps and THINKING not in caps:
        caps.append(THINKING)
    if "vision" in ollama_caps:
        caps.append(VISION)
    return caps


async def _openrouter_capabilities(model_name: str) -> list[str]:
    """OpenRouter's public model list says what each model takes and supports."""
    caps = name_rule_capabilities(model_name)
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get("https://openrouter.ai/api/v1/models")
        resp.raise_for_status()
    info = next((m for m in resp.json().get("data", []) if m.get("id") == model_name), None)
    if not info:
        return caps
    if "reasoning" in (info.get("supported_parameters") or []) and THINKING not in caps:
        caps.append(THINKING)
    if "image" in ((info.get("architecture") or {}).get("input_modalities") or []):
        caps.append(VISION)
    return caps


def _open_model_profile(caps: list[str]) -> dict[str, Any]:
    """Profile overrides for an open model, from its stored capabilities."""
    profile: dict[str, Any] = {
        "supports_thinking": THINKING in caps,
        "thinking_always_enabled": THINKING_ALWAYS_ON in caps,
        "supports_image_input": VISION in caps,
    }
    if THINKING_BUDGET in caps:
        profile["openai_reasoning_efforts"] = frozenset({"low", "medium", "high"})
    return profile


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


def model_from_row(row: Any) -> Model:
    """Build the pydantic-ai model for an `ai_models` row."""
    return _build(
        AIModelProvider(row["provider"]),
        row["model"],
        (row["base_url"] or "").strip(),
        row["api_key"] or "",
        caps=list(row["capabilities"] or []),
        context_length=row["context_length"],
        org_id=row.get("org_id"),
    )


def _build(
    provider: AIModelProvider,
    model_name: str,
    base_url: str,
    api_key: str,
    caps: list[str] | None,
    context_length: int | None = None,
    org_id: uuid.UUID | None = None,
) -> Model:
    from pydantic_ai.profiles import ModelProfile

    def profile_for(prov: Any, extra: dict[str, Any]) -> Any:
        """The provider's profile for this model plus our overrides, or None for no change."""
        if context_length:
            extra = {**extra, "context_window": int(context_length)}
        if not extra:
            return None
        return ModelProfile(**{**(prov.model_profile(model_name) or {}), **extra})

    match provider:
        case (
            AIModelProvider.OPENAI
            | AIModelProvider.VLLM
            | AIModelProvider.GROQ
            | AIModelProvider.OLLAMA
            | AIModelProvider.OPENROUTER
            | AIModelProvider.LOCAL
        ):
            from pydantic_ai.models.openai import OpenAIChatModel
            from pydantic_ai.providers.openai import OpenAIProvider

            if provider == AIModelProvider.OLLAMA:
                from pydantic_ai.providers.ollama import OllamaProvider

                url = _v1(base_url or app_settings.llm.ollama_base_url)
                # api_key is for Ollama Cloud (base URL https://ollama.com); local needs none.
                prov: Any = OllamaProvider(
                    base_url=url, api_key=api_key or None, http_client=_http_client(url)
                )
            elif provider == AIModelProvider.VLLM:
                url = _v1(base_url or app_settings.llm.vllm_base_url)
                prov = OpenAIProvider(
                    base_url=url, api_key=api_key or "unused", http_client=_http_client(url)
                )
            elif provider == AIModelProvider.LOCAL:
                from app.services.ai.bridge import PLACEHOLDER_KEY, bridge_client

                if org_id is None:
                    raise ValueError("A local model needs its organization to find the browser tab")
                url = _v1(base_url or "http://localhost:11434")
                prov = OpenAIProvider(
                    base_url=url,
                    api_key=api_key or PLACEHOLDER_KEY,
                    http_client=bridge_client(org_id, _HTTP_TIMEOUT),
                )
            elif provider == AIModelProvider.OPENROUTER:
                from pydantic_ai.providers.openrouter import OpenRouterProvider

                prov = OpenRouterProvider(api_key=api_key, app_title="Archiva")
            elif provider == AIModelProvider.GROQ:
                prov = OpenAIProvider(base_url=base_url or _GROQ_URL, api_key=api_key)
            else:
                prov = OpenAIProvider(api_key=api_key, base_url=base_url or None)

            extra = (
                _open_model_profile(caps)
                if provider in _OPEN_PROVIDERS and caps is not None
                else {}
            )
            return OpenAIChatModel(model_name, provider=prov, profile=profile_for(prov, extra))

        case AIModelProvider.ANTHROPIC:
            from pydantic_ai.models.anthropic import AnthropicModel
            from pydantic_ai.providers.anthropic import AnthropicProvider

            aprov = AnthropicProvider(api_key=api_key)
            return AnthropicModel(model_name, provider=aprov, profile=profile_for(aprov, {}))

        case AIModelProvider.GEMINI:
            from pydantic_ai.models.google import GoogleModel
            from pydantic_ai.providers.google import GoogleProvider

            gprov = GoogleProvider(api_key=api_key)
            return GoogleModel(model_name, provider=gprov, profile=profile_for(gprov, {}))

    raise ValueError(f"Unknown provider: {provider}")


def context_window(model: Model, default: int = 32_000) -> int:
    """Tokens the model can take (row setting or known profile value), else a safe default."""
    return int(model.profile.get("context_window") or default)


def thinking_settings(row: Any, enabled: bool, effort: str) -> ModelSettings:
    """Unified thinking setting for an agent request.

    Always-on models (gpt-oss) get their lowest effort when thinking is
    "off". Models that can't think get nothing.
    """
    caps = row["capabilities"] or []
    if THINKING not in caps:
        return ModelSettings()
    if not enabled:
        return ModelSettings(thinking=False)
    level = effort if effort in ("low", "medium", "high") else True
    return ModelSettings(thinking=level if THINKING_BUDGET in caps else True)


# ---------------------------------------------------------------------------
# Connection test
# ---------------------------------------------------------------------------


async def test_model(
    provider: AIModelProvider,
    model_name: str,
    base_url: str,
    api_key: str,
    org_id: uuid.UUID | None = None,
) -> tuple[bool, str]:
    """Send a tiny prompt. Returns (ok, model name or a short error)."""
    caps = name_rule_capabilities(model_name) if provider in _OPEN_PROVIDERS else None
    try:
        model = _build(provider, model_name, base_url, api_key, caps=caps, org_id=org_id)
        agent = Agent(model, instructions="Reply with the single word: OK")
        # A local model may need to load into memory first.
        limit = 180 if provider == AIModelProvider.LOCAL else 60
        result = await asyncio.wait_for(agent.run("ping"), timeout=limit)
        return (bool(result.output.strip()), model_name)
    except TimeoutError:
        return (False, "Timed out: the model took too long to answer")
    except Exception as exc:
        return (False, _short(exc))


def _short(exc: Exception) -> str:
    from app.services.ai.bridge import offline_reason

    if reason := offline_reason(exc):
        return reason
    text = str(exc) or type(exc).__name__
    lowered = text.lower()
    if "401" in text or "unauthorized" in lowered or "api key" in lowered:
        return "Authentication failed: check the API key"
    if "404" in text or "not found" in lowered:
        return "Model not found on this provider"
    if "connect" in lowered:
        return "Can't reach the server: is it running and is the URL right?"
    return text[:160]
