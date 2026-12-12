from __future__ import annotations

from app.llm.base import LLMClient, LLMResult


class FakeLLM(LLMClient):
    """Deterministic offline client.

    Returns empty content so the graph exercises its extractive planner and
    analyzer. This keeps tests hermetic and makes missing-key behaviour
    explicit rather than pretending an LLM answered.
    """

    name = "fake-extractive"
    model = "offline-extractive"

    def __init__(self, reason: str = "no API key configured"):
        self.reason = reason

    @property
    def available(self) -> bool:
        return True

    def complete(
        self,
        system: str,
        user: str,
        *,
        json_mode: bool = False,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResult:
        return LLMResult(
            text="",
            model=self.model,
            usage={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            latency_ms=0.0,
            finish_reason="offline",
        )
