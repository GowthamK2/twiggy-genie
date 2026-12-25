
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base

if TYPE_CHECKING:
    from backend.app.models.cart import Cart
    from backend.app.models.confirmation import OrderConfirmation
    from backend.app.models.dish import Dish
    from backend.app.models.restaurant import Restaurant
    from backend.app.models.user import User


class Order(Base):
    """Confirmed purchase and delivery lifecycle."""

    __tablename__ = "orders"

    __table_args__ = (
        CheckConstraint(
            "status IN "
            "('placed', 'confirmed', 'preparing', "
            "'out_for_delivery', 'delivered', 'cancelled')",
            name="ck_orders_status",
        ),
        CheckConstraint(
            "subtotal >= 0 AND delivery_fee >= 0 "
            "AND total_amount >= 0",
            name="ck_orders_amounts",
        ),
        CheckConstraint(
            "total_amount = subtotal + delivery_fee",
            name="ck_orders_total",
        ),
        CheckConstraint(
            "eta_minutes >= 0",
            name="ck_orders_eta",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    cart_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carts.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )

    confirmation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "order_confirmations.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
        unique=True,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="placed",
        index=True,
    )

    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    delivery_fee: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00"),
    )

    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    delivery_address: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
    )

    eta_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    cancellation_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    user: Mapped[User] = relationship()
    cart: Mapped[Cart] = relationship()
    confirmation: Mapped[OrderConfirmation] = relationship()

    items: Mapped[list[OrderItem]] = relationship(
        back_populates="order",
        passive_deletes="all",
    )


class OrderItem(Base):
    """Historical snapshot of a purchased dish."""

    __tablename__ = "order_items"

    __table_args__ = (
        UniqueConstraint(
            "order_id",
            "dish_id",
            name="uq_order_items_order_dish",
        ),
        CheckConstraint(
            "quantity BETWEEN 1 AND 99",
            name="ck_order_items_quantity",
        ),
        CheckConstraint(
            "unit_price >= 0",
            name="ck_order_items_unit_price",
        ),
        CheckConstraint(
            "line_total = unit_price * quantity",
            name="ck_order_items_line_total",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    dish_id: Mapped[str] = mapped_column(
        String(5),
        ForeignKey("dishes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    restaurant_id: Mapped[str] = mapped_column(
        String(4),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
    )

    dish_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    restaurant_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    line_total: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    dish_snapshot: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
    )

    order: Mapped[Order] = relationship(
        back_populates="items"
    )

    dish: Mapped[Dish] = relationship()
    restaurant: Mapped[Restaurant] = relationship()
