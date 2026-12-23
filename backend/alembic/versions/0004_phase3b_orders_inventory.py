"""Phase 3B: orders, whole-box inventory (on hand / reserved / available), and append-only stock movement ledger

Revision ID: 0004_phase3b_orders_inventory
Revises: 0003_phase3a_rooms_features
Create Date: 2026-12-23 22:00:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_phase3b_orders_inventory"
down_revision: Union[str, Sequence[str], None] = "0003_phase3a_rooms_features"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

    # 1. Product inventory columns & constraints (migrate existing stock_boxes -> on_hand_boxes)
    op.add_column("products", sa.Column("on_hand_boxes", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("products", sa.Column("reserved_boxes", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("products", sa.Column("low_stock_threshold_boxes", sa.Integer(), nullable=True))

    op.execute("UPDATE products SET on_hand_boxes = stock_boxes, reserved_boxes = 0")

    op.create_check_constraint("ck_products_on_hand_nonneg", "products", "on_hand_boxes >= 0")
    op.create_check_constraint("ck_products_reserved_nonneg", "products", "reserved_boxes >= 0")
    op.create_check_constraint("ck_products_reserved_le_on_hand", "products", "reserved_boxes <= on_hand_boxes")

    # 2. Order number sequence on PostgreSQL
    if bind.dialect.name == "postgresql":
        op.execute("CREATE SEQUENCE IF NOT EXISTS order_number_seq START 1 INCREMENT 1")

    # 3. Orders & Order Lines
    op.create_table(
        "orders",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("order_number", sa.String(length=40), nullable=False),
        sa.Column("quotation_id", sa.Integer(), sa.ForeignKey("quotations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("customer_name", sa.String(length=200), nullable=True),
        sa.Column("customer_phone", sa.String(length=40), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("currency_symbol", sa.String(length=8), nullable=False, server_default="₹"),
        sa.Column("subtotal_before_tax", sa.Numeric(14, 2), nullable=False),
        sa.Column("total_discount", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("total_tax", sa.Numeric(14, 2), nullable=False),
        sa.Column("grand_total", sa.Numeric(14, 2), nullable=False),
        sa.Column("created_by_admin_id", sa.Integer(), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancellation_reason", sa.String(length=300), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft','confirmed','dispatched','delivered','cancelled')",
            name="ck_orders_status",
        ),
    )
    op.create_index("ix_orders_order_number", "orders", ["order_number"], unique=True)
    op.create_index("ix_orders_quotation_id", "orders", ["quotation_id"])
    op.create_index("ix_orders_status", "orders", ["status"])
    op.create_index(
        "uq_orders_active_quotation",
        "orders",
        ["quotation_id"],
        unique=True,
        postgresql_where=sa.text("status <> 'cancelled'"),
        sqlite_where=sa.text("status <> 'cancelled'"),
    )

    op.create_table(
        "order_lines",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("line_type", sa.String(length=24), nullable=False),
        sa.Column("description", sa.String(length=300), nullable=False),
        sa.Column("product_code_snapshot", sa.String(length=64), nullable=True),
        sa.Column("boxes_required", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quantity", sa.Numeric(12, 4), nullable=False),
        sa.Column("unit", sa.String(length=24), nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("discount_amount", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("tax_pct", sa.Numeric(6, 2), nullable=False),
        sa.Column("line_total", sa.Numeric(14, 2), nullable=False),
        sa.Column("meta_json", json_type, nullable=False),
    )
    op.create_index("ix_order_lines_order_id", "order_lines", ["order_id"])
    op.create_index("ix_order_lines_product_id", "order_lines", ["product_id"])

    # 4. Append-only Stock Movement Ledger + opening balance receipts
    op.create_table(
        "stock_movements",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("admin_user_id", sa.Integer(), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("movement_type", sa.String(length=24), nullable=False),
        sa.Column("delta_on_hand_boxes", sa.Integer(), nullable=False),
        sa.Column("delta_reserved_boxes", sa.Integer(), nullable=False),
        sa.Column("on_hand_after", sa.Integer(), nullable=False),
        sa.Column("reserved_after", sa.Integer(), nullable=False),
        sa.Column("available_after", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=300), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_stock_movements_product_id", "stock_movements", ["product_id"])
    op.create_index("ix_stock_movements_order_id", "stock_movements", ["order_id"])
    op.create_index("ix_stock_movements_movement_type", "stock_movements", ["movement_type"])
    op.create_index("ix_stock_movements_created_at", "stock_movements", ["created_at"])

    op.execute(
        """
        INSERT INTO stock_movements (
            product_id, order_id, admin_user_id, movement_type,
            delta_on_hand_boxes, delta_reserved_boxes,
            on_hand_after, reserved_after, available_after,
            reason, created_at
        )
        SELECT
            id, NULL, NULL, 'receipt',
            on_hand_boxes, 0,
            on_hand_boxes, 0, on_hand_boxes,
            'opening balance', CURRENT_TIMESTAMP
        FROM products
        WHERE on_hand_boxes > 0
        """
    )

    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_stock_movement_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'stock_movements is append-only; % is not allowed', TG_OP;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_stock_movements_append_only
            BEFORE UPDATE OR DELETE ON stock_movements
            FOR EACH ROW EXECUTE FUNCTION prevent_stock_movement_mutation();
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_stock_movements_append_only ON stock_movements")
        op.execute("DROP FUNCTION IF EXISTS prevent_stock_movement_mutation()")

    op.drop_index("ix_stock_movements_created_at", table_name="stock_movements")
    op.drop_index("ix_stock_movements_movement_type", table_name="stock_movements")
    op.drop_index("ix_stock_movements_order_id", table_name="stock_movements")
    op.drop_index("ix_stock_movements_product_id", table_name="stock_movements")
    op.drop_table("stock_movements")

    op.drop_index("ix_order_lines_product_id", table_name="order_lines")
    op.drop_index("ix_order_lines_order_id", table_name="order_lines")
    op.drop_table("order_lines")

    op.drop_index("uq_orders_active_quotation", table_name="orders")
    op.drop_index("ix_orders_status", table_name="orders")
    op.drop_index("ix_orders_quotation_id", table_name="orders")
    op.drop_index("ix_orders_order_number", table_name="orders")
    op.drop_table("orders")

    if bind.dialect.name == "postgresql":
        op.execute("DROP SEQUENCE IF EXISTS order_number_seq")

    op.drop_constraint("ck_products_reserved_le_on_hand", "products", type_="check")
    op.drop_constraint("ck_products_reserved_nonneg", "products", type_="check")
    op.drop_constraint("ck_products_on_hand_nonneg", "products", type_="check")
    op.drop_column("products", "low_stock_threshold_boxes")
    op.drop_column("products", "reserved_boxes")
    op.drop_column("products", "on_hand_boxes")
