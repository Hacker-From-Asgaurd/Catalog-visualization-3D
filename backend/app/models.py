from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    Sequence,
    String,
    Text,
    event,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


TILE_TYPES: tuple[str, ...] = (
    "vitrified",
    "double charge",
    "GVT/PGVT",
    "full body",
    "ceramic",
    "porcelain",
    "wooden finish",
    "parking",
    "elevation",
    "digital wall",
    "designer/3D",
    "marble-look",
    "large-format",
)

PATTERNS: tuple[str, ...] = (
    "straight",
    "diagonal",
    "brick",
    "herringbone",
    "chevron",
)

LAYOUT_ORIGINS: tuple[str, ...] = (
    "bottom-left",
    "center",
)

ROOM_TYPES: tuple[str, ...] = (
    "interior",
    "exterior_elevation",
    "parking",
)

ORDER_STATUSES: tuple[str, ...] = (
    "draft",
    "confirmed",
    "dispatched",
    "delivered",
    "cancelled",
)

MOVEMENT_TYPES: tuple[str, ...] = (
    "receipt",
    "reserve",
    "release",
    "dispatch",
    "adjustment",
)

JSONVariant = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


quotation_number_seq = Sequence("quotation_number_seq", start=1, increment=1, metadata=Base.metadata)
order_number_seq = Sequence("order_number_seq", start=1, increment=1, metadata=Base.metadata)


