from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel

from app.db.models import utcnow


class OrderStatus(StrEnum):
    PLACED = "placed"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


class OrderItem(BaseModel):
    sku: str
    name: str
    quantity: int


class Order(BaseModel):
    id: str
    customer_id: str
    status: OrderStatus
    total: Decimal
    currency: str = "USD"
    items: list[OrderItem]
    placed_at: datetime
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None
    estimated_delivery: datetime | None = None
    carrier: str | None = None
    tracking_number: str | None = None


class OrderService(Protocol):
    """Replaceable commerce integration. Implementations must be async-safe."""

    async def get_order(self, order_id: str) -> Order | None: ...

    async def cancel_order(self, order_id: str, idempotency_key: str) -> Order: ...

    async def refund_order(self, order_id: str, idempotency_key: str) -> Order: ...


class MockOrderService:
    """In-memory fake commerce backend with deterministic seed data (NOT real orders)."""

    def __init__(self, now: datetime | None = None) -> None:
        now = now or utcnow()
        item = OrderItem(sku="SKU-1", name="Wireless Headphones", quantity=1)
        self._orders: dict[str, Order] = {
            o.id: o
            for o in [
                Order(
                    id="ORD-1001",
                    customer_id="cust_alice",
                    status=OrderStatus.DELIVERED,
                    total=Decimal("59.99"),
                    items=[item],
                    placed_at=now - timedelta(days=14),
                    shipped_at=now - timedelta(days=12),
                    delivered_at=now - timedelta(days=10),
                    carrier="UPS",
                    tracking_number="1Z-MOCK-1001",
                ),
                Order(
                    id="ORD-1002",
                    customer_id="cust_alice",
                    status=OrderStatus.PLACED,
                    total=Decimal("120.00"),
                    items=[item],
                    placed_at=now - timedelta(hours=3),
                    estimated_delivery=now + timedelta(days=5),
                ),
                Order(
                    id="ORD-1003",
                    customer_id="cust_alice",
                    status=OrderStatus.DELIVERED,
                    total=Decimal("35.50"),
                    items=[item],
                    placed_at=now - timedelta(days=65),
                    shipped_at=now - timedelta(days=63),
                    delivered_at=now - timedelta(days=60),
                    carrier="FedEx",
                    tracking_number="FX-MOCK-1003",
                ),
                Order(
                    id="ORD-2001",
                    customer_id="cust_bob",
                    status=OrderStatus.SHIPPED,
                    total=Decimal("89.00"),
                    items=[item],
                    placed_at=now - timedelta(days=3),
                    shipped_at=now - timedelta(days=2),
                    estimated_delivery=now + timedelta(days=2),
                    carrier="DHL",
                    tracking_number="DH-MOCK-2001",
                ),
            ]
        }
        self._cancel_keys: set[str] = set()
        self._refund_keys: set[str] = set()

    async def get_order(self, order_id: str) -> Order | None:
        order = self._orders.get(order_id)
        return order.model_copy(deep=True) if order else None

    async def cancel_order(self, order_id: str, idempotency_key: str) -> Order:
        order = self._orders[order_id]
        if idempotency_key not in self._cancel_keys:
            if order.status is not OrderStatus.PLACED:
                raise ValueError(f"order {order_id} cannot be cancelled in status {order.status}")
            order.status = OrderStatus.CANCELLED
            self._cancel_keys.add(idempotency_key)
        return order.model_copy(deep=True)

    async def refund_order(self, order_id: str, idempotency_key: str) -> Order:
        order = self._orders[order_id]
        if idempotency_key not in self._refund_keys:
            if order.status is not OrderStatus.DELIVERED:
                raise ValueError(f"order {order_id} cannot be refunded in status {order.status}")
            order.status = OrderStatus.REFUNDED
            self._refund_keys.add(idempotency_key)
        return order.model_copy(deep=True)
