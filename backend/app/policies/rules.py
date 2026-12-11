"""Deterministic business rules. The LLM never decides eligibility; these functions do."""

from datetime import datetime, timedelta

from pydantic import BaseModel

from app.commerce.base import Order, OrderStatus


class RuleDecision(BaseModel):
    eligible: bool
    code: str
    reason: str


def check_refund_eligibility(order: Order, now: datetime, window_days: int) -> RuleDecision:
    if order.status is OrderStatus.CANCELLED:
        return RuleDecision(eligible=False, code="ALREADY_CANCELLED", reason="Order was cancelled.")
    if order.status is OrderStatus.REFUNDED:
        return RuleDecision(
            eligible=False, code="ALREADY_REFUNDED", reason="Order was already refunded."
        )
    if order.status is not OrderStatus.DELIVERED or order.delivered_at is None:
        return RuleDecision(
            eligible=False,
            code="NOT_DELIVERED",
            reason="Refunds are available only after delivery.",
        )
    if now - order.delivered_at > timedelta(days=window_days):
        return RuleDecision(
            eligible=False,
            code="WINDOW_EXPIRED",
            reason=f"Refund window of {window_days} days after delivery has passed.",
        )
    return RuleDecision(eligible=True, code="ELIGIBLE", reason="Within the refund window.")


def check_cancellation_eligibility(order: Order) -> RuleDecision:
    if order.status is OrderStatus.PLACED:
        return RuleDecision(eligible=True, code="ELIGIBLE", reason="Order has not shipped.")
    if order.status is OrderStatus.CANCELLED:
        return RuleDecision(eligible=False, code="ALREADY_CANCELLED", reason="Already cancelled.")
    return RuleDecision(
        eligible=False,
        code="ALREADY_SHIPPED",
        reason="Order has shipped or been delivered; cancellation is no longer possible.",
    )