class QuoteSequenceCounter(Base):
    """Fallback counter row used only on dialects without native CREATE SEQUENCE (e.g. SQLite tests)."""

    __tablename__ = "quote_sequence_counters"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_val: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class AdminUser(Base):
    __tablename__ = "admin_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("on_hand_boxes >= 0", name="ck_products_on_hand_nonneg"),
        CheckConstraint("reserved_boxes >= 0", name="ck_products_reserved_nonneg"),
        CheckConstraint("reserved_boxes <= on_hand_boxes", name="ck_products_reserved_le_on_hand"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    brand: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    tile_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    length_mm: Mapped[int] = mapped_column(Integer, nullable=False)
    width_mm: Mapped[int] = mapped_column(Integer, nullable=False)
    thickness_mm: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    finish: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    tiles_per_box: Mapped[int] = mapped_column(Integer, nullable=False)
    price_per_m2: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    stock_boxes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    on_hand_boxes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    reserved_boxes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    low_stock_threshold_boxes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    colour_hex: Mapped[str | None] = mapped_column(String(7), nullable=True)
    suitable_parking: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    suitable_exterior: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    def __init__(self, **kwargs):
        if "on_hand_boxes" not in kwargs:
            kwargs["on_hand_boxes"] = kwargs.get("stock_boxes", 0)
        reserved = kwargs.get("reserved_boxes", 0) or 0
        kwargs.setdefault("reserved_boxes", reserved)
        kwargs["stock_boxes"] = max(0, int(kwargs["on_hand_boxes"]) - int(reserved))
        super().__init__(**kwargs)

    @property
    def available_boxes(self) -> int:
        return int(self.on_hand_boxes) - int(self.reserved_boxes)

    images: Mapped[list["ProductImage"]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="ProductImage.sort_order, ProductImage.id",
    )


class ProductImage(Base):
    __tablename__ = "product_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True, nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    alt_text: Mapped[str | None] = mapped_column(String(200), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    product: Mapped["Product"] = relationship(back_populates="images")


class AdminSettings(Base):
    __tablename__ = "admin_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    showroom_name: Mapped[str] = mapped_column(String(200), nullable=False)
    currency_symbol: Mapped[str] = mapped_column(String(8), nullable=False, default="₹")
    quote_prefix: Mapped[str] = mapped_column(String(16), nullable=False, default="QT")

    wastage_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    wastage_diagonal_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    wastage_brick_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    wastage_herringbone_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    wastage_chevron_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    wastage_skirting_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    cutting_kerf_mm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    default_joint_mm: Mapped[int] = mapped_column(Integer, nullable=False)

    adhesive_kg_per_m2: Mapped[Decimal] = mapped_column(Numeric(8, 3), nullable=False)
    adhesive_pack_kg: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    adhesive_price_per_pack: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    grout_depth_mm: Mapped[int] = mapped_column(Integer, nullable=False)
    grout_density_kg_dm3: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    grout_pack_kg: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    grout_price_per_pack: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    labour_rate_per_m2: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    skirting_labour_rate_per_m: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    staircase_labour_rate_per_m2: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    transport_flat_rate: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    tile_tax_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    adhesive_tax_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    grout_tax_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    labour_tax_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    transport_tax_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    photo_retention_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class Quotation(Base):
    __tablename__ = "quotations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    quote_number: Mapped[str] = mapped_column(String(40), unique=True, index=True, nullable=False)
    public_token: Mapped[str] = mapped_column(String(96), unique=True, index=True, nullable=False)

    customer_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    customer_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    settings_snapshot: Mapped[dict] = mapped_column(JSONVariant, nullable=False)
    stock_warnings_json: Mapped[list] = mapped_column(JSONVariant, nullable=False, default=list)

    subtotal_before_tax: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total_discount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    total_tax: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    grand_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    rooms: Mapped[list["QuotationRoom"]] = relationship(
        back_populates="quotation", cascade="all, delete-orphan", order_by="QuotationRoom.sort_order, QuotationRoom.id"
    )
    surfaces: Mapped[list["QuotationSurface"]] = relationship(
        back_populates="quotation", cascade="all, delete-orphan", order_by="QuotationSurface.id"
    )
    lines: Mapped[list["QuotationLine"]] = relationship(
        back_populates="quotation", cascade="all, delete-orphan", order_by="QuotationLine.id"
    )


class QuotationRoom(Base):
    __tablename__ = "quotation_rooms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    quotation_id: Mapped[int] = mapped_column(ForeignKey("quotations.id", ondelete="CASCADE"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    room_type: Mapped[str] = mapped_column(String(32), default="interior", server_default="interior", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)

    quotation: Mapped["Quotation"] = relationship(back_populates="rooms")
    surfaces: Mapped[list["QuotationSurface"]] = relationship(back_populates="room")


class QuotationSurface(Base):
    __tablename__ = "quotation_surfaces"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    quotation_id: Mapped[int] = mapped_column(ForeignKey("quotations.id", ondelete="CASCADE"), index=True, nullable=False)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("quotation_rooms.id", ondelete="CASCADE"), index=True, nullable=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), index=True, nullable=False)

    surface_type: Mapped[str] = mapped_column(String(24), nullable=False)  # floor | wall | stair_tread | stair_riser | skirting
    surface_role: Mapped[str] = mapped_column(String(24), default="standard", server_default="standard", nullable=False)
    unit_multiplier: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    parent_group_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    extra_meta_json: Mapped[dict | None] = mapped_column(JSONVariant, nullable=True)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    length_mm: Mapped[int] = mapped_column(Integer, nullable=False)
    width_mm: Mapped[int] = mapped_column(Integer, nullable=False)
    joint_mm: Mapped[int] = mapped_column(Integer, nullable=False)
    pattern: Mapped[str] = mapped_column(String(24), nullable=False, default="straight", server_default="straight")
    direction: Mapped[str] = mapped_column(String(16), nullable=False, default="auto", server_default="auto")
    orientation: Mapped[str] = mapped_column(String(16), nullable=False)  # resolved: lengthwise | rotated
    layout_origin: Mapped[str] = mapped_column(
        String(24), nullable=False, default="bottom-left", server_default="bottom-left"
    )
    grout_color: Mapped[str | None] = mapped_column(String(16), nullable=True)
    wastage_pct_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    openings_json: Mapped[list] = mapped_column(JSONVariant, nullable=False, default=list)

    tile_count_n: Mapped[int] = mapped_column(Integer, nullable=False)
    full_tiles: Mapped[int] = mapped_column(Integer, nullable=False)
    cut_tiles: Mapped[int] = mapped_column(Integer, nullable=False)
    net_area_m2: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)

    quotation: Mapped["Quotation"] = relationship(back_populates="surfaces")
    room: Mapped["QuotationRoom | None"] = relationship(back_populates="surfaces")
    product: Mapped["Product"] = relationship()


