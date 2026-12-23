from datetime import datetime, timezone
from decimal import Decimal
import secrets
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.database import get_db
from app.models import (
    LAYOUT_ORIGINS,
    PATTERNS,
    ROOM_TYPES,
    TILE_TYPES,
    AdminSettings,
    Product,
    Quotation,
    QuotationLine,
    QuotationRoom,
    QuotationSurface,
    QuoteSequenceCounter,
    quotation_number_seq,
)
from app.rate_limit import limit_calculator_preview, limit_quotation_create
from app.schemas import (
    CalculationPreviewResponse,
    CalculatorPreviewRequest,
    ClippedTileOut,
    FilterFacetsResponse,
    OrientationComparisonOut,
    ProductListResponse,
    ProductOut,
    ProductPoolSummaryOut,
    PublicConfigResponse,
    QuotationCreateRequest,
    QuotationLineOut,
    QuotationPublicOut,
    RoomSubtotalOut,
    StockWarningOut,
    SurfaceCalculationOut,
)
from app.services.calculator import (
    PROVISIONAL_NOTICE,
    CalculationError,
    QuotationCalculationResult,
    calculate_quotation,
)
from app.services.pdf import generate_quotation_pdf

router = APIRouter(prefix="/api", tags=["public"])


def _get_admin_settings_or_503(db: Session) -> AdminSettings:
    admin_settings = db.scalar(select(AdminSettings).limit(1))
    if admin_settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Showroom rates and tax settings are not configured yet.",
        )
    return admin_settings


def _next_quote_number(db: Session, prefix: str) -> str:
    dialect = db.bind.dialect.name if db.bind is not None else "postgresql"
    if dialect == "postgresql":
        seq_val = int(db.scalar(quotation_number_seq.next_value()))
    else:
        row = db.scalar(select(QuoteSequenceCounter).where(QuoteSequenceCounter.name == "quotation_number_seq"))
        if row is None:
            row = QuoteSequenceCounter(name="quotation_number_seq", last_val=1)
            db.add(row)
            db.flush()
            seq_val = 1
        else:
            db.execute(
                text("UPDATE quote_sequence_counters SET last_val = last_val + 1 WHERE name = :name"),
                {"name": "quotation_number_seq"},
            )
            db.expire(row)
            seq_val = int(row.last_val)
    year = datetime.now(timezone.utc).year
    return f"{prefix}-{year}-{seq_val:04d}"


def build_whatsapp_url(quote_number: str, public_token: str, currency: str, grand_total: Decimal) -> str:
    cfg = get_settings()
    phone = "".join(ch for ch in cfg.whatsapp_business_number if ch.isdigit())
    public_url = f"{cfg.public_app_url.rstrip('/')}/quotations/{public_token}"
    message = (
        f"Hello! Please review provisional quotation {quote_number} "
        f"(Total: {currency}{grand_total:,.2f}). View details: {public_url}"
    )
    return f"https://wa.me/{phone}?text={quote(message)}"


def _serialize_line(l) -> QuotationLineOut:
    is_proj = getattr(l, "is_project_level", None)
    if is_proj is None:
        is_proj = l.line_type in {"adhesive", "grout", "transport"}
    return QuotationLineOut(
        line_type=l.line_type,
        description=l.description,
        product_id=l.product_id,
        product_code_snapshot=l.product_code_snapshot,
        quantity=Decimal(l.quantity),
        unit=l.unit,
        unit_price=Decimal(l.unit_price),
        discount_amount=Decimal(l.discount_amount),
        tax_pct=Decimal(l.tax_pct),
        line_total=Decimal(l.line_total),
        is_project_level=bool(is_proj),
        meta_json=l.meta_json or {},
    )


