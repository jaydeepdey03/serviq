import pytest

from app.agent.memory import pending_summary_slice, summarize, to_history
from app.agent.schemas import Summary
from app.core.config import Settings
from app.llm.base import LLMError
from app.llm.fake import FakeLLM

ROWS = [("user" if i % 2 == 0 else "assistant", f"m{i}") for i in range(12)]


def test_window_keeps_latest():
    h = to_history(ROWS, 4)
    assert [m["content"] for m in h] == ["m8", "m9", "m10", "m11"]


def test_summary_slice_batches():
    assert pending_summary_slice(ROWS, 10, 0, 4) == []  # only 2 outside window
    assert [c for _, c in pending_summary_slice(ROWS, 6, 0, 4)] == [f"m{i}" for i in range(6)]
    assert pending_summary_slice(ROWS, 6, 6, 4) == []


async def test_summarize_and_failure_fallback():
    s, u = await summarize(FakeLLM([Summary(summary="new")]), "old", ROWS[:2])
    assert s == "new" and u.total == 15
    s, u = await summarize(FakeLLM([LLMError("x")]), "old", ROWS[:2])
    assert s == "old" and u.total == 0


def test_prod_requires_jwt_secret():
    with pytest.raises(ValueError):
        Settings(app_env="prod")
    Settings(app_env="prod", jwt_secret="s" * 40)
