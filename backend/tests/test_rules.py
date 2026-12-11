from datetime import timedelta

import pytest

from app.commerce.base import MockOrderService
from app.db.models import utcnow
from app.policies.rules import check_cancellation_eligibility, check_refund_eligibility


@pytest.fixture
def orders() -> MockOrderService:
    return MockOrderService()


async def test_refund_within_window(orders):
    o = await orders.get_order("ORD-1001")
    d = check_refund_eligibility(o, utcnow(), 30)
    assert d.eligible and d.code == "ELIGIBLE"


async def test_refund_window_expired(orders):
    o = await orders.get_order("ORD-1003")
    d = check_refund_eligibility(o, utcnow(), 30)
    assert not d.eligible and d.code == "WINDOW_EXPIRED"


async def test_refund_boundary_is_inclusive(orders):
    o = await orders.get_order("ORD-1001")
    assert check_refund_eligibility(o, o.delivered_at + timedelta(days=30), 30).eligible
    assert not check_refund_eligibility(
        o, o.delivered_at + timedelta(days=30, seconds=1), 30
    ).eligible


async def test_refund_not_delivered(orders):
    o = await orders.get_order("ORD-2001")
    assert check_refund_eligibility(o, utcnow(), 30).code == "NOT_DELIVERED"


async def test_cancellation_only_before_shipping(orders):
    assert check_cancellation_eligibility(await orders.get_order("ORD-1002")).eligible
    assert (
        check_cancellation_eligibility(await orders.get_order("ORD-2001")).code == "ALREADY_SHIPPED"
    )


async def test_cancel_is_idempotent_and_guarded(orders):
    await orders.cancel_order("ORD-1002", "k1")
    again = await orders.cancel_order("ORD-1002", "k1")
    assert again.status.value == "cancelled"
    with pytest.raises(ValueError):
        await orders.cancel_order("ORD-2001", "k2")
