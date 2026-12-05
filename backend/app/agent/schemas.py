from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.tools.schemas import ToolName


class IntentLabel(StrEnum):
    ORDER_STATUS = "order_status"
    REFUND = "refund"
    CANCEL = "cancel"
    POLICY_QUESTION = "policy_question"
    HUMAN_REQUEST = "human_request"
    OTHER = "other"


class Intent(BaseModel):
    label: IntentLabel
    confidence: float = Field(ge=0, le=1)


class Decision(BaseModel):
    """One agent step: answer, call exactly one tool, or hand off to a human."""

    action: str = Field(pattern=r"^(answer|call_tool|escalate)$")
    tool_name: ToolName | None = None
    tool_args: dict[str, Any] | None = None
    answer: str | None = None
    citations: list[str] = Field(default_factory=list, description="Document aliases like c1")
    escalation_reason: str | None = None

    @model_validator(mode="after")
    def _fields_match_action(self) -> "Decision":
        if self.action == "call_tool" and (self.tool_name is None or self.tool_args is None):
            raise ValueError("call_tool requires tool_name and tool_args")
        if self.action == "answer" and not (self.answer and self.answer.strip()):
            raise ValueError("answer requires non-empty answer text")
        if self.action == "escalate" and not self.escalation_reason:
            raise ValueError("escalate requires escalation_reason")
        return self


class Summary(BaseModel):
    summary: str = Field(max_length=1500)
