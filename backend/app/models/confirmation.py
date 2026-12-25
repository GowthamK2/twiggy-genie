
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
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base

if TYPE_CHECKING:
    from backend.app.models.address import Address
    from backend.app.models.cart import Cart
    from backend.app.models.user import User


class OrderConfirmation(Base):
    """User-bound, expiring, single-use order approval."""

    __tablename__ = "order_confirmations"

    __table_args__ = (
        CheckConstraint(
            "cart_version >= 1",
            name="ck_confirmations_cart_version",
        ),
        CheckConstraint(
            "total_amount >= 0",
            name="ck_confirmations_total",
        ),
        CheckConstraint(
            "status IN "
            "('pending', 'approved', 'consumed', 'revoked')",
            name="ck_confirmations_status",
        ),
        CheckConstraint(
            "required_approvals IN (1, 2)",
            name="ck_confirmations_required_approvals",
        ),
        CheckConstraint(
            "approval_count BETWEEN 0 AND required_approvals",
            name="ck_confirmations_approval_count",
        ),
        CheckConstraint(
            "total_amount <= 2000 OR required_approvals = 2",
            name="ck_confirmations_high_value",
        ),
        CheckConstraint(
            "expires_at > created_at",
            name="ck_confirmations_expiry",
        ),
        CheckConstraint(
            "status NOT IN ('approved', 'consumed') "
            "OR (approval_count = required_approvals "
            "AND approved_at IS NOT NULL)",
            name="ck_confirmations_approved_state",
        ),
        CheckConstraint(
            "(status = 'consumed') = "
            "(consumed_at IS NOT NULL)",
            name="ck_confirmations_consumed_state",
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
        index=True,
    )

    address_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("addresses.id", ondelete="RESTRICT"),
        nullable=False,
    )

    cart_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    snapshot_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
    )

    required_approvals: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )

    approval_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    user: Mapped[User] = relationship()
    cart: Mapped[Cart] = relationship()
    address: Mapped[Address] = relationship()