def _to_preview_response(calc: QuotationCalculationResult, settings_row: AdminSettings) -> CalculationPreviewResponse:
    return CalculationPreviewResponse(
        provisional_notice=PROVISIONAL_NOTICE,
        currency_symbol=settings_row.currency_symbol,
        wastage_pct=Decimal(settings_row.wastage_pct),
        rooms=[
            RoomSubtotalOut(
                room_index=r.room_index,
                name=r.name,
                room_type=r.room_type,
                net_area_m2=r.net_area_m2,
                tile_count_n=r.tile_count_n,
                tile_share_total=r.tile_share_total,
                labour_total=r.labour_total,
                subtotal_amount=r.subtotal_amount,
            )
            for r in calc.rooms
        ],
        surfaces=[
            SurfaceCalculationOut(
                room_index=s.room_index,
                room_name=s.room_name,
                room_type=s.room_type,
                surface_role=s.surface_role,
                unit_multiplier=s.unit_multiplier,
                parent_group_id=s.parent_group_id,
                extra_meta=s.extra_meta,
                product_id=s.product.id,
                product_code=s.product.code,
                product_name=s.product.name,
                product_colour_hex=s.product.colour_hex,
                product_finish=s.product.finish,
                surface_type=s.surface_type,
                label=s.label,
                length_mm=s.length_mm,
                width_mm=s.width_mm,
                joint_mm=s.joint_mm,
                pattern=s.pattern,
                direction=s.requested_direction,
                selected_orientation=s.selected.resolved_direction,
                layout_origin=s.layout_origin,
                grout_color=s.grout_color,
                wastage_pct=s.wastage_pct,
                tile_a_mm=s.selected.tile_a_mm,
                tile_b_mm=s.selected.tile_b_mm,
                n_length=s.selected.n_length,
                n_width=s.selected.n_width,
                tile_count_n=s.selected.tile_count_n,
                full_tiles=s.selected.full_tiles,
                cut_tiles=s.selected.cut_tiles,
                net_area_m2=s.net_area_m2,
                clipped_tile_area_mm2=s.selected.clipped_tile_area_mm2,
                net_surface_area_mm2=s.selected.net_surface_area_mm2,
                openings=s.openings,
                tiles=[
                    ClippedTileOut(
                        source_tile_id=t.source_tile_id,
                        status=t.status,
                        area_mm2=t.area_mm2,
                        rings=t.rings,
                        holes=t.holes,
                    )
                    for t in s.selected.tiles
                ],
                lengthwise_option=OrientationComparisonOut(
                    orientation="lengthwise",
                    tile_a_mm=s.lengthwise.tile_a_mm,
                    tile_b_mm=s.lengthwise.tile_b_mm,
                    n_length=s.lengthwise.n_length,
                    n_width=s.lengthwise.n_width,
                    tile_count_n=s.lengthwise.tile_count_n,
                    full_tiles=s.lengthwise.full_tiles,
                    cut_tiles=s.lengthwise.cut_tiles,
                ),
                rotated_option=OrientationComparisonOut(
                    orientation="rotated",
                    tile_a_mm=s.rotated.tile_a_mm,
                    tile_b_mm=s.rotated.tile_b_mm,
                    n_length=s.rotated.n_length,
                    n_width=s.rotated.n_width,
                    tile_count_n=s.rotated.tile_count_n,
                    full_tiles=s.rotated.full_tiles,
                    cut_tiles=s.rotated.cut_tiles,
                ),
            )
            for s in calc.surfaces
        ],
        product_pools=[
            ProductPoolSummaryOut(
                product_id=p.product.id,
                product_code=p.product.code,
                product_name=p.product.name,
                total_n=p.total_n,
                wastage_pct=p.wastage_pct,
                required_tiles=p.required_tiles,
                tiles_per_box=p.product.tiles_per_box,
                boxes_required=p.boxes_required,
                stock_boxes=p.product.stock_boxes,
                exceeds_stock=p.exceeds_stock,
                billed_area_m2=p.billed_area_m2,
                price_per_m2=Decimal(p.product.price_per_m2),
            )
            for p in calc.product_pools
        ],
        stock_warnings=[StockWarningOut(**w) for w in calc.stock_warnings],
        total_net_area_m2=calc.total_net_area_m2,
        adhesive_kg=calc.adhesive_kg,
        adhesive_packs=calc.adhesive_packs,
        grout_kg=calc.grout_kg,
        grout_packs=calc.grout_packs,
        lines=[_serialize_line(l) for l in calc.lines],
        project_lines=[_serialize_line(l) for l in calc.project_lines],
        rooms_total=calc.rooms_total,
        project_lines_total=calc.project_lines_total,
        subtotal_before_tax=calc.subtotal_before_tax,
        total_discount=calc.total_discount,
        total_tax=calc.total_tax,
        grand_total=calc.grand_total,
    )


