from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.auth import get_current_admin
from app.database import get_db
from app.models import AdminUser, Order, Product, StockMovement
from app.schemas import (
    AdminDashboardOut,
    CancelOrderRequest,
    CreateOrderFromQuotationRequest,
    InventoryMovementCreateRequest,
    InventoryProductOut,
    OrderLineOut,
    OrderOut,
    OrderStatusSummaryOut,
    OrderSummaryOut,
    StockMovementOut,
)
from app.services.orders import (
    OrderConflictError,
    OrderNotFoundError,
    OrderValidationError,
    cancel_order,
    confirm_order,
    create_order_from_quotation,
    deliver_order,
    dispatch_order,
    get_dashboard_summary,
    get_order_by_id,
    record_inventory_movement,
)

router = APIRouter(prefix="/api/admin", tags=["admin-orders-inventory"])


def _serialize_order(o: Order) -> OrderOut:
    return OrderOut(
        id=o.id,
        order_number=o.order_number,
        quotation_id=o.quotation_id,
        quote_number=o.quotation.quote_number if o.quotation else "",
        status=o.status,  # type: ignore[arg-type]
        customer_name=o.customer_name,
        customer_phone=o.customer_phone,
        notes=o.notes,
        currency_symbol=o.currency_symbol,
        subtotal_before_tax=Decimal(o.subtotal_before_tax),
        total_discount=Decimal(o.total_discount),
        total_tax=Decimal(o.total_tax),
        grand_total=Decimal(o.grand_total),
        created_at=o.created_at,
        confirmed_at=o.confirmed_at,
        dispatched_at=o.dispatched_at,
        delivered_at=o.delivered_at,
        cancelled_at=o.cancelled_at,
        cancellation_reason=o.cancellation_reason,
        lines=[OrderLineOut.model_validate(ln) for ln in o.lines],
    )


def _serialize_movement(m: StockMovement) -> StockMovementOut:
    return StockMovementOut(
        id=m.id,
        product_id=m.product_id,
        product_code=m.product.code if m.product else "",
        product_name=m.product.name if m.product else "",
        order_id=m.order_id,
        order_number=m.order.order_number if m.order else None,
        movement_type=m.movement_type,
        delta_on_hand_boxes=m.delta_on_hand_boxes,
        delta_reserved_boxes=m.delta_reserved_boxes,
        on_hand_after=m.on_hand_after,
        reserved_after=m.reserved_after,
        available_after=m.available_after,
        reason=m.reason,
        created_at=m.created_at,
    )


def _serialize_inventory_product(p: Product) -> InventoryProductOut:
    is_low = (
        p.low_stock_threshold_boxes is not None
        and p.available_boxes <= p.low_stock_threshold_boxes
    )
    return InventoryProductOut(
        id=p.id,
        code=p.code,
        name=p.name,
        brand=p.brand,
        tile_type=p.tile_type,
        length_mm=p.length_mm,
        width_mm=p.width_mm,
        tiles_per_box=p.tiles_per_box,
        on_hand_boxes=p.on_hand_boxes,
        reserved_boxes=p.reserved_boxes,
        available_boxes=p.available_boxes,
        low_stock_threshold_boxes=p.low_stock_threshold_boxes,
        is_low_stock=is_low,
        is_active=p.is_active,
    )


def _handle_domain_error(exc: Exception):
    if isinstance(exc, OrderNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, OrderValidationError):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    if isinstance(exc, OrderConflictError):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    raise exc


@router.post("/orders/from-quotation", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def admin_create_order_from_quotation(
    payload: CreateOrderFromQuotationRequest,
    db: Session = Depends(get_db),
    admin_user: AdminUser = Depends(get_current_admin),
):
    try:
        order = create_order_from_quotation(
            db,
            admin_user=admin_user,
            quotation_id=payload.quotation_id,
            quote_number=payload.quote_number,
            notes=payload.notes,
        )
        return _serialize_order(order)
    except (OrderNotFoundError, OrderValidationError, OrderConflictError) as exc:
        _handle_domain_error(exc)


@router.get("/orders", response_model=list[OrderSummaryOut])
def admin_list_orders(
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    stmt = select(Order).options(selectinload(Order.lines), selectinload(Order.quotation))
    if status_filter:
        stmt = stmt.where(Order.status == status_filter)
    if q:
        pat = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Order.order_number.ilike(pat),
                Order.customer_name.ilike(pat),
                Order.customer_phone.ilike(pat),
            )
        )
    rows = db.scalars(stmt.order_by(Order.created_at.desc(), Order.id.desc()).limit(limit)).all()
    return [
        OrderSummaryOut(
            id=o.id,
            order_number=o.order_number,
            quotation_id=o.quotation_id,
            quote_number=o.quotation.quote_number if o.quotation else "",
            status=o.status,  # type: ignore[arg-type]
            customer_name=o.customer_name,
            customer_phone=o.customer_phone,
            currency_symbol=o.currency_symbol,
            total_boxes=sum(ln.boxes_required for ln in o.lines if ln.line_type == "tile"),
            grand_total=Decimal(o.grand_total),
            created_at=o.created_at,
            confirmed_at=o.confirmed_at,
            dispatched_at=o.dispatched_at,
            delivered_at=o.delivered_at,
            cancelled_at=o.cancelled_at,
        )
        for o in rows
    ]


