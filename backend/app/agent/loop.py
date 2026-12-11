"""Explicit agent loop: guard -> classify -> retrieve -> (decide -> tool -> validate)* -> respond.

Every transition is plain Python so failures are easy to trace. LangGraph would be justified
only for branching recovery paths, multi-agent handoff, or durable replay we cannot do here.
"""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.agent.prompts import chunk_aliases, classify_messages, decision_messages
from app.agent.schemas import Decision, Intent, IntentLabel
from app.core.config import Settings
from app.guardrails.input import REFUSAL_MESSAGE, injection_reasons, scan_input
from app.guardrails.output import check_grounding, leaks_system_prompt, redact_pii
from app.llm.base import ChatMessage, LLMError, LLMProvider, LLMProviderError, Usage
from app.obs.tracing import record_usage, span, start_turn, trace_id_of
from app.rag.service import RetrievedChunk, Retriever
from app.tools.schemas import ToolContext, ToolOutcome, ToolStatus

logger = logging.getLogger(__name__)
NO_TICKET_MESSAGE = "I couldn't hand this off automatically. Please contact support directly."


class ToolRunner(Protocol):
    def describe(self) -> str: ...

    async def execute(
        self, ctx: ToolContext, name: str, raw_args: dict[str, Any]
    ) -> ToolOutcome: ...


@dataclass(frozen=True)
class AgentEvent:
    type: str
    data: dict[str, Any] = field(default_factory=dict)


