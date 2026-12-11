import instructor
import openai
from openai import AsyncOpenAI

from app.core.config import Settings
from app.llm.base import ChatMessage, LLMError, LLMProviderError, T, Usage


def _unwrap_exception(exc: BaseException) -> list[BaseException]:
    """Collect an exception and its wrapped causes (e.g. InstructorRetryException -> openai)."""
    chain: list[BaseException] = []
    seen: set[int] = set()
    queue: list[BaseException | None] = [exc]
    while queue:
        cur = queue.pop(0)
        if cur is None or id(cur) in seen:
            continue
        seen.add(id(cur))
        chain.append(cur)
        attempt = getattr(cur, "last_attempt", None)
        if attempt is not None and hasattr(attempt, "exception"):
            try:
                inner = attempt.exception()
            except Exception:
                inner = None
            if inner is not None:
                queue.append(inner)
        for fa in getattr(cur, "failed_attempts", None) or ():
            fa_exc = getattr(fa, "exception", None)
            if isinstance(fa_exc, BaseException):
                queue.append(fa_exc)
        queue.append(cur.__cause__)
        queue.append(cur.__context__)
    return chain


def classify_provider_error(exc: BaseException) -> LLMProviderError | None:
    """Map upstream rate limits, timeouts, and API outages to a user-visible LLMProviderError."""
    for err in _unwrap_exception(exc):
        if isinstance(err, openai.RateLimitError):
            return LLMProviderError(
                f"rate limited: {err}",
                code="rate_limit",
                user_message=(
                    "The AI service is currently rate-limited. Please wait a moment and try again."
                ),
            )
        if isinstance(err, openai.APITimeoutError):
            return LLMProviderError(
                f"timeout: {err}",
                code="llm_timeout",
                user_message="The AI service timed out. Please try again.",
            )
        if isinstance(err, openai.APIConnectionError):
            return LLMProviderError(
                f"connection error: {err}",
                code="llm_unavailable",
                user_message="Could not reach the AI service. Please try again shortly.",
            )
        if isinstance(err, openai.APIStatusError):
            return LLMProviderError(
                f"provider HTTP {err.status_code}: {err}",
                code="llm_unavailable",
                user_message=(
                    f"The AI service returned an error (HTTP {err.status_code}). "
                    "Please try again later."
                ),
            )
    return None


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
            if provider_err := classify_provider_error(exc):
                raise provider_err from exc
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
            if provider_err := classify_provider_error(exc):
                raise provider_err from exc
            raise LLMError(f"embedding call failed: {type(exc).__name__}") from exc
        data = resp.data
        if all(d.index is not None for d in data):
            data = sorted(data, key=lambda d: d.index)  # else trust the API's returned order
        vectors = [d.embedding for d in data]
        if any(len(v) != self._s.embed_dim for v in vectors):
            raise LLMProviderError(
                f"embedding dimension mismatch; expected {self._s.embed_dim}",
                code="llm_config_error",
                user_message=(
                    "Embedding configuration mismatch on the server. Please contact support."
                ),
            )
        return vectors
