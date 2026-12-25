
from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base

if TYPE_CHECKING:
    from backend.app.models.restaurant import Restaurant


class Dish(Base):
    """Menu item belonging to a restaurant."""

    __tablename__ = "dishes"

    __table_args__ = (
        CheckConstraint(
            "veg_type IN ('veg', 'egg', 'nonveg')",
            name="ck_dishes_veg_type",
        ),
        CheckConstraint(
            "spice_level BETWEEN 0 AND 5",
            name="ck_dishes_spice_level",
        ),
        CheckConstraint(
            "price >= 0",
            name="ck_dishes_price",
        ),
        CheckConstraint(
            "prep_minutes >= 0",
            name="ck_dishes_prep_minutes",
        ),
        CheckConstraint(
            "rating BETWEEN 0 AND 5",
            name="ck_dishes_rating",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(5), primary_key=True
    )

    restaurant_id: Mapped[str] = mapped_column(
        String(4),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(255), nullable=False
    )

    veg_type: Mapped[str] = mapped_column(
        String(10), nullable=False
    )

    jain_friendly: Mapped[bool] = mapped_column(
        Boolean, nullable=False
    )

    spice_level: Mapped[int] = mapped_column(
        Integer, nullable=False
    )

    allergens: Mapped[list[str]] = mapped_column(
        ARRAY(String(50)), nullable=False
    )

    price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False
    )

    prep_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False
    )

    rating: Mapped[float] = mapped_column(
        Float, nullable=False
    )

    restaurant: Mapped[Restaurant] = relationship(
        back_populates="dishes"
    )