def serialize_quotation_public(quotation: Quotation) -> QuotationPublicOut:
    snap = quotation.settings_snapshot or {}
    currency = snap.get("currency_symbol", "₹")
    showroom_name = snap.get("showroom_name", "Tile Showroom")
    all_lines = [_serialize_line(l) for l in quotation.lines]
    project_lines = [l for l in all_lines if l.is_project_level]
    rooms_list = [
        {
            "id": r.id,
            "name": r.name,
            "room_type": r.room_type,
            "sort_order": r.sort_order,
            "subtotal_amount": str(r.subtotal_amount),
        }
        for r in getattr(quotation, "rooms", [])
    ]

    return QuotationPublicOut(
        quote_number=quotation.quote_number,
        public_token=quotation.public_token,
        provisional_notice=PROVISIONAL_NOTICE,
        showroom_name=showroom_name,
        currency_symbol=currency,
        whatsapp_url=build_whatsapp_url(quotation.quote_number, quotation.public_token, currency, quotation.grand_total),
        customer_name=quotation.customer_name,
        customer_phone=quotation.customer_phone,
        notes=quotation.notes,
        created_at=quotation.created_at,
        rooms=rooms_list,
        surfaces=[
            {
                "id": s.id,
                "room_id": getattr(s, "room_id", None),
                "product_id": s.product_id,
                "surface_type": s.surface_type,
                "surface_role": getattr(s, "surface_role", None) or "standard",
                "unit_multiplier": getattr(s, "unit_multiplier", None) or 1,
                "parent_group_id": getattr(s, "parent_group_id", None),
                "extra_meta": getattr(s, "extra_meta_json", None) or {},
                "label": s.label,
                "length_mm": s.length_mm,
                "width_mm": s.width_mm,
                "joint_mm": s.joint_mm,
                "pattern": getattr(s, "pattern", None) or "straight",
                "direction": getattr(s, "direction", None) or s.orientation,
                "orientation": s.orientation,
                "layout_origin": getattr(s, "layout_origin", None) or "bottom-left",
                "grout_color": getattr(s, "grout_color", None),
                "wastage_pct_snapshot": str(s.wastage_pct_snapshot)
                if getattr(s, "wastage_pct_snapshot", None) is not None
                else snap.get("wastage_pct"),
                "openings": s.openings_json,
                "tile_count_n": s.tile_count_n,
                "full_tiles": s.full_tiles,
                "cut_tiles": s.cut_tiles,
                "net_area_m2": str(s.net_area_m2),
            }
            for s in quotation.surfaces
        ],
        lines=all_lines,
        project_lines=project_lines,
        stock_warnings=[StockWarningOut(**w) for w in (quotation.stock_warnings_json or [])],
        subtotal_before_tax=Decimal(quotation.subtotal_before_tax),
        total_discount=Decimal(quotation.total_discount),
        total_tax=Decimal(quotation.total_tax),
        grand_total=Decimal(quotation.grand_total),
    )


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/config", response_model=PublicConfigResponse)
def public_config(db: Session = Depends(get_db)):
    cfg = get_settings()
    row = db.scalar(select(AdminSettings).limit(1))
    pattern_wastages: dict[str, Decimal | None] = {}
    if row is not None:
        pattern_wastages = {
            "straight": Decimal(row.wastage_pct),
            "diagonal": Decimal(row.wastage_diagonal_pct) if row.wastage_diagonal_pct is not None else None,
            "brick": Decimal(row.wastage_brick_pct) if row.wastage_brick_pct is not None else None,
            "herringbone": Decimal(row.wastage_herringbone_pct) if row.wastage_herringbone_pct is not None else None,
            "chevron": Decimal(row.wastage_chevron_pct) if row.wastage_chevron_pct is not None else None,
        }
    return PublicConfigResponse(
        showroom_name=row.showroom_name if row else "Tile Showroom",
        currency_symbol=row.currency_symbol if row else "₹",
        whatsapp_business_number=cfg.whatsapp_business_number,
        public_app_url=cfg.public_app_url,
        rates_configured=row is not None,
        default_wastage_pct=Decimal(row.wastage_pct) if row else None,
        pattern_wastages=pattern_wastages,
        wastage_skirting_pct=Decimal(row.wastage_skirting_pct)
        if row and row.wastage_skirting_pct is not None
        else None,
        cutting_kerf_mm=row.cutting_kerf_mm if row else None,
        skirting_labour_rate_per_m=Decimal(row.skirting_labour_rate_per_m)
        if row and row.skirting_labour_rate_per_m is not None
        else None,
        staircase_labour_rate_per_m2=Decimal(row.staircase_labour_rate_per_m2)
        if row and row.staircase_labour_rate_per_m2 is not None
        else None,
        photo_retention_hours=row.photo_retention_hours if row else None,
        default_joint_mm=row.default_joint_mm if row else None,
        tile_types=list(TILE_TYPES),
        patterns=list(PATTERNS),
        layout_origins=list(LAYOUT_ORIGINS),
        room_types=list(ROOM_TYPES),
    )


