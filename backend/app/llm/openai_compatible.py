from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from app.llm.base import LLMClient, LLMError, LLMResult

logger = logging.getLogger(__name__)


class OpenAICompatibleClient(LLMClient):
    """Chat Completions client for DeepSeek, OpenAI, Gemini (OAI mode), vLLM."""

    name = "openai-compatible"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        provider: str = "openai",
        temperature: float = 0.1,
        timeout_s: float = 60.0,
        max_tokens: int = 2000,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.provider = provider
        self.temperature = temperature
        self.timeout_s = timeout_s
        self.max_tokens = max_tokens
        self.name = provider

    @property
    def available(self) -> bool:
        return bool(self.base_url) and (bool(self.api_key) or self.provider == "vllm")

    def _endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"

    def complete(
        self,
        system: str,
        user: str,
        *,
        json_mode: bool = False,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResult:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.temperature if temperature is None else temperature,
            "max_tokens": max_tokens or self.max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        last_error: Exception | None = None
        for attempt in range(3):
            started = time.perf_counter()
            try:
                with httpx.Client(timeout=self.timeout_s) as client:
                    response = client.post(self._endpoint(), json=payload, headers=headers)
                latency_ms = round((time.perf_counter() - started) * 1000, 2)
                if response.status_code in (429,) or response.status_code >= 500:
                    last_error = LLMError(
                        f"{self.provider} returned {response.status_code}: {response.text[:300]}"
                    )
                    time.sleep(0.4 * (2**attempt))
                    continue
                if response.status_code >= 400:
                    raise LLMError(
                        f"{self.provider} returned {response.status_code}: {response.text[:500]}"
                    )
                data = response.json()
                choices = data.get("choices") or []
                if not choices:
                    raise LLMError(f"{self.provider} returned no choices")
                message = choices[0].get("message") or {}
                content = message.get("content") or ""
                if isinstance(content, list):
                    content = "".join(
                        part.get("text", "") if isinstance(part, dict) else str(part) for part in content
                    )
                usage = data.get("usage") or {}
                return LLMResult(
                    text=content,
                    model=data.get("model") or self.model,
                    usage={
                        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                        "completion_tokens": int(usage.get("completion_tokens") or 0),
                        "total_tokens": int(
                            usage.get("total_tokens")
                            or (int(usage.get("prompt_tokens") or 0) + int(usage.get("completion_tokens") or 0))
                        ),
                    },
                    latency_ms=latency_ms,
                    finish_reason=choices[0].get("finish_reason"),
                    raw=data,
                )
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                if attempt < 2:
                    time.sleep(0.4 * (2**attempt))
        raise LLMError(f"LLM call failed after retries: {last_error}")