class SupportAgent:
    def __init__(
        self, llm: LLMProvider, retriever: Retriever, tools: ToolRunner, settings: Settings
    ) -> None:
        self._llm, self._retriever, self._tools, self._s = llm, retriever, tools, settings

    async def run(
        self, user_message: str, history: list[ChatMessage], summary: str, ctx: ToolContext
    ) -> AsyncIterator[AgentEvent]:
        root, parent = start_turn(**{"customer.id": ctx.customer_id})
        ctx = ctx.model_copy(update={"otel_ctx": parent})
        usage = Usage()
        trace_id = trace_id_of(root)
        try:
            async for ev in self._run(user_message, history, summary, ctx, usage, parent):
                if ev.type == "done":
                    ev = AgentEvent("done", {**ev.data, "trace_id": trace_id})
                yield ev
        finally:
            root.set_attribute("llm.tokens.total", usage.total)
            root.end()

    async def _run(
        self,
        text: str,
        history: list[ChatMessage],
        summary: str,
        ctx: ToolContext,
        usage: Usage,
        parent: Any,
    ) -> AsyncIterator[AgentEvent]:
        verdict = scan_input(text, self._s.max_message_chars)
        if verdict.blocked:
            yield AgentEvent("guardrail", {"reasons": verdict.reasons})
            for e in self._final(REFUSAL_MESSAGE, "blocked", None, usage):
                yield e
            return

        try:
            intent = await self._classify(text, history, usage, parent)
            yield AgentEvent("intent", intent.model_dump(mode="json"))
            if intent.label is IntentLabel.HUMAN_REQUEST:
                async for e in self._escalate(ctx, "customer_requested_human", text, intent, usage):
                    yield e
                return

            chunks = await self._retrieve(text, parent)
        except LLMProviderError as exc:
            logger.warning("LLM provider outage (%s): %s", exc.code, exc)
            yield AgentEvent("error", {"code": exc.code, "message": exc.user_message})
            return

        aliases = chunk_aliases(chunks)
        outcomes: list[ToolOutcome] = []

        for _ in range(self._s.agent_max_steps):
            try:
                with span("llm.decision", parent) as s:
                    decision, u = await self._llm.structured(
                        decision_messages(
                            self._tools.describe(), summary, history, text, aliases, outcomes
                        ),
                        Decision,
                    )
                    usage.add(u)
                    record_usage(s, u)
            except LLMProviderError as exc:
                logger.warning("LLM provider outage (%s): %s", exc.code, exc)
                yield AgentEvent("error", {"code": exc.code, "message": exc.user_message})
                return
            except LLMError:
                logger.exception("decision step failed")
                async for e in self._escalate(ctx, "llm_error", text, intent, usage):
                    yield e
                return

            if decision.action == "escalate":
                async for e in self._escalate(
                    ctx, decision.escalation_reason or "agent_escalation", text, intent, usage
                ):
                    yield e
                return

            if decision.action == "answer":
                async for e in self._answer(decision, intent, aliases, outcomes, ctx, text, usage):
                    yield e
                return

            assert decision.tool_name is not None and decision.tool_args is not None
            name = decision.tool_name.value
            yield AgentEvent("tool_call", {"name": name, "args": decision.tool_args})
            outcome = await self._tools.execute(ctx, name, decision.tool_args)
            outcomes.append(outcome)
            yield AgentEvent("tool_result", outcome.model_dump(mode="json"))
            if outcome.status is ToolStatus.PENDING_APPROVAL:
                yield AgentEvent("approval_required", outcome.data)
                kind = "refund" if outcome.tool == "initiate_refund" else "cancellation"
                msg = (
                    f"Your {kind} request for order {outcome.data.get('order_id')} was "
                    "sent to a human for approval. You'll be updated once it is reviewed."
                )
                for e in self._final(msg, "pending_approval", intent, usage):
                    yield e
                return

        async for e in self._escalate(ctx, "step_limit_reached", text, intent, usage):
            yield e

    async def _classify(
        self, text: str, history: list[ChatMessage], usage: Usage, parent: Any
    ) -> Intent:
        try:
            with span("llm.classify", parent) as s:
                intent, u = await self._llm.structured(classify_messages(history, text), Intent)
                usage.add(u)
                record_usage(s, u)
        except LLMProviderError:
            raise
        except LLMError:
            return Intent(label=IntentLabel.OTHER, confidence=0.0)
        if intent.confidence < self._s.intent_min_confidence:
            return Intent(label=IntentLabel.OTHER, confidence=intent.confidence)
        return intent

    async def _retrieve(self, text: str, parent: Any) -> list[RetrievedChunk]:
        try:
            with span("rag.retrieve", parent) as s:
                found = await self._retriever.search(text, self._s.rag_top_k)
                s.set_attribute("rag.hits", len(found))
        except LLMProviderError:
            raise
        except Exception:
            logger.exception("retrieval failed")
            return []
        # Retrieved documents are untrusted: drop relevance misses and injection attempts.
        return [
            c for c in found if c.score >= self._s.rag_min_score and not injection_reasons(c.text)
        ]

    async def _answer(
        self,
        decision: Decision,
        intent: Intent,
        aliases: dict[str, RetrievedChunk],
        outcomes: list[ToolOutcome],
        ctx: ToolContext,
        text: str,
        usage: Usage,
    ) -> AsyncIterator[AgentEvent]:
        answer = redact_pii(decision.answer or "")
        grounding = check_grounding(intent.label, decision.citations, set(aliases), outcomes)
        if leaks_system_prompt(answer) or not grounding.ok:
            reason = "prompt_leak" if leaks_system_prompt(answer) else grounding.reason
            async for e in self._escalate(ctx, f"guardrail:{reason}", text, intent, usage):
                yield e
            return
        for alias in grounding.citations:
            c = aliases[alias]
            yield AgentEvent("citation", {"chunk_id": c.id, "title": c.title, "alias": alias})
        for e in self._final(answer, "answered", intent, usage, grounding.citations):
            yield e

    async def _escalate(
        self, ctx: ToolContext, reason: str, text: str, intent: Intent | None, usage: Usage
    ) -> AsyncIterator[AgentEvent]:
        high = intent is not None and intent.label in (IntentLabel.REFUND, IntentLabel.CANCEL)
        args = {"summary": f"[{reason}] {text[:500]}", "priority": "high" if high else "normal"}
        yield AgentEvent("tool_call", {"name": "create_ticket", "args": args})
        outcome = await self._tools.execute(ctx, "create_ticket", args)
        yield AgentEvent("tool_result", outcome.model_dump(mode="json"))
        if outcome.status is ToolStatus.OK:
            msg = (
                "I've passed this to a human support agent who will follow up. "
                f"Reference: {outcome.data['ticket_id']}."
            )
        else:
            msg = NO_TICKET_MESSAGE
        for e in self._final(msg, "escalated", intent, usage):
            yield e

    @staticmethod
    def _final(
        text: str,
        status: str,
        intent: Intent | None,
        usage: Usage,
        citations: list[str] | None = None,
    ) -> list[AgentEvent]:
        # The full answer is validated before streaming, so tokens are emitted post-guardrail.
        words = text.split(" ")
        events = [
            AgentEvent("token", {"text": " ".join(words[i : i + 3]) + " "})
            for i in range(0, len(words), 3)
        ]
        events.append(
            AgentEvent(
                "done",
                {
                    "answer": text,
                    "status": status,
                    "intent": intent.label.value if intent else None,
                    "citations": citations or [],
                    "usage": {
                        "prompt_tokens": usage.prompt_tokens,
                        "completion_tokens": usage.completion_tokens,
                        "calls": usage.calls,
                    },
                },
            )
        )
        return events