@router.get("/products/filters", response_model=FilterFacetsResponse)
def product_filters(db: Session = Depends(get_db)):
    active = db.scalars(select(Product).where(Product.is_active.is_(True))).all()
    sizes = sorted({f"{p.length_mm}x{p.width_mm}" for p in active})
    finishes = sorted({p.finish for p in active})
    brands = sorted({p.brand for p in active})
    prices = [Decimal(p.price_per_m2) for p in active]
    return FilterFacetsResponse(
        tile_types=list(TILE_TYPES),
        sizes=sizes,
        finishes=finishes,
        brands=brands,
        min_price=min(prices) if prices else None,
        max_price=max(prices) if prices else None,
    )


@router.get("/products", response_model=ProductListResponse)
def list_products(
    q: str | None = None,
    tile_type: str | None = None,
    size: str | None = None,
    finish: str | None = None,
    brand: str | None = None,
    min_price: Decimal | None = Query(default=None, ge=0),
    max_price: Decimal | None = Query(default=None, ge=0),
    in_stock: bool | None = None,
    suitable_parking: bool | None = None,
    suitable_exterior: bool | None = None,
    sort: str = Query(default="newest"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=100),
    db: Session = Depends(get_db),
):
    stmt = select(Product).options(selectinload(Product.images)).where(Product.is_active.is_(True))

    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Product.code.ilike(pattern),
                Product.name.ilike(pattern),
                Product.brand.ilike(pattern),
                Product.finish.ilike(pattern),
                Product.tile_type.ilike(pattern),
            )
        )
    if tile_type:
        stmt = stmt.where(Product.tile_type == tile_type)
    if finish:
        stmt = stmt.where(Product.finish.ilike(finish.strip()))
    if brand:
        stmt = stmt.where(Product.brand.ilike(brand.strip()))
    if size and "x" in size.lower():
        parts = size.lower().split("x", 1)
        if parts[0].isdigit() and parts[1].isdigit():
            l_mm, w_mm = int(parts[0]), int(parts[1])
            stmt = stmt.where(Product.length_mm == l_mm, Product.width_mm == w_mm)
    if min_price is not None:
        stmt = stmt.where(Product.price_per_m2 >= min_price)
    if max_price is not None:
        stmt = stmt.where(Product.price_per_m2 <= max_price)
    if in_stock is True:
        stmt = stmt.where(Product.stock_boxes > 0)
    elif in_stock is False:
        stmt = stmt.where(Product.stock_boxes == 0)
    if suitable_parking is True:
        stmt = stmt.where(Product.suitable_parking.is_(True))
    if suitable_exterior is True:
        stmt = stmt.where(Product.suitable_exterior.is_(True))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    if sort == "price_asc":
        stmt = stmt.order_by(Product.price_per_m2.asc(), Product.id.asc())
    elif sort == "price_desc":
        stmt = stmt.order_by(Product.price_per_m2.desc(), Product.id.asc())
    elif sort == "name":
        stmt = stmt.order_by(Product.name.asc(), Product.id.asc())
    else:
        stmt = stmt.order_by(Product.created_at.desc(), Product.id.desc())

    items = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    return ProductListResponse(items=list(items), total=total, page=page, page_size=page_size)


@router.get("/products/{id_or_code}", response_model=ProductOut)
def get_product(id_or_code: str, db: Session = Depends(get_db)):
    stmt = select(Product).options(selectinload(Product.images)).where(Product.is_active.is_(True))
    if id_or_code.isdigit():
        stmt = stmt.where(or_(Product.id == int(id_or_code), Product.code == id_or_code))
    else:
        stmt = stmt.where(Product.code == id_or_code)
    product = db.scalar(stmt)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return product


def _load_products_map(db: Session, payload: CalculatorPreviewRequest) -> dict[int, Product]:
    product_ids: set[int] = set()
    if payload.surfaces:
        product_ids.update(s.product_id for s in payload.surfaces)
    if payload.rooms:
        for rm in payload.rooms:
            product_ids.update(s.product_id for s in rm.surfaces)
            for bf in rm.bordered_floors:
                product_ids.add(bf.product_id)
                product_ids.add(bf.border_product_id)
                if bf.corner_product_id is not None:
                    product_ids.add(bf.corner_product_id)
            for st in rm.staircases:
                product_ids.add(st.tread_product_id)
                product_ids.add(st.riser_product_id)
            for sk in rm.skirtings:
                product_ids.add(sk.product_id)

    if not product_ids:
        return {}
    products = db.scalars(
        select(Product).where(Product.id.in_(product_ids), Product.is_active.is_(True))
    ).all()
    return {p.id: p for p in products}


