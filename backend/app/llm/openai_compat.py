import instructor
from openai import AsyncOpenAI

from app.core.config import Settings
from app.llm.base import ChatMessage, LLMError, T, Usage


class OpenAICompatProvider:
    """Works with any OpenAI-compatible endpoint (Gemini, Ollama, Groq, OpenAI...).

    JSON mode is used for structured output because it is the most widely supported;
    `instructor` validates against the pydantic model and re-asks on schema errors.
    """

    def __init__(self, settings: Settings) -> None:
        self._s = settings
        self._client = AsyncOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key.get_secret_value() or "unset",
            timeout=settings.llm_timeout_s,
            max_retries=settings.llm_max_retries,  # SDK retries 429/5xx with backoff
        )
        self._instructor = instructor.from_openai(self._client, mode=instructor.Mode.JSON)

    async def structured(
        self, messages: list[ChatMessage], response_model: type[T]
    ) -> tuple[T, Usage]:
        try:
            parsed, completion = await self._instructor.chat.completions.create_with_completion(
                model=self._s.llm_model,
                messages=messages,  # type: ignore[arg-type]
                response_model=response_model,
                max_retries=2,
                temperature=0,
            )
        except Exception as exc:
            raise LLMError(f"structured call failed: {type(exc).__name__}") from exc
        raw = getattr(completion, "usage", None)
        usage = Usage(
            prompt_tokens=getattr(raw, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(raw, "completion_tokens", 0) or 0,
            calls=1,
        )
        return parsed, usage

    async def embed(self, texts: list[str]) -> list[list[float]]:
        kwargs = {"dimensions": self._s.embed_dim} if self._s.embed_send_dimensions else {}
        try:
            resp = await self._client.embeddings.create(
                model=self._s.embed_model,
                input=texts,
                **kwargs,  # type: ignore[arg-type]
            )
        except Exception as exc:
            raise LLMError(f"embedding call failed: {type(exc).__name__}") from exc
        vectors = [d.embedding for d in sorted(resp.data, key=lambda d: d.index)]
        if any(len(v) != self._s.embed_dim for v in vectors):
            raise LLMError(f"embedding dimension mismatch; expected {self._s.embed_dim}")
        return vectors
