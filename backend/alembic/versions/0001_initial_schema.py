"""Initial schema for tile showroom Phase 1

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-23 00:00:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE IF NOT EXISTS quotation_number_seq START 1 INCREMENT 1")

    op.create_table(
        "quote_sequence_counters",
        sa.Column("name", sa.String(length=64), primary_key=True),
        sa.Column("last_val", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "admin_users",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_admin_users_email", "admin_users", ["email"], unique=True)

    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("brand", sa.String(length=120), nullable=False),
        sa.Column("tile_type", sa.String(length=64), nullable=False),
        sa.Column("length_mm", sa.Integer(), nullable=False),
        sa.Column("width_mm", sa.Integer(), nullable=False),
        sa.Column("thickness_mm", sa.Numeric(4, 1), nullable=False),
        sa.Column("finish", sa.String(length=80), nullable=False),
        sa.Column("tiles_per_box", sa.Integer(), nullable=False),
        sa.Column("price_per_m2", sa.Numeric(12, 2), nullable=False),
        sa.Column("stock_boxes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_products_code", "products", ["code"], unique=True)
    op.create_index("ix_products_brand", "products", ["brand"])
    op.create_index("ix_products_tile_type", "products", ["tile_type"])
    op.create_index("ix_products_finish", "products", ["finish"])
    op.create_index("ix_products_is_active", "products", ["is_active"])

    op.create_table(
        "product_images",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("url", sa.String(length=500), nullable=False),
        sa.Column("alt_text", sa.String(length=200), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_product_images_product_id", "product_images", ["product_id"])

    op.create_table(
        "admin_settings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("showroom_name", sa.String(length=200), nullable=False),
        sa.Column("currency_symbol", sa.String(length=8), nullable=False),
        sa.Column("quote_prefix", sa.String(length=16), nullable=False),
        sa.Column("wastage_pct", sa.Numeric(6, 2), nullable=False),
        sa.Column("default_joint_mm", sa.Integer(), nullable=False),
        sa.Column("adhesive_kg_per_m2", sa.Numeric(8, 3), nullable=False),
        sa.Column("adhesive_pack_kg", sa.Numeric(8, 2), nullable=False),
        sa.Column("adhesive_price_per_pack", sa.Numeric(12, 2), nullable=False),
        sa.Column("grout_depth_mm", sa.Integer(), nullable=False),
        sa.Column("grout_density_kg_dm3", sa.Numeric(6, 3), nullable=False),
        sa.Column("grout_pack_kg", sa.Numeric(8, 2), nullable=False),
        sa.Column("grout_price_per_pack", sa.Numeric(12, 2), nullable=False),
        sa.Column("labour_rate_per_m2", sa.Numeric(12, 2), nullable=False),
        sa.Column("transport_flat_rate", sa.Numeric(12, 2), nullable=False),
        sa.Column("tile_tax_pct", sa.Numeric(6, 2), nullable=False),
        sa.Column("adhesive_tax_pct", sa.Numeric(6, 2), nullable=False),
        sa.Column("grout_tax_pct", sa.Numeric(6, 2), nullable=False),
        sa.Column("labour_tax_pct", sa.Numeric(6, 2), nullable=False),
        sa.Column("transport_tax_pct", sa.Numeric(6, 2), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

    op.create_table(
        "quotations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("quote_number", sa.String(length=40), nullable=False),
        sa.Column("public_token", sa.String(length=96), nullable=False),
        sa.Column("customer_name", sa.String(length=200), nullable=True),
        sa.Column("customer_phone", sa.String(length=40), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("settings_snapshot", json_type, nullable=False),
        sa.Column("stock_warnings_json", json_type, nullable=False),
        sa.Column("subtotal_before_tax", sa.Numeric(14, 2), nullable=False),
        sa.Column("total_discount", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("total_tax", sa.Numeric(14, 2), nullable=False),
        sa.Column("grand_total", sa.Numeric(14, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_quotations_quote_number", "quotations", ["quote_number"], unique=True)
    op.create_index("ix_quotations_public_token", "quotations", ["public_token"], unique=True)

    op.create_table(
        "quotation_surfaces",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("quotation_id", sa.Integer(), sa.ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("surface_type", sa.String(length=16), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("length_mm", sa.Integer(), nullable=False),
        sa.Column("width_mm", sa.Integer(), nullable=False),
        sa.Column("joint_mm", sa.Integer(), nullable=False),
        sa.Column("orientation", sa.String(length=16), nullable=False),
        sa.Column("openings_json", json_type, nullable=False),
        sa.Column("tile_count_n", sa.Integer(), nullable=False),
        sa.Column("full_tiles", sa.Integer(), nullable=False),
        sa.Column("cut_tiles", sa.Integer(), nullable=False),
        sa.Column("net_area_m2", sa.Numeric(12, 4), nullable=False),
    )
    op.create_index("ix_quotation_surfaces_quotation_id", "quotation_surfaces", ["quotation_id"])
    op.create_index("ix_quotation_surfaces_product_id", "quotation_surfaces", ["product_id"])

    op.create_table(
        "quotation_lines",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("quotation_id", sa.Integer(), sa.ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("line_type", sa.String(length=24), nullable=False),
        sa.Column("description", sa.String(length=300), nullable=False),
        sa.Column("product_code_snapshot", sa.String(length=64), nullable=True),
        sa.Column("quantity", sa.Numeric(12, 4), nullable=False),
        sa.Column("unit", sa.String(length=24), nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("discount_amount", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("tax_pct", sa.Numeric(6, 2), nullable=False),
        sa.Column("line_total", sa.Numeric(14, 2), nullable=False),
        sa.Column("meta_json", json_type, nullable=False),
    )
    op.create_index("ix_quotation_lines_quotation_id", "quotation_lines", ["quotation_id"])


def downgrade() -> None:
    op.drop_table("quotation_lines")
    op.drop_table("quotation_surfaces")
    op.drop_table("quotations")
    op.drop_table("admin_settings")
    op.drop_table("product_images")
    op.drop_table("products")
    op.drop_table("admin_users")
    op.drop_table("quote_sequence_counters")
    op.execute("DROP SEQUENCE IF EXISTS quotation_number_seq")
