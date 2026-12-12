from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Iterator

from app.config import Settings

logger = logging.getLogger(__name__)


class Tracer:
    """Langfuse tracing with a strict no-op mode.

    Supports the Langfuse v3+ context-manager API and degrades to a no-op
    when keys are missing, the SDK is absent, or initialisation fails.
    """

    def __init__(self, settings: Settings):
        self.enabled = False
        self.client: Any = None
        self.environment = settings.app_env
        if not settings.langfuse_enabled:
            return
        if not (settings.langfuse_public_key and settings.langfuse_secret_key):
            logger.info("Langfuse keys not set; tracing disabled (no-op)")
            return
        try:
            from langfuse import Langfuse  # type: ignore

            self.client = Langfuse(
                public_key=settings.langfuse_public_key,
                secret_key=settings.langfuse_secret_key,
                host=settings.langfuse_host,
            )
            self.enabled = True
            logger.info("Langfuse tracing enabled for host %s", settings.langfuse_host)
        except Exception as exc:  # pragma: no cover - network/SDK dependent
            logger.warning("Langfuse unavailable; tracing disabled: %s", exc)

    @contextmanager
    def span(
        self,
        name: str,
        *,
        as_type: str = "span",
        input: Any | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Iterator[Any]:
        if not self.enabled or self.client is None:
            yield None
            return
        try:
            if hasattr(self.client, "start_as_current_observation"):
                context = self.client.start_as_current_observation(
                    name=name, as_type=as_type, input=input, metadata=metadata
                )
            else:  # pragma: no cover - older Langfuse SDKs
                context = self.client.start_as_current_span(
                    name=name, input=input, metadata=metadata
                )
            with context as observation:
                yield observation
        except Exception as exc:  # pragma: no cover
            logger.warning("Langfuse span %s failed: %s", name, exc)
            yield None

    def update_generation(
        self,
        *,
        model: str | None = None,
        usage: dict[str, Any] | None = None,
        output: Any | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if not self.enabled or self.client is None:
            return
        try:
            usage_details = None
            if usage:
                usage_details = {
                    key: int(value)
                    for key, value in {
                        "input": usage.get("prompt_tokens"),
                        "output": usage.get("completion_tokens"),
                        "total": usage.get("total_tokens"),
                    }.items()
                    if value is not None
                }
            self.client.update_current_generation(
                model=model,
                usage_details=usage_details,
                output=output,
                metadata=metadata,
            )
        except Exception:  # pragma: no cover
            return

    def flush(self) -> None:
        if self.enabled and self.client is not None:
            try:
                self.client.flush()
            except Exception:
                pass

    def shutdown(self) -> None:
        if self.enabled and self.client is not None:
            try:
                self.client.shutdown()
            except Exception:
                pass