@router.get("/orders/{order_id}", response_model=OrderOut)
def admin_get_order(
    order_id: int,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    try:
        return _serialize_order(get_order_by_id(db, order_id))
    except OrderNotFoundError as exc:
        _handle_domain_error(exc)


@router.post("/orders/{order_id}/confirm", response_model=OrderOut)
def admin_confirm_order(
    order_id: int,
    db: Session = Depends(get_db),
    admin_user: AdminUser = Depends(get_current_admin),
):
    try:
        return _serialize_order(confirm_order(db, order_id=order_id, admin_user=admin_user))
    except (OrderNotFoundError, OrderValidationError, OrderConflictError) as exc:
        _handle_domain_error(exc)


@router.post("/orders/{order_id}/dispatch", response_model=OrderOut)
def admin_dispatch_order(
    order_id: int,
    db: Session = Depends(get_db),
    admin_user: AdminUser = Depends(get_current_admin),
):
    try:
        return _serialize_order(dispatch_order(db, order_id=order_id, admin_user=admin_user))
    except (OrderNotFoundError, OrderValidationError, OrderConflictError) as exc:
        _handle_domain_error(exc)


@router.post("/orders/{order_id}/deliver", response_model=OrderOut)
def admin_deliver_order(
    order_id: int,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    try:
        return _serialize_order(deliver_order(db, order_id=order_id))
    except (OrderNotFoundError, OrderValidationError, OrderConflictError) as exc:
        _handle_domain_error(exc)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def admin_cancel_order(
    order_id: int,
    payload: CancelOrderRequest | None = None,
    db: Session = Depends(get_db),
    admin_user: AdminUser = Depends(get_current_admin),
):
    try:
        return _serialize_order(
            cancel_order(
                db,
                order_id=order_id,
                admin_user=admin_user,
                reason=payload.reason if payload else None,
            )
        )
    except (OrderNotFoundError, OrderValidationError, OrderConflictError) as exc:
        _handle_domain_error(exc)


@router.get("/inventory", response_model=list[InventoryProductOut])
def admin_list_inventory(
    low_stock_only: bool = False,
    q: str | None = None,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    stmt = select(Product).order_by(Product.id.desc())
    if q:
        pat = f"%{q.strip()}%"
        stmt = stmt.where(or_(Product.code.ilike(pat), Product.name.ilike(pat), Product.brand.ilike(pat)))
    rows = [_serialize_inventory_product(p) for p in db.scalars(stmt).all()]
    if low_stock_only:
        rows = [r for r in rows if r.is_low_stock]
    return rows


@router.post("/inventory/{product_id}/movements", response_model=StockMovementOut, status_code=status.HTTP_201_CREATED)
def admin_create_inventory_movement(
    product_id: int,
    payload: InventoryMovementCreateRequest,
    db: Session = Depends(get_db),
    admin_user: AdminUser = Depends(get_current_admin),
):
    try:
        mv = record_inventory_movement(
            db,
            product_id=product_id,
            movement_type=payload.movement_type,
            quantity_boxes=payload.quantity_boxes,
            reason=payload.reason,
            admin_user=admin_user,
        )
        return _serialize_movement(mv)
    except (OrderNotFoundError, OrderValidationError, OrderConflictError) as exc:
        _handle_domain_error(exc)


@router.get("/inventory/movements", response_model=list[StockMovementOut])
def admin_list_inventory_movements(
    product_id: int | None = None,
    movement_type: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    stmt = select(StockMovement).options(selectinload(StockMovement.product), selectinload(StockMovement.order))
    if product_id is not None:
        stmt = stmt.where(StockMovement.product_id == product_id)
    if movement_type:
        stmt = stmt.where(StockMovement.movement_type == movement_type)
    rows = db.scalars(stmt.order_by(StockMovement.created_at.desc(), StockMovement.id.desc()).limit(limit)).all()
    return [_serialize_movement(m) for m in rows]


@router.get("/dashboard", response_model=AdminDashboardOut)
def admin_dashboard(
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    data = get_dashboard_summary(db)
    return AdminDashboardOut(
        currency_symbol=data["currency_symbol"],
        committed_order_value=data["committed_order_value"],
        committed_order_count=data["committed_order_count"],
        draft_order_value=data["draft_order_value"],
        draft_order_count=data["draft_order_count"],
        cancelled_order_value=data["cancelled_order_value"],
        cancelled_order_count=data["cancelled_order_count"],
        orders_by_status=[OrderStatusSummaryOut(**row) for row in data["orders_by_status"]],
        low_stock_products=[_serialize_inventory_product(p) for p in data["low_stock_products"]],
        recent_movements=[_serialize_movement(m) for m in data["recent_movements"]],
    )
