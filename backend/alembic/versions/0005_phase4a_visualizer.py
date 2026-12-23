"""Phase 4A: private room photos, EXIF-stripped storage, retention period, and visualizer support

Revision ID: 0005_phase4a_visualizer
Revises: 0004_phase3b_orders_inventory
Create Date: 2026-12-23 23:00:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0005_phase4a_visualizer"
down_revision: Union[str, Sequence[str], None] = "0004_phase3b_orders_inventory"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("admin_settings", sa.Column("photo_retention_hours", sa.Integer(), nullable=True))

    op.create_table(
        "room_photos",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("photo_token", sa.String(length=96), nullable=False),
        sa.Column("file_path", sa.String(length=500), nullable=False),
        sa.Column("embedding_path", sa.String(length=500), nullable=True),
        sa.Column("mask_path", sa.String(length=500), nullable=True),
        sa.Column("mime_type", sa.String(length=64), nullable=False),
        sa.Column("width_px", sa.Integer(), nullable=False),
        sa.Column("height_px", sa.Integer(), nullable=False),
        sa.Column("consent_accepted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_room_photos_photo_token", "room_photos", ["photo_token"], unique=True)
    op.create_index("ix_room_photos_expires_at", "room_photos", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_room_photos_expires_at", table_name="room_photos")
    op.drop_index("ix_room_photos_photo_token", table_name="room_photos")
    op.drop_table("room_photos")
    op.drop_column("admin_settings", "photo_retention_hours")
