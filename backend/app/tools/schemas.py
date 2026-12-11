from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ToolName(StrEnum):
    GET_ORDER = "get_order"
    CHECK_DELIVERY = "check_delivery"
    CHECK_REFUND_ELIGIBILITY = "check_refund_eligibility"
    INITIATE_CANCELLATION = "initiate_cancellation"
    INITIATE_REFUND = "initiate_refund"
    CREATE_TICKET = "create_ticket"


class ToolStatus(StrEnum):
    OK = "ok"
    PENDING_APPROVAL = "pending_approval"
    DENIED = "denied"
    NOT_FOUND = "not_found"
    ERROR = "error"


# ---- Arguments (customer_id is never an argument: it comes from the auth token) ----
class OrderArgs(BaseModel):
    order_id: str = Field(pattern=r"^[A-Za-z0-9-]{3,30}$")


class CancellationArgs(OrderArgs):
    reason: str = Field(default="", max_length=500)


class RefundArgs(OrderArgs):
    reason: str = Field(default="", max_length=500)


class TicketArgs(BaseModel):
    summary: str = Field(min_length=3, max_length=1000)
    priority: str = Field(default="normal", pattern=r"^(low|normal|high)$")


# ---- Results ----
class OrderResult(BaseModel):
    order_id: str
    status: str
    total: str
    currency: str
    items: list[str]
    placed_at: str


class DeliveryResult(BaseModel):
    order_id: str
    status: str
    carrier: str | None
    tracking_number: str | None
    estimated_delivery: str | None
    delivered_at: str | None


class RefundResult(BaseModel):
    order_id: str
    eligible: bool
    code: str
    reason: str


class ApprovalRequestResult(BaseModel):
    order_id: str
    state: str  # pending_approval | rejected
    reason: str
    approval_id: str | None = None


class CancellationResult(ApprovalRequestResult):
    pass


class RefundRequestResult(ApprovalRequestResult):
    pass


class TicketResult(BaseModel):
    ticket_id: str
    status: str


class ToolOutcome(BaseModel):
    tool: str
    status: ToolStatus
    data: dict[str, Any] = Field(default_factory=dict)
    message: str = ""


class ToolContext(BaseModel):
    model_config = {"arbitrary_types_allowed": True}

    conversation_id: Any
    customer_id: str
    actor: str = "agent_bot"
    otel_ctx: Any = None
