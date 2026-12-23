from datetime import datetime
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import LAYOUT_ORIGINS, MOVEMENT_TYPES, ORDER_STATUSES, PATTERNS, ROOM_TYPES, TILE_TYPES


# ---------- Auth & Config ----------


class AdminLoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class PublicConfigResponse(BaseModel):
    showroom_name: str
    currency_symbol: str
    whatsapp_business_number: str
    public_app_url: str
    rates_configured: bool
    default_wastage_pct: Decimal | None = None
    pattern_wastages: dict[str, Decimal | None] = {}
    wastage_skirting_pct: Decimal | None = None
    cutting_kerf_mm: int | None = None
    skirting_labour_rate_per_m: Decimal | None = None
    staircase_labour_rate_per_m2: Decimal | None = None
    photo_retention_hours: int | None = None
    default_joint_mm: int | None = None
    tile_types: list[str] = list(TILE_TYPES)
    patterns: list[str] = list(PATTERNS)
    layout_origins: list[str] = list(LAYOUT_ORIGINS)
    room_types: list[str] = list(ROOM_TYPES)


# ---------- Products ----------


class ProductImageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    alt_text: str | None = None
    sort_order: int
    is_primary: bool


class ProductBase(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    brand: str = Field(min_length=1, max_length=120)
    tile_type: str
    length_mm: int = Field(gt=0, le=10000)
    width_mm: int = Field(gt=0, le=10000)
    thickness_mm: Decimal = Field(gt=Decimal("0"), max_digits=4, decimal_places=1)
    finish: str = Field(min_length=1, max_length=80)
    tiles_per_box: int = Field(gt=0, le=500)
    price_per_m2: Decimal = Field(ge=Decimal("0"), max_digits=12, decimal_places=2)
    stock_boxes: int = Field(ge=0)
    low_stock_threshold_boxes: int | None = Field(default=None, ge=0)
    colour_hex: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    suitable_parking: bool = False
    suitable_exterior: bool = False
    description: str | None = None

    @field_validator("tile_type")
    @classmethod
    def validate_tile_type(cls, v: str) -> str:
        if v not in TILE_TYPES:
            raise ValueError(f"tile_type must be one of: {', '.join(TILE_TYPES)}")
        return v


class ProductCreate(ProductBase):
    is_active: bool = True


class ProductUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    brand: str | None = Field(default=None, min_length=1, max_length=120)
    tile_type: str | None = None
    length_mm: int | None = Field(default=None, gt=0, le=10000)
    width_mm: int | None = Field(default=None, gt=0, le=10000)
    thickness_mm: Decimal | None = Field(default=None, gt=Decimal("0"), max_digits=4, decimal_places=1)
    finish: str | None = Field(default=None, min_length=1, max_length=80)
    tiles_per_box: int | None = Field(default=None, gt=0, le=500)
    price_per_m2: Decimal | None = Field(default=None, ge=Decimal("0"), max_digits=12, decimal_places=2)
    stock_boxes: int | None = Field(default=None, ge=0)
    low_stock_threshold_boxes: int | None = Field(default=None, ge=0)
    colour_hex: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    suitable_parking: bool | None = None
    suitable_exterior: bool | None = None
    description: str | None = None
    is_active: bool | None = None

    @field_validator("tile_type")
    @classmethod
    def validate_tile_type(cls, v: str | None) -> str | None:
        if v is not None and v not in TILE_TYPES:
            raise ValueError(f"tile_type must be one of: {', '.join(TILE_TYPES)}")
        return v


class ProductOut(ProductBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    on_hand_boxes: int
    reserved_boxes: int
    available_boxes: int
    low_stock_threshold_boxes: int | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    images: list[ProductImageOut] = []
    ignored_fields: list[str] = []
    warning_message: str | None = None


class ProductListResponse(BaseModel):
    items: list[ProductOut]
    total: int
    page: int
    page_size: int


class FilterFacetsResponse(BaseModel):
    tile_types: list[str]
    sizes: list[str]
    finishes: list[str]
    brands: list[str]
    min_price: Decimal | None
    max_price: Decimal | None


class CSVImportError(BaseModel):
    row: int
    code: str | None = None
    error: str


class CSVImportIgnoredStock(BaseModel):
    row: int
    code: str | None = None
    submitted_stock_boxes: int
    current_on_hand_boxes: int
    message: str


class CSVImportResponse(BaseModel):
    created: int
    updated: int
    errors: list[CSVImportError] = []
    ignored_stock: list[CSVImportIgnoredStock] = []


# ---------- Admin Settings ----------


class AdminSettingsSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    showroom_name: str = Field(min_length=1, max_length=200)
    currency_symbol: str = Field(min_length=1, max_length=8)
    quote_prefix: str = Field(min_length=1, max_length=16)

    wastage_pct: Decimal = Field(ge=Decimal("0"), le=Decimal("100"), max_digits=6, decimal_places=2)
    wastage_diagonal_pct: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"), max_digits=6, decimal_places=2)
    wastage_brick_pct: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"), max_digits=6, decimal_places=2)
    wastage_herringbone_pct: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"), max_digits=6, decimal_places=2)
    wastage_chevron_pct: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"), max_digits=6, decimal_places=2)
    wastage_skirting_pct: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"), max_digits=6, decimal_places=2)
    cutting_kerf_mm: int | None = Field(default=None, ge=0, le=20)
    default_joint_mm: int = Field(ge=0, le=50)

    adhesive_kg_per_m2: Decimal = Field(ge=Decimal("0"), max_digits=8, decimal_places=3)
    adhesive_pack_kg: Decimal = Field(gt=Decimal("0"), max_digits=8, decimal_places=2)
    adhesive_price_per_pack: Decimal = Field(ge=Decimal("0"), max_digits=12, decimal_places=2)

    grout_depth_mm: int = Field(ge=0, le=50)
    grout_density_kg_dm3: Decimal = Field(ge=Decimal("0"), max_digits=6, decimal_places=3)
    grout_pack_kg: Decimal = Field(gt=Decimal("0"), max_digits=8, decimal_places=2)
    grout_price_per_pack: Decimal = Field(ge=Decimal("0"), max_digits=12, decimal_places=2)

    labour_rate_per_m2: Decimal = Field(ge=Decimal("0"), max_digits=12, decimal_places=2)
    skirting_labour_rate_per_m: Decimal | None = Field(default=None, ge=Decimal("0"), max_digits=12, decimal_places=2)
    staircase_labour_rate_per_m2: Decimal | None = Field(default=None, ge=Decimal("0"), max_digits=12, decimal_places=2)
    transport_flat_rate: Decimal = Field(ge=Decimal("0"), max_digits=12, decimal_places=2)

    tile_tax_pct: Decimal = Field(ge=Decimal("0"), le=Decimal("100"), max_digits=6, decimal_places=2)
    adhesive_tax_pct: Decimal = Field(ge=Decimal("0"), le=Decimal("100"), max_digits=6, decimal_places=2)
    grout_tax_pct: Decimal = Field(ge=Decimal("0"), le=Decimal("100"), max_digits=6, decimal_places=2)
    labour_tax_pct: Decimal = Field(ge=Decimal("0"), le=Decimal("100"), max_digits=6, decimal_places=2)
    transport_tax_pct: Decimal = Field(ge=Decimal("0"), le=Decimal("100"), max_digits=6, decimal_places=2)
    photo_retention_hours: int | None = Field(default=None, ge=1, le=720)


# ---------- Calculator & Quotations (Strict public inputs) ----------


class OpeningInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    width_mm: int = Field(gt=0, le=25000)
    height_mm: int = Field(gt=0, le=25000)
    offset_left_mm: int = Field(ge=0, le=25000)
    offset_bottom_mm: int = Field(ge=0, le=25000)


class SurfaceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(gt=0)
    surface_type: Literal["floor", "wall"]
    label: str = Field(default="Surface", min_length=1, max_length=120)
    length_mm: int = Field(gt=0, le=25000)
    width_mm: int = Field(gt=0, le=25000)
    joint_mm: int | None = Field(default=None, ge=0, le=50)
    pattern: Literal["straight", "diagonal", "brick", "herringbone", "chevron"] = "straight"
    orientation: Literal["auto", "lengthwise", "rotated"] = "auto"
    direction: Literal["auto", "lengthwise", "rotated"] | None = None
    layout_origin: Literal["bottom-left", "center"] = "bottom-left"
    grout_color: str = Field(default="#9CA3AF", pattern=r"^#[0-9A-Fa-f]{6}$")
    openings: list[OpeningInput] = Field(default_factory=list, max_length=25)


class BorderedFloorInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(default="Bordered Floor", min_length=1, max_length=120)
    length_mm: int = Field(gt=0, le=25000)
    width_mm: int = Field(gt=0, le=25000)
    product_id: int = Field(gt=0)
    field_joint_mm: int | None = Field(default=None, ge=0, le=50)
    field_pattern: Literal["straight", "diagonal", "brick", "herringbone", "chevron"] = "straight"
    field_orientation: Literal["auto", "lengthwise", "rotated"] = "auto"
    field_layout_origin: Literal["bottom-left", "center"] = "bottom-left"
    field_grout_color: str = Field(default="#9CA3AF", pattern=r"^#[0-9A-Fa-f]{6}$")
    border_product_id: int = Field(gt=0)
    border_joint_mm: int | None = Field(default=None, ge=0, le=50)
    border_layout_origin: Literal["bottom-left", "center"] = "bottom-left"
    border_grout_color: str = Field(default="#9CA3AF", pattern=r"^#[0-9A-Fa-f]{6}$")
    corner_product_id: int | None = Field(default=None, gt=0)


class StaircaseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(default="Staircase", min_length=1, max_length=120)
    step_count: int = Field(gt=0, le=200)
    step_width_mm: int = Field(gt=0, le=10000)
    tread_depth_mm: int = Field(gt=0, le=2000)
    riser_height_mm: int = Field(gt=0, le=1000)
    tread_product_id: int = Field(gt=0)
    tread_joint_mm: int | None = Field(default=None, ge=0, le=50)
    tread_pattern: Literal["straight", "diagonal", "brick", "herringbone", "chevron"] = "straight"
    tread_orientation: Literal["auto", "lengthwise", "rotated"] = "auto"
    tread_layout_origin: Literal["bottom-left", "center"] = "bottom-left"
    tread_grout_color: str = Field(default="#9CA3AF", pattern=r"^#[0-9A-Fa-f]{6}$")
    riser_product_id: int = Field(gt=0)
    riser_joint_mm: int | None = Field(default=None, ge=0, le=50)
    riser_pattern: Literal["straight", "diagonal", "brick", "herringbone", "chevron"] = "straight"
    riser_orientation: Literal["auto", "lengthwise", "rotated"] = "auto"
    riser_layout_origin: Literal["bottom-left", "center"] = "bottom-left"
    riser_grout_color: str = Field(default="#9CA3AF", pattern=r"^#[0-9A-Fa-f]{6}$")


class SkirtingDoorInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    offset_mm: int = Field(ge=0, le=25000)
    width_mm: int = Field(gt=0, le=25000)


class SkirtingWallSegmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(default="Wall", min_length=1, max_length=120)
    length_mm: int = Field(gt=0, le=25000)
    doors: list[SkirtingDoorInput] = Field(default_factory=list, max_length=20)


class SkirtingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(default="Skirting", min_length=1, max_length=120)
    product_id: int = Field(gt=0)
    height_mm: int = Field(gt=0, le=2000)
    joint_mm: int | None = Field(default=None, ge=0, le=50)
    grout_color: str = Field(default="#9CA3AF", pattern=r"^#[0-9A-Fa-f]{6}$")
    wall_segments: list[SkirtingWallSegmentInput] = Field(min_length=1, max_length=20)


class RoomInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    room_type: Literal["interior", "exterior_elevation", "parking"] = "interior"
    surfaces: list[SurfaceInput] = Field(default_factory=list, max_length=12)
    bordered_floors: list[BorderedFloorInput] = Field(default_factory=list, max_length=4)
    staircases: list[StaircaseInput] = Field(default_factory=list, max_length=4)
    skirtings: list[SkirtingInput] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def ensure_non_empty_room(self) -> "RoomInput":
        if not (self.surfaces or self.bordered_floors or self.staircases or self.skirtings):
            raise ValueError(f"Room '{self.name}' must contain at least one surface, staircase, skirting, or bordered floor.")
        return self


class CalculatorPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    surfaces: list[SurfaceInput] | None = Field(default=None, max_length=12)
    rooms: list[RoomInput] | None = Field(default=None, max_length=12)
    include_adhesive: bool = True
    include_grout: bool = True
    include_labour: bool = True
    include_transport: bool = False

    @model_validator(mode="after")
    def ensure_surfaces_or_rooms(self) -> "CalculatorPreviewRequest":
        has_surfaces = bool(self.surfaces)
        has_rooms = bool(self.rooms)
        if not has_surfaces and not has_rooms:
            raise ValueError("Provide at least one surface or room.")
        if has_surfaces and has_rooms:
            raise ValueError("Provide either 'surfaces' or 'rooms', not both.")
        return self


class QuotationCreateRequest(CalculatorPreviewRequest):
    model_config = ConfigDict(extra="forbid")

    customer_name: str | None = Field(default=None, max_length=200)
    customer_phone: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=1000)


class OrientationComparisonOut(BaseModel):
    orientation: Literal["lengthwise", "rotated"]
    tile_a_mm: int
    tile_b_mm: int
    n_length: int
    n_width: int
    tile_count_n: int
    full_tiles: int
    cut_tiles: int


class ClippedTileOut(BaseModel):
    source_tile_id: int
    status: Literal["full", "cut"]
    area_mm2: float
    rings: list[list[tuple[float, float]]]
    holes: list[list[list[tuple[float, float]]]] = []


class SurfaceCalculationOut(BaseModel):
    room_index: int = 0
    room_name: str = "Room 1"
    room_type: str = "interior"
    surface_role: str = "standard"
    unit_multiplier: int = 1
    parent_group_id: str | None = None
    extra_meta: dict = {}
    product_id: int
    product_code: str
    product_name: str
    product_colour_hex: str | None = None
    product_finish: str
    surface_type: str
    label: str
    length_mm: int
    width_mm: int
    joint_mm: int
    pattern: Literal["straight", "diagonal", "brick", "herringbone", "chevron"]
    direction: Literal["auto", "lengthwise", "rotated"]
    selected_orientation: Literal["lengthwise", "rotated"]
    layout_origin: Literal["bottom-left", "center"]
    grout_color: str
    wastage_pct: Decimal
    tile_a_mm: int
    tile_b_mm: int
    n_length: int
    n_width: int
    tile_count_n: int
    full_tiles: int
    cut_tiles: int
    net_area_m2: Decimal
    clipped_tile_area_mm2: float
    net_surface_area_mm2: float
    openings: list[OpeningInput]
    tiles: list[ClippedTileOut]
    lengthwise_option: OrientationComparisonOut
    rotated_option: OrientationComparisonOut


class RoomSubtotalOut(BaseModel):
    room_index: int
    name: str
    room_type: str
    net_area_m2: Decimal
    tile_count_n: int
    tile_share_total: Decimal
    labour_total: Decimal
    subtotal_amount: Decimal


class ProductPoolSummaryOut(BaseModel):
    product_id: int
    product_code: str
    product_name: str
    total_n: int
    wastage_pct: Decimal
    required_tiles: int
    tiles_per_box: int
    boxes_required: int
    stock_boxes: int
    exceeds_stock: bool
    billed_area_m2: Decimal
    price_per_m2: Decimal


class StockWarningOut(BaseModel):
    product_id: int
    product_code: str
    product_name: str
    boxes_required: int
    stock_boxes: int
    shortfall_boxes: int
    message: str


class QuotationLineOut(BaseModel):
    line_type: str
    description: str
    product_id: int | None = None
    product_code_snapshot: str | None = None
    quantity: Decimal
    unit: str
    unit_price: Decimal
    discount_amount: Decimal
    tax_pct: Decimal
    line_total: Decimal
    is_project_level: bool = False
    meta_json: dict = {}


class CalculationPreviewResponse(BaseModel):
    provisional_notice: str
    currency_symbol: str
    wastage_pct: Decimal
    rooms: list[RoomSubtotalOut]
    surfaces: list[SurfaceCalculationOut]
    product_pools: list[ProductPoolSummaryOut]
    stock_warnings: list[StockWarningOut]
    total_net_area_m2: Decimal
    adhesive_kg: Decimal
    adhesive_packs: int
    grout_kg: Decimal
    grout_packs: int
    lines: list[QuotationLineOut]
    project_lines: list[QuotationLineOut]
    rooms_total: Decimal
    project_lines_total: Decimal
    subtotal_before_tax: Decimal
    total_discount: Decimal
    total_tax: Decimal
    grand_total: Decimal


class QuotationPublicOut(BaseModel):
    quote_number: str
    public_token: str
    provisional_notice: str
    showroom_name: str
    currency_symbol: str
    whatsapp_url: str
    customer_name: str | None = None
    customer_phone: str | None = None
    notes: str | None = None
    created_at: datetime
    rooms: list[dict] = []
    surfaces: list[dict]
    lines: list[QuotationLineOut]
    project_lines: list[QuotationLineOut] = []
    stock_warnings: list[StockWarningOut]
    subtotal_before_tax: Decimal
    total_discount: Decimal
    total_tax: Decimal
    grand_total: Decimal


class QuotationAdminSummaryOut(BaseModel):
    id: int
    quote_number: str
    public_token: str
    customer_name: str | None = None
    customer_phone: str | None = None
    grand_total: Decimal
    created_at: datetime


# ---------- Phase 3B: Orders & Inventory ----------


class CreateOrderFromQuotationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quotation_id: int | None = Field(default=None, gt=0)
    quote_number: str | None = Field(default=None, min_length=1, max_length=40)
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def ensure_quotation_ref(self) -> "CreateOrderFromQuotationRequest":
        if self.quotation_id is None and not self.quote_number:
            raise ValueError("Provide either quotation_id or quote_number.")
        return self


class CancelOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=300)


class OrderLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int | None = None
    line_type: str
    description: str
    product_code_snapshot: str | None = None
    boxes_required: int
    quantity: Decimal
    unit: str
    unit_price: Decimal
    discount_amount: Decimal
    tax_pct: Decimal
    line_total: Decimal
    meta_json: dict = {}


class OrderOut(BaseModel):
    id: int
    order_number: str
    quotation_id: int
    quote_number: str
    status: Literal["draft", "confirmed", "dispatched", "delivered", "cancelled"]
    customer_name: str | None = None
    customer_phone: str | None = None
    notes: str | None = None
    currency_symbol: str
    subtotal_before_tax: Decimal
    total_discount: Decimal
    total_tax: Decimal
    grand_total: Decimal
    created_at: datetime
    confirmed_at: datetime | None = None
    dispatched_at: datetime | None = None
    delivered_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancellation_reason: str | None = None
    lines: list[OrderLineOut] = []


class OrderSummaryOut(BaseModel):
    id: int
    order_number: str
    quotation_id: int
    quote_number: str
    status: Literal["draft", "confirmed", "dispatched", "delivered", "cancelled"]
    customer_name: str | None = None
    customer_phone: str | None = None
    currency_symbol: str
    total_boxes: int
    grand_total: Decimal
    created_at: datetime
    confirmed_at: datetime | None = None
    dispatched_at: datetime | None = None
    delivered_at: datetime | None = None
    cancelled_at: datetime | None = None


class InventoryMovementCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    movement_type: Literal["receipt", "adjustment"]
    quantity_boxes: int
    reason: str = Field(min_length=1, max_length=300)

    @model_validator(mode="after")
    def validate_quantity_and_reason(self) -> "InventoryMovementCreateRequest":
        if not self.reason.strip():
            raise ValueError("Reason cannot be blank.")
        if self.movement_type == "receipt" and self.quantity_boxes <= 0:
            raise ValueError("Receipt quantity_boxes must be greater than 0.")
        if self.movement_type == "adjustment" and self.quantity_boxes == 0:
            raise ValueError("Adjustment quantity_boxes cannot be 0.")
        return self


class StockMovementOut(BaseModel):
    id: int
    product_id: int
    product_code: str
    product_name: str
    order_id: int | None = None
    order_number: str | None = None
    movement_type: str
    delta_on_hand_boxes: int
    delta_reserved_boxes: int
    on_hand_after: int
    reserved_after: int
    available_after: int
    reason: str
    created_at: datetime


class InventoryProductOut(BaseModel):
    id: int
    code: str
    name: str
    brand: str
    tile_type: str
    length_mm: int
    width_mm: int
    tiles_per_box: int
    on_hand_boxes: int
    reserved_boxes: int
    available_boxes: int
    low_stock_threshold_boxes: int | None = None
    is_low_stock: bool
    is_active: bool


