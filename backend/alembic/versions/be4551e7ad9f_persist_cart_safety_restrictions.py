
"""persist cart safety restrictions

Revision ID: be4551e7ad9f
Revises: 59ef0ea2c82a
Create Date: 2026-12-25 17:50:17.808617
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "be4551e7ad9f"
down_revision: str | Sequence[str] | None = "59ef0ea2c82a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add persistent cart safety restrictions."""

    op.add_column(
        "carts",
        sa.Column(
            "allowed_veg_types",
            postgresql.ARRAY(
                sa.String(length=10)
            ),
            server_default=sa.text(
                "ARRAY['veg', 'egg', 'nonveg']::varchar[]"
            ),
            nullable=False,
        ),
    )

    op.add_column(
        "carts",
        sa.Column(
            "excluded_allergens",
            postgresql.ARRAY(
                sa.String(length=50)
            ),
            server_default=sa.text(
                "'{}'::varchar[]"
            ),
            nullable=False,
        ),
    )

    op.add_column(
        "carts",
        sa.Column(
            "max_total",
            sa.Numeric(
                precision=10,
                scale=2,
            ),
            nullable=True,
        ),
    )

    op.add_column(
        "carts",
        sa.Column(
            "requires_jain",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )

    op.create_check_constraint(
        "ck_carts_max_total",
        "carts",
        "max_total IS NULL OR max_total > 0",
    )

    op.create_check_constraint(
        "ck_carts_allowed_veg_types",
        "carts",
        "allowed_veg_types <@ "
        "ARRAY['veg', 'egg', 'nonveg']::varchar[] "
        "AND cardinality(allowed_veg_types) > 0 "
        "AND array_position(allowed_veg_types, NULL) IS NULL",
    )

    op.create_check_constraint(
        "ck_carts_excluded_allergens",
        "carts",
        "excluded_allergens <@ "
        "ARRAY['dairy', 'gluten', 'soy', 'peanut', "
        "'tree_nut', 'egg', 'shellfish']::varchar[] "
        "AND array_position(excluded_allergens, NULL) IS NULL",
    )

    op.create_check_constraint(
        "ck_carts_jain_policy",
        "carts",
        "NOT requires_jain OR "
        "allowed_veg_types <@ ARRAY['veg']::varchar[]",
    )


def downgrade() -> None:
    """Remove persistent cart safety restrictions."""

    op.drop_constraint(
        "ck_carts_jain_policy",
        "carts",
        type_="check",
    )

    op.drop_constraint(
        "ck_carts_excluded_allergens",
        "carts",
        type_="check",
    )

    op.drop_constraint(
        "ck_carts_allowed_veg_types",
        "carts",
        type_="check",
    )

    op.drop_constraint(
        "ck_carts_max_total",
        "carts",
        type_="check",
    )

    op.drop_column(
        "carts",
        "requires_jain",
    )

    op.drop_column(
        "carts",
        "max_total",
    )

    op.drop_column(
        "carts",
        "excluded_allergens",
    )

    op.drop_column(
        "carts",
        "allowed_veg_types",
    )
