"""Phase 2: pattern layout fields, product colour_hex, per-pattern wastage settings

Revision ID: 0002_phase2_patterns
Revises: 0001_initial_schema
Create Date: 2026-12-23 20:00:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0002_phase2_patterns"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("products", sa.Column("colour_hex", sa.String(length=7), nullable=True))

    op.add_column("admin_settings", sa.Column("wastage_diagonal_pct", sa.Numeric(6, 2), nullable=True))
    op.add_column("admin_settings", sa.Column("wastage_brick_pct", sa.Numeric(6, 2), nullable=True))
    op.add_column("admin_settings", sa.Column("wastage_herringbone_pct", sa.Numeric(6, 2), nullable=True))
    op.add_column("admin_settings", sa.Column("wastage_chevron_pct", sa.Numeric(6, 2), nullable=True))

    op.add_column(
        "quotation_surfaces",
        sa.Column("pattern", sa.String(length=24), nullable=False, server_default="straight"),
    )
    op.add_column(
        "quotation_surfaces",
        sa.Column("direction", sa.String(length=16), nullable=False, server_default="auto"),
    )
    op.add_column(
        "quotation_surfaces",
        sa.Column("layout_origin", sa.String(length=24), nullable=False, server_default="bottom-left"),
    )
    op.add_column("quotation_surfaces", sa.Column("grout_color", sa.String(length=16), nullable=True))
    op.add_column("quotation_surfaces", sa.Column("wastage_pct_snapshot", sa.Numeric(6, 2), nullable=True))


def downgrade() -> None:
    op.drop_column("quotation_surfaces", "wastage_pct_snapshot")
    op.drop_column("quotation_surfaces", "grout_color")
    op.drop_column("quotation_surfaces", "layout_origin")
    op.drop_column("quotation_surfaces", "direction")
    op.drop_column("quotation_surfaces", "pattern")

    op.drop_column("admin_settings", "wastage_chevron_pct")
    op.drop_column("admin_settings", "wastage_herringbone_pct")
    op.drop_column("admin_settings", "wastage_brick_pct")
    op.drop_column("admin_settings", "wastage_diagonal_pct")

    op.drop_column("products", "colour_hex")