class OrderStatusSummaryOut(BaseModel):
    status: str
    count: int
    total_value: Decimal


class AdminDashboardOut(BaseModel):
    currency_symbol: str
    committed_order_value: Decimal
    committed_order_count: int
    draft_order_value: Decimal
    draft_order_count: int
    cancelled_order_value: Decimal
    cancelled_order_count: int
    orders_by_status: list[OrderStatusSummaryOut]
    low_stock_products: list[InventoryProductOut]
    recent_movements: list[StockMovementOut]


# ---------- Phase 4A: Room Photo Visualizer ----------


class RoomPhotoUploadOut(BaseModel):
    photo_token: str
    width_px: int
    height_px: int
    mime_type: str
    expires_at: datetime
    retention_hours: int
    approximate_notice: str = "Approximate visualization"


class ClickPointInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    label: Literal[0, 1] = 1


class SegmentSurfaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    surface_type: Literal["floor", "wall"]
    points: list[ClickPointInput] = Field(min_length=1, max_length=20)


class SegmentSurfaceResponse(BaseModel):
    photo_token: str
    surface_type: Literal["floor", "wall"]
    model_used: bool
    model_id: str
    model_version: str
    original_license: str
    onnx_export_license: str
    fallback_reason: str | None = None
    latency_ms: float
    mask_png_base64: str | None = None
    suggested_corners: list[tuple[float, float]]
    approximate_notice: str = "Approximate visualization"


class ValidateOverlayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(gt=0)
    surface_type: Literal["floor", "wall"]
    approximate_width_mm: float = Field(gt=0, le=100000)
    approximate_length_mm: float = Field(gt=0, le=100000)
    corners: list[tuple[float, float]] = Field(min_length=4, max_length=4)
    tile_orientation: Literal["lengthwise", "rotated"] = "lengthwise"


class ValidateOverlayResponse(BaseModel):
    valid: bool
    repeats_x: float
    repeats_y: float
    corners: list[tuple[float, float]]
    approximate_notice: str = "Approximate visualization"
    scaling_note: str = "Preview scale only — never used for measurements or quotations."


class PurgePhotosResponse(BaseModel):
    purged_count: int