@router.post(
    "/calculator/preview",
    response_model=CalculationPreviewResponse,
    dependencies=[Depends(limit_calculator_preview)],
)
def preview_calculation(payload: CalculatorPreviewRequest, db: Session = Depends(get_db)):
    cfg = get_settings()
    settings_row = _get_admin_settings_or_503(db)
    products_by_id = _load_products_map(db, payload)
    try:
        calc = calculate_quotation(
            surface_inputs=payload.surfaces,
            rooms_input=payload.rooms,
            products_by_id=products_by_id,
            settings=settings_row,
            include_adhesive=payload.include_adhesive,
            include_grout=payload.include_grout,
            include_labour=payload.include_labour,
            include_transport=payload.include_transport,
            max_surface_dimension_mm=cfg.max_surface_dimension_mm,
            max_tiles_per_surface=cfg.max_tiles_per_surface,
            max_total_tiles_per_request=cfg.max_total_tiles_per_request,
        )
    except CalculationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    return _to_preview_response(calc, settings_row)


@router.post(
    "/quotations",
    response_model=QuotationPublicOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_quotation_create)],
)
def create_quotation(payload: QuotationCreateRequest, db: Session = Depends(get_db)):
    cfg = get_settings()
    settings_row = _get_admin_settings_or_503(db)
    products_by_id = _load_products_map(db, payload)
    try:
        calc = calculate_quotation(
            surface_inputs=payload.surfaces,
            rooms_input=payload.rooms,
            products_by_id=products_by_id,
            settings=settings_row,
            include_adhesive=payload.include_adhesive,
            include_grout=payload.include_grout,
            include_labour=payload.include_labour,
            include_transport=payload.include_transport,
            max_surface_dimension_mm=cfg.max_surface_dimension_mm,
            max_tiles_per_surface=cfg.max_tiles_per_surface,
            max_total_tiles_per_request=cfg.max_total_tiles_per_request,
        )
    except CalculationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    quote_number = _next_quote_number(db, settings_row.quote_prefix)
    public_token = secrets.token_urlsafe(32)

    settings_snapshot = {
        "showroom_name": settings_row.showroom_name,
        "currency_symbol": settings_row.currency_symbol,
        "quote_prefix": settings_row.quote_prefix,
        "wastage_pct": str(settings_row.wastage_pct),
        "wastage_diagonal_pct": str(settings_row.wastage_diagonal_pct) if settings_row.wastage_diagonal_pct is not None else None,
        "wastage_brick_pct": str(settings_row.wastage_brick_pct) if settings_row.wastage_brick_pct is not None else None,
        "wastage_herringbone_pct": str(settings_row.wastage_herringbone_pct) if settings_row.wastage_herringbone_pct is not None else None,
        "wastage_chevron_pct": str(settings_row.wastage_chevron_pct) if settings_row.wastage_chevron_pct is not None else None,
        "wastage_skirting_pct": str(settings_row.wastage_skirting_pct) if settings_row.wastage_skirting_pct is not None else None,
        "cutting_kerf_mm": settings_row.cutting_kerf_mm,
        "default_joint_mm": settings_row.default_joint_mm,
        "adhesive_kg_per_m2": str(settings_row.adhesive_kg_per_m2),
        "adhesive_pack_kg": str(settings_row.adhesive_pack_kg),
        "adhesive_price_per_pack": str(settings_row.adhesive_price_per_pack),
        "grout_depth_mm": settings_row.grout_depth_mm,
        "grout_density_kg_dm3": str(settings_row.grout_density_kg_dm3),
        "grout_pack_kg": str(settings_row.grout_pack_kg),
        "grout_price_per_pack": str(settings_row.grout_price_per_pack),
        "labour_rate_per_m2": str(settings_row.labour_rate_per_m2),
        "skirting_labour_rate_per_m": str(settings_row.skirting_labour_rate_per_m) if settings_row.skirting_labour_rate_per_m is not None else None,
        "staircase_labour_rate_per_m2": str(settings_row.staircase_labour_rate_per_m2) if settings_row.staircase_labour_rate_per_m2 is not None else None,
        "transport_flat_rate": str(settings_row.transport_flat_rate),
        "tile_tax_pct": str(settings_row.tile_tax_pct),
        "adhesive_tax_pct": str(settings_row.adhesive_tax_pct),
        "grout_tax_pct": str(settings_row.grout_tax_pct),
        "labour_tax_pct": str(settings_row.labour_tax_pct),
        "transport_tax_pct": str(settings_row.transport_tax_pct),
        "products": {
            str(p.id): {
                "code": p.code,
                "name": p.name,
                "brand": p.brand,
                "length_mm": p.length_mm,
                "width_mm": p.width_mm,
                "thickness_mm": str(p.thickness_mm),
                "tiles_per_box": p.tiles_per_box,
                "price_per_m2": str(p.price_per_m2),
                "stock_boxes": p.stock_boxes,
                "colour_hex": p.colour_hex,
            }
            for p in products_by_id.values()
        },
    }

    quotation = Quotation(
        quote_number=quote_number,
        public_token=public_token,
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
        notes=payload.notes,
        settings_snapshot=settings_snapshot,
        stock_warnings_json=calc.stock_warnings,
        subtotal_before_tax=calc.subtotal_before_tax,
        total_discount=calc.total_discount,
        total_tax=calc.total_tax,
        grand_total=calc.grand_total,
    )
    db.add(quotation)
    db.flush()

    room_id_by_idx: dict[int, int] = {}
    for rm in calc.rooms:
        rm_row = QuotationRoom(
            quotation_id=quotation.id,
            name=rm.name,
            room_type=rm.room_type,
            sort_order=rm.room_index,
            subtotal_amount=rm.subtotal_amount,
        )
        db.add(rm_row)
        db.flush()
        room_id_by_idx[rm.room_index] = rm_row.id

    for s in calc.surfaces:
        db.add(
            QuotationSurface(
                quotation_id=quotation.id,
                room_id=room_id_by_idx.get(s.room_index),
                product_id=s.product.id,
                surface_type=s.surface_type,
                surface_role=s.surface_role,
                unit_multiplier=s.unit_multiplier,
                parent_group_id=s.parent_group_id,
                extra_meta_json=s.extra_meta,
                label=s.label,
                length_mm=s.length_mm,
                width_mm=s.width_mm,
                joint_mm=s.joint_mm,
                pattern=s.pattern,
                direction=s.requested_direction,
                orientation=s.selected.resolved_direction,
                layout_origin=s.layout_origin,
                grout_color=s.grout_color,
                wastage_pct_snapshot=s.wastage_pct,
                openings_json=[op.model_dump() for op in s.openings],
                tile_count_n=s.selected.tile_count_n,
                full_tiles=s.selected.full_tiles,
                cut_tiles=s.selected.cut_tiles,
                net_area_m2=s.net_area_m2,
            )
        )

    for l in calc.lines:
        db.add(
            QuotationLine(
                quotation_id=quotation.id,
                product_id=l.product_id,
                line_type=l.line_type,
                description=l.description,
                product_code_snapshot=l.product_code_snapshot,
                quantity=l.quantity,
                unit=l.unit,
                unit_price=l.unit_price,
                discount_amount=l.discount_amount,
                tax_pct=l.tax_pct,
                line_total=l.line_total,
                meta_json=l.meta_json,
            )
        )

    db.commit()
    loaded = db.scalar(
        select(Quotation)
        .options(selectinload(Quotation.rooms), selectinload(Quotation.surfaces), selectinload(Quotation.lines))
        .where(Quotation.id == quotation.id)
    )
    return serialize_quotation_public(loaded)


@router.get("/quotations/{public_token}", response_model=QuotationPublicOut)
def get_public_quotation(public_token: str, db: Session = Depends(get_db)):
    quotation = db.scalar(
        select(Quotation)
        .options(selectinload(Quotation.rooms), selectinload(Quotation.surfaces), selectinload(Quotation.lines))
        .where(Quotation.public_token == public_token)
    )
    if quotation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quotation not found")
    return serialize_quotation_public(quotation)


@router.get("/quotations/{public_token}/pdf")
def get_public_quotation_pdf(public_token: str, db: Session = Depends(get_db)):
    quotation = db.scalar(
        select(Quotation)
        .options(selectinload(Quotation.rooms), selectinload(Quotation.surfaces), selectinload(Quotation.lines))
        .where(Quotation.public_token == public_token)
    )
    if quotation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quotation not found")
    pdf_bytes = generate_quotation_pdf(quotation)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{quotation.quote_number}.pdf"'},
    )
