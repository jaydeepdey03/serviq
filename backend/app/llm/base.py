from dataclasses import dataclass
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)
ChatMessage = dict[str, str]


class LLMError(Exception):
    """Provider call failed after retries or returned unusable output."""


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0

    @property
    def total(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def add(self, other: "Usage") -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.calls += other.calls


class LLMProvider(Protocol):
    async def structured(
        self, messages: list[ChatMessage], response_model: type[T]
    ) -> tuple[T, Usage]:
        """Return output validated against `response_model` or raise LLMError."""
        ...

    async def embed(self, texts: list[str]) -> list[list[float]]: ...
