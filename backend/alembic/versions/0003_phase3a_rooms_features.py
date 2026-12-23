"""Phase 3A: multi-room projects, staircase, skirting, borders, suitability flags

Revision ID: 0003_phase3a_rooms_features
Revises: 0002_phase2_patterns
Create Date: 2026-12-23 20:45:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_phase3a_rooms_features"
down_revision: Union[str, Sequence[str], None] = "0002_phase2_patterns"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("products", sa.Column("suitable_parking", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("products", sa.Column("suitable_exterior", sa.Boolean(), nullable=False, server_default=sa.false()))

    op.add_column("admin_settings", sa.Column("wastage_skirting_pct", sa.Numeric(6, 2), nullable=True))
    op.add_column("admin_settings", sa.Column("cutting_kerf_mm", sa.Integer(), nullable=True))
    op.add_column("admin_settings", sa.Column("skirting_labour_rate_per_m", sa.Numeric(12, 2), nullable=True))
    op.add_column("admin_settings", sa.Column("staircase_labour_rate_per_m2", sa.Numeric(12, 2), nullable=True))

    op.create_table(
        "quotation_rooms",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("quotation_id", sa.Integer(), sa.ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("room_type", sa.String(length=32), nullable=False, server_default="interior"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("subtotal_amount", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
    )
    op.create_index("ix_quotation_rooms_quotation_id", "quotation_rooms", ["quotation_id"])

    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

    op.alter_column("quotation_surfaces", "surface_type", type_=sa.String(length=24), existing_type=sa.String(length=16))
    op.add_column(
        "quotation_surfaces",
        sa.Column("room_id", sa.Integer(), sa.ForeignKey("quotation_rooms.id", ondelete="CASCADE"), nullable=True),
    )
    op.create_index("ix_quotation_surfaces_room_id", "quotation_surfaces", ["room_id"])
    op.add_column(
        "quotation_surfaces",
        sa.Column("surface_role", sa.String(length=24), nullable=False, server_default="standard"),
    )
    op.add_column(
        "quotation_surfaces",
        sa.Column("unit_multiplier", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column("quotation_surfaces", sa.Column("parent_group_id", sa.String(length=64), nullable=True))
    op.add_column("quotation_surfaces", sa.Column("extra_meta_json", json_type, nullable=True))


def downgrade() -> None:
    op.drop_column("quotation_surfaces", "extra_meta_json")
    op.drop_column("quotation_surfaces", "parent_group_id")
    op.drop_column("quotation_surfaces", "unit_multiplier")
    op.drop_column("quotation_surfaces", "surface_role")
    op.drop_index("ix_quotation_surfaces_room_id", table_name="quotation_surfaces")
    op.drop_column("quotation_surfaces", "room_id")
    op.alter_column("quotation_surfaces", "surface_type", type_=sa.String(length=16), existing_type=sa.String(length=24))

    op.drop_table("quotation_rooms")

    op.drop_column("admin_settings", "staircase_labour_rate_per_m2")
    op.drop_column("admin_settings", "skirting_labour_rate_per_m")
    op.drop_column("admin_settings", "cutting_kerf_mm")
    op.drop_column("admin_settings", "wastage_skirting_pct")

    op.drop_column("products", "suitable_exterior")
    op.drop_column("products", "suitable_parking")
