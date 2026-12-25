
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base

if TYPE_CHECKING:
    from backend.app.models.dish import Dish
    from backend.app.models.user import User


class Cart(Base):
    """User shopping cart with persistent safety restrictions."""

    __tablename__ = "carts"

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'ordered', 'abandoned')",
            name="ck_carts_status",
        ),
        CheckConstraint(
            "version >= 1",
            name="ck_carts_version",
        ),
        CheckConstraint(
            "max_total IS NULL OR max_total > 0",
            name="ck_carts_max_total",
        ),
        CheckConstraint(
            "allowed_veg_types <@ "
            "ARRAY['veg', 'egg', 'nonveg']::varchar[] "
            "AND cardinality(allowed_veg_types) > 0 "
            "AND array_position(allowed_veg_types, NULL) IS NULL",
            name="ck_carts_allowed_veg_types",
        ),
        CheckConstraint(
            "excluded_allergens <@ "
            "ARRAY['dairy', 'gluten', 'soy', 'peanut', "
            "'tree_nut', 'egg', 'shellfish']::varchar[] "
            "AND array_position(excluded_allergens, NULL) IS NULL",
            name="ck_carts_excluded_allergens",
        ),
        CheckConstraint(
            "NOT requires_jain OR "
            "allowed_veg_types <@ ARRAY['veg']::varchar[]",
            name="ck_carts_jain_policy",
        ),
        Index(
            "uq_carts_user_active",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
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

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="active",
    )

    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )

    allowed_veg_types: Mapped[list[str]] = mapped_column(
        ARRAY(String(10)),
        nullable=False,
        default=lambda: ["veg", "egg", "nonveg"],
        server_default=text(
            "ARRAY['veg', 'egg', 'nonveg']::varchar[]"
        ),
    )

    excluded_allergens: Mapped[list[str]] = mapped_column(
        ARRAY(String(50)),
        nullable=False,
        default=list,
        server_default=text("'{}'::varchar[]"),
    )

    max_total: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        nullable=True,
    )

    requires_jain: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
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

    items: Mapped[list[CartItem]] = relationship(
        back_populates="cart",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class CartItem(Base):
    """Individual dish and quantity inside a cart."""

    __tablename__ = "cart_items"

    __table_args__ = (
        UniqueConstraint(
            "cart_id",
            "dish_id",
            name="uq_cart_items_cart_dish",
        ),
        CheckConstraint(
            "quantity BETWEEN 1 AND 99",
            name="ck_cart_items_quantity",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    cart_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    dish_id: Mapped[str] = mapped_column(
        String(5),
        ForeignKey("dishes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    cart: Mapped[Cart] = relationship(
        back_populates="items"
    )

    dish: Mapped[Dish] = relationship()
