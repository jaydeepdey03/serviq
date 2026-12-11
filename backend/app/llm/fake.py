import hashlib
from typing import Any

from app.llm.base import ChatMessage, LLMError, T, Usage


class FakeLLM:
    """Scripted provider for tests: returns queued responses; Exceptions are raised."""

    def __init__(self, script: list[Any] | None = None, dim: int = 8) -> None:
        self.script: list[Any] = list(script or [])
        self.calls: list[list[ChatMessage]] = []
        self._dim = dim

    async def structured(
        self, messages: list[ChatMessage], response_model: type[T]
    ) -> tuple[T, Usage]:
        self.calls.append(messages)
        if not self.script:
            raise LLMError("FakeLLM script exhausted")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        if not isinstance(item, response_model):
            raise AssertionError(f"expected {response_model.__name__}, got {type(item).__name__}")
        return item, Usage(prompt_tokens=10, completion_tokens=5, calls=1)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            digest = hashlib.sha256(t.encode()).digest()
            out.append([b / 255 for b in digest[: self._dim]])
        return out
