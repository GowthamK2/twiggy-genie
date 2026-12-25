
from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base

if TYPE_CHECKING:
    from backend.app.models.dish import Dish


class Restaurant(Base):
    """Restaurant catalogue entity."""

    __tablename__ = "restaurants"

    __table_args__ = (
        CheckConstraint(
            "rating BETWEEN 0 AND 5",
            name="ck_restaurants_rating",
        ),
        CheckConstraint(
            "price_band BETWEEN 1 AND 4",
            name="ck_restaurants_price_band",
        ),
        CheckConstraint(
            "lat BETWEEN -90 AND 90",
            name="ck_restaurants_latitude",
        ),
        CheckConstraint(
            "lng BETWEEN -180 AND 180",
            name="ck_restaurants_longitude",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(4), primary_key=True
    )

    name: Mapped[str] = mapped_column(
        String(255), nullable=False
    )

    city: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True
    )

    cuisine: Mapped[str] = mapped_column(
        String(100), nullable=False, index=True
    )

    description: Mapped[str] = mapped_column(
        Text, nullable=False
    )

    lat: Mapped[float] = mapped_column(
        Float, nullable=False
    )

    lng: Mapped[float] = mapped_column(
        Float, nullable=False
    )

    rating: Mapped[float] = mapped_column(
        Float, nullable=False
    )

    open_hours: Mapped[str] = mapped_column(
        String(50), nullable=False
    )

    is_open: Mapped[bool] = mapped_column(
        Boolean, nullable=False
    )

    price_band: Mapped[int] = mapped_column(
        Integer, nullable=False
    )

    dishes: Mapped[list[Dish]] = relationship(
        back_populates="restaurant",
        passive_deletes="all",
    )
