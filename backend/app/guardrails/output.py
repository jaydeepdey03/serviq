import re
from dataclasses import dataclass

from app.agent.schemas import IntentLabel
from app.tools.schemas import ToolOutcome, ToolStatus

SYSTEM_CANARY = "[[SYS-CANARY-7f3a91]]"
_CARD = re.compile(r"\b(?:\d[ -]?){13,16}\b")
_NEEDS_DOCS = {IntentLabel.POLICY_QUESTION, IntentLabel.REFUND, IntentLabel.CANCEL}


def redact_pii(text: str) -> str:
    return _CARD.sub("[redacted]", text)


def leaks_system_prompt(text: str) -> bool:
    return SYSTEM_CANARY in text


@dataclass(frozen=True)
class GroundingVerdict:
    ok: bool
    citations: list[str]
    reason: str = ""


def check_grounding(
    intent: IntentLabel,
    cited_aliases: list[str],
    valid_aliases: set[str],
    outcomes: list[ToolOutcome],
) -> GroundingVerdict:
    """An answer about orders needs a successful tool result; policy answers need a valid
    citation or tool result. Citations to chunks that were not retrieved are dropped."""
    citations = [a for a in dict.fromkeys(cited_aliases) if a in valid_aliases]
    has_tool_data = any(o.status in (ToolStatus.OK, ToolStatus.DENIED) for o in outcomes)
    if intent is IntentLabel.ORDER_STATUS and not has_tool_data:
        return GroundingVerdict(False, citations, "order answer without tool data")
    if intent in _NEEDS_DOCS and not citations and not has_tool_data:
        return GroundingVerdict(False, citations, "policy answer without citation")
    return GroundingVerdict(True, citations)
