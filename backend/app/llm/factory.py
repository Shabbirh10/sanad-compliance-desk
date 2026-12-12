from __future__ import annotations

import logging

from app.config import Settings
from app.llm.base import LLMClient
from app.llm.fake import FakeLLM
from app.llm.openai_compatible import OpenAICompatibleClient

logger = logging.getLogger(__name__)

_DEFAULT_BASES = {
    "deepseek": "https://api.deepseek.com/v1",
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
}


def _resolve_base_url(settings: Settings) -> str:
    base = settings.llm_base_url.rstrip("/")
    if base and base != _DEFAULT_BASES["deepseek"]:
        return base
    return _DEFAULT_BASES.get(settings.llm_provider, base)


def create_llm(settings: Settings) -> LLMClient:
    if settings.llm_provider == "fake":
        return FakeLLM("LLM_PROVIDER=fake")
    if not settings.llm_configured:
        logger.warning("No LLM credentials configured; using offline extractive fallback")
        return FakeLLM("missing LLM_API_KEY")
    base_url = _resolve_base_url(settings)
    if not base_url:
        return FakeLLM("missing LLM_BASE_URL")
    return OpenAICompatibleClient(
        base_url=base_url,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        provider=settings.llm_provider,
        temperature=settings.llm_temperature,
        timeout_s=settings.llm_timeout_s,
        max_tokens=settings.llm_max_tokens,
    )