class QuotationLine(Base):
    __tablename__ = "quotation_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    quotation_id: Mapped[int] = mapped_column(ForeignKey("quotations.id", ondelete="CASCADE"), index=True, nullable=False)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), nullable=True)

    line_type: Mapped[str] = mapped_column(String(24), nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    product_code_snapshot: Mapped[str | None] = mapped_column(String(64), nullable=True)

    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(24), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    tax_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    meta_json: Mapped[dict] = mapped_column(JSONVariant, nullable=False, default=dict)

    quotation: Mapped["Quotation"] = relationship(back_populates="lines")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','confirmed','dispatched','delivered','cancelled')",
            name="ck_orders_status",
        ),
        Index(
            "uq_orders_active_quotation",
            "quotation_id",
            unique=True,
            postgresql_where=text("status <> 'cancelled'"),
            sqlite_where=text("status <> 'cancelled'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_number: Mapped[str] = mapped_column(String(40), unique=True, index=True, nullable=False)
    quotation_id: Mapped[int] = mapped_column(
        ForeignKey("quotations.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), default="draft", server_default="draft", index=True, nullable=False)

    customer_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    customer_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    currency_symbol: Mapped[str] = mapped_column(String(8), nullable=False, default="₹", server_default="₹")

    subtotal_before_tax: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total_discount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    total_tax: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    grand_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    created_by_admin_id: Mapped[int | None] = mapped_column(
        ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    quotation: Mapped["Quotation"] = relationship()
    lines: Mapped[list["OrderLine"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderLine.id"
    )


class OrderLine(Base):
    __tablename__ = "order_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True, nullable=False)
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), index=True, nullable=True
    )

    line_type: Mapped[str] = mapped_column(String(24), nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    product_code_snapshot: Mapped[str | None] = mapped_column(String(64), nullable=True)
    boxes_required: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(24), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    tax_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    meta_json: Mapped[dict] = mapped_column(JSONVariant, nullable=False, default=dict)

    order: Mapped["Order"] = relationship(back_populates="lines")
    product: Mapped["Product | None"] = relationship()


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), index=True, nullable=True
    )
    admin_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=True
    )

    movement_type: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    delta_on_hand_boxes: Mapped[int] = mapped_column(Integer, nullable=False)
    delta_reserved_boxes: Mapped[int] = mapped_column(Integer, nullable=False)
    on_hand_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_after: Mapped[int] = mapped_column(Integer, nullable=False)
    available_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True, nullable=False)

    product: Mapped["Product"] = relationship()
    order: Mapped["Order | None"] = relationship()


@event.listens_for(StockMovement, "before_update")
def _prevent_movement_update(mapper, connection, target):  # noqa: ARG001
    raise ValueError("stock_movements is append-only; UPDATE is not allowed")


@event.listens_for(StockMovement, "before_delete")
def _prevent_movement_delete(mapper, connection, target):  # noqa: ARG001
    raise ValueError("stock_movements is append-only; DELETE is not allowed")


class RoomPhoto(Base):
    __tablename__ = "room_photos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    photo_token: Mapped[str] = mapped_column(String(96), unique=True, index=True, nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    embedding_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    mask_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    width_px: Mapped[int] = mapped_column(Integer, nullable=False)
    height_px: Mapped[int] = mapped_column(Integer, nullable=False)
    consent_accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
