from decimal import Decimal
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models import (
    ORDER_STATUSES,
    AdminSettings,
    AdminUser,
    Order,
    OrderLine,
    Product,
    Quotation,
    QuotationLine,
    QuoteSequenceCounter,
    StockMovement,
    utcnow,
)


class OrderNotFoundError(Exception):
    pass


class OrderValidationError(Exception):
    pass


class OrderConflictError(Exception):
    pass


def _next_order_number(db: Session, prefix: str = "ORD") -> str:
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect == "postgresql":
        seq_val = db.execute(text("SELECT nextval('order_number_seq')")).scalar_one()
    else:
        counter = db.scalar(select(QuoteSequenceCounter).where(QuoteSequenceCounter.name == "order_number_seq"))
        if counter is None:
            counter = QuoteSequenceCounter(name="order_number_seq", last_val=0)
            db.add(counter)
            db.flush()
        counter.last_val += 1
        db.flush()
        seq_val = counter.last_val
    year = utcnow().year
    return f"{prefix}-{year}-{int(seq_val):04d}"


def _extract_valid_boxes_required(line: QuotationLine) -> int:
    """Validate that a tile line in a quotation has an explicit positive integer boxes_required."""
    if line.product_id is None:
        raise OrderValidationError(
            f"Tile line '{line.description}' has no product_id; cannot convert quotation to order."
        )
    meta = line.meta_json if isinstance(line.meta_json, dict) else None
    if meta is None or "boxes_required" not in meta:
        raise OrderValidationError(
            f"Tile line '{line.description}' has no valid boxes_required in quotation snapshot; "
            "cannot assume 0 or recalculate."
        )
    boxes = meta.get("boxes_required")
    if isinstance(boxes, bool) or not isinstance(boxes, int) or boxes <= 0:
        raise OrderValidationError(
            f"Tile line '{line.description}' has invalid boxes_required ({boxes!r}); "
            "must be a positive whole number of boxes."
        )
    return boxes


def _lock_products_sorted(db: Session, product_ids: list[int]) -> dict[int, Product]:
    if not product_ids:
        return {}
    sorted_ids = sorted(set(product_ids))
    rows = db.scalars(
        select(Product)
        .where(Product.id.in_(sorted_ids))
        .order_by(Product.id.asc())
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    for p in rows:
        db.refresh(p)
    return {p.id: p for p in rows}


def _pooled_boxes_for_order(order: Order) -> dict[int, int]:
    """Sum boxes per product across order tile lines; lines are already pooled per quotation."""
    boxes_by_product: dict[int, int] = {}
    for ln in order.lines:
        if ln.line_type != "tile":
            continue
        if ln.product_id is None or ln.boxes_required <= 0:
            raise OrderValidationError(
                f"Order line '{ln.description}' lacks valid product_id/boxes_required ({ln.boxes_required})."
            )
        boxes_by_product[ln.product_id] = boxes_by_product.get(ln.product_id, 0) + int(ln.boxes_required)
    return boxes_by_product


def _append_movement(
    db: Session,
    *,
    product: Product,
    movement_type: str,
    delta_on_hand: int,
    delta_reserved: int,
    reason: str,
    order_id: int | None = None,
    admin_user_id: int | None = None,
) -> StockMovement:
    mv = StockMovement(
        product_id=product.id,
        order_id=order_id,
        admin_user_id=admin_user_id,
        movement_type=movement_type,
        delta_on_hand_boxes=delta_on_hand,
        delta_reserved_boxes=delta_reserved,
        on_hand_after=product.on_hand_boxes,
        reserved_after=product.reserved_boxes,
        available_after=product.available_boxes,
        reason=reason,
    )
    db.add(mv)
    return mv


def record_opening_balance_if_positive(
    db: Session,
    product: Product,
    *,
    admin_user_id: int | None = None,
) -> StockMovement | None:
    if product.on_hand_boxes <= 0:
        return None
    product.stock_boxes = product.available_boxes
    return _append_movement(
        db,
        product=product,
        movement_type="receipt",
        delta_on_hand=product.on_hand_boxes,
        delta_reserved=0,
        reason="opening balance",
        admin_user_id=admin_user_id,
    )


def create_order_from_quotation(
    db: Session,
    *,
    admin_user: AdminUser,
    quotation_id: int | None = None,
    quote_number: str | None = None,
    notes: str | None = None,
) -> Order:
    q_stmt = select(Quotation).options(selectinload(Quotation.lines))
    if quotation_id is not None:
        q_stmt = q_stmt.where(Quotation.id == quotation_id)
    else:
        q_stmt = q_stmt.where(Quotation.quote_number == quote_number)

    quotation = db.scalar(q_stmt.with_for_update())
    if quotation is None:
        raise OrderNotFoundError("Quotation not found")

    if not quotation.lines:
        raise OrderValidationError("Quotation has no lines to convert into an order.")

    # Reject missing/invalid boxes_required up front before creating the order
    parsed_lines: list[tuple[QuotationLine, int]] = []
    for ql in quotation.lines:
        boxes = _extract_valid_boxes_required(ql) if ql.line_type == "tile" else 0
        parsed_lines.append((ql, boxes))

    # Enforce at most one active (non-cancelled) order per quotation
    existing_active = db.scalar(
        select(Order.id).where(Order.quotation_id == quotation.id, Order.status != "cancelled")
    )
    if existing_active is not None:
        raise OrderConflictError(f"Quotation {quotation.quote_number} already has an active order.")

    snap = quotation.settings_snapshot if isinstance(quotation.settings_snapshot, dict) else {}
    currency_symbol = str(snap.get("currency_symbol") or "₹")

    order = Order(
        order_number=_next_order_number(db),
        quotation_id=quotation.id,
        status="draft",
        customer_name=quotation.customer_name,
        customer_phone=quotation.customer_phone,
        notes=notes.strip() if notes and notes.strip() else quotation.notes,
        currency_symbol=currency_symbol,
        subtotal_before_tax=Decimal(quotation.subtotal_before_tax),
        total_discount=Decimal(quotation.total_discount),
        total_tax=Decimal(quotation.total_tax),
        grand_total=Decimal(quotation.grand_total),
        created_by_admin_id=admin_user.id,
    )
    db.add(order)
    db.flush()

    for ql, boxes in parsed_lines:
        db.add(
            OrderLine(
                order_id=order.id,
                product_id=ql.product_id,
                line_type=ql.line_type,
                description=ql.description,
                product_code_snapshot=ql.product_code_snapshot,
                boxes_required=boxes,
                quantity=Decimal(ql.quantity),
                unit=ql.unit,
                unit_price=Decimal(ql.unit_price),
                discount_amount=Decimal(ql.discount_amount),
                tax_pct=Decimal(ql.tax_pct),
                line_total=Decimal(ql.line_total),
                meta_json=dict(ql.meta_json or {}),
            )
        )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise OrderConflictError(f"Quotation {quotation.quote_number} already has an active order.") from exc

    return get_order_by_id(db, order.id)


def get_order_by_id(db: Session, order_id: int) -> Order:
    order = db.scalar(
        select(Order)
        .options(selectinload(Order.lines), selectinload(Order.quotation))
        .where(Order.id == order_id)
    )
    if order is None:
        raise OrderNotFoundError("Order not found")
    return order


def _lock_order_fresh(db: Session, order_id: int) -> Order:
    """Lock the Order row FOR UPDATE and re-read its committed status before acting."""
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order is None:
        raise OrderNotFoundError("Order not found")
    db.refresh(order)
    db.refresh(order, ["lines", "quotation"])
    return order


def confirm_order(db: Session, *, order_id: int, admin_user: AdminUser) -> Order:
    order = _lock_order_fresh(db, order_id)
    if order.status == "confirmed":
        return order
    if order.status != "draft":
        raise OrderConflictError(f"Cannot confirm order in '{order.status}' status.")

    boxes_map = _pooled_boxes_for_order(order)
    if not boxes_map:
        raise OrderValidationError("Order has no tile lines to reserve.")

    products_map = _lock_products_sorted(db, list(boxes_map.keys()))

    shortages: list[str] = []
    for pid in sorted(boxes_map):
        needed = boxes_map[pid]
        prod = products_map.get(pid)
        if prod is None:
            shortages.append(f"Product ID {pid} missing")
            continue
        if prod.available_boxes < needed:
            shortages.append(
                f"{prod.code}: need {needed} boxes, available {prod.available_boxes} boxes "
                f"(on hand {prod.on_hand_boxes}, reserved {prod.reserved_boxes})"
            )

    if shortages:
        db.rollback()
        raise OrderConflictError("Insufficient available stock to confirm order: " + "; ".join(shortages))

    for pid in sorted(boxes_map):
        needed = boxes_map[pid]
        prod = products_map[pid]
        prod.reserved_boxes += needed
        prod.stock_boxes = prod.available_boxes
        _append_movement(
            db,
            product=prod,
            movement_type="reserve",
            delta_on_hand=0,
            delta_reserved=needed,
            reason=f"Reserved for order {order.order_number}",
            order_id=order.id,
            admin_user_id=admin_user.id,
        )

    order.status = "confirmed"
    order.confirmed_at = utcnow()
    db.commit()
    return get_order_by_id(db, order.id)


def dispatch_order(db: Session, *, order_id: int, admin_user: AdminUser) -> Order:
    order = _lock_order_fresh(db, order_id)
    if order.status == "dispatched":
        return order
    if order.status != "confirmed":
        raise OrderConflictError(f"Cannot dispatch order in '{order.status}' status; must be confirmed first.")

    boxes_map = _pooled_boxes_for_order(order)
    products_map = _lock_products_sorted(db, list(boxes_map.keys()))

    for pid in sorted(boxes_map):
        needed = boxes_map[pid]
        prod = products_map.get(pid)
        if prod is None or prod.reserved_boxes < needed or prod.on_hand_boxes < needed:
            db.rollback()
            raise OrderConflictError(f"Reserved/on-hand stock inconsistency for product {pid} on dispatch.")

    for pid in sorted(boxes_map):
        needed = boxes_map[pid]
        prod = products_map[pid]
        prod.on_hand_boxes -= needed
        prod.reserved_boxes -= needed
        prod.stock_boxes = prod.available_boxes
        _append_movement(
            db,
            product=prod,
            movement_type="dispatch",
            delta_on_hand=-needed,
            delta_reserved=-needed,
            reason=f"Dispatched order {order.order_number}",
            order_id=order.id,
            admin_user_id=admin_user.id,
        )

    order.status = "dispatched"
    order.dispatched_at = utcnow()
    db.commit()
    return get_order_by_id(db, order.id)


def deliver_order(db: Session, *, order_id: int) -> Order:
    order = _lock_order_fresh(db, order_id)
    if order.status == "delivered":
        return order
    if order.status != "dispatched":
        raise OrderConflictError(f"Cannot mark delivered in '{order.status}' status; must be dispatched first.")

    order.status = "delivered"
    order.delivered_at = utcnow()
    db.commit()
    return get_order_by_id(db, order.id)


def cancel_order(
    db: Session,
    *,
    order_id: int,
    admin_user: AdminUser,
    reason: str | None = None,
) -> Order:
    order = _lock_order_fresh(db, order_id)
    if order.status == "cancelled":
        return order
    if order.status in ("dispatched", "delivered"):
        raise OrderConflictError(f"Cannot cancel order in '{order.status}' status after dispatch.")

    if order.status == "confirmed":
        boxes_map = _pooled_boxes_for_order(order)
        products_map = _lock_products_sorted(db, list(boxes_map.keys()))
        for pid in sorted(boxes_map):
            needed = boxes_map[pid]
            prod = products_map[pid]
            prod.reserved_boxes = max(0, prod.reserved_boxes - needed)
            prod.stock_boxes = prod.available_boxes
            _append_movement(
                db,
                product=prod,
                movement_type="release",
                delta_on_hand=0,
                delta_reserved=-needed,
                reason=(
                    f"Released from cancelled order {order.order_number}: {reason.strip()}"
                    if reason and reason.strip()
                    else f"Released from cancelled order {order.order_number}"
                ),
                order_id=order.id,
                admin_user_id=admin_user.id,
            )

    order.status = "cancelled"
    order.cancelled_at = utcnow()
    order.cancellation_reason = reason.strip() if reason and reason.strip() else None
    db.commit()
    return get_order_by_id(db, order.id)


def record_inventory_movement(
    db: Session,
    *,
    product_id: int,
    movement_type: str,
    quantity_boxes: int,
    reason: str,
    admin_user: AdminUser,
) -> StockMovement:
    products_map = _lock_products_sorted(db, [product_id])
    prod = products_map.get(product_id)
    if prod is None:
        raise OrderNotFoundError("Product not found")

    if movement_type == "receipt":
        if quantity_boxes <= 0:
            raise OrderValidationError("Receipt quantity_boxes must be > 0.")
        delta = quantity_boxes
    elif movement_type == "adjustment":
        if quantity_boxes == 0:
            raise OrderValidationError("Adjustment quantity_boxes cannot be 0.")
        delta = quantity_boxes
    else:
        raise OrderValidationError(f"Unsupported manual movement_type '{movement_type}'.")

    new_on_hand = prod.on_hand_boxes + delta
    if new_on_hand < 0:
        db.rollback()
        raise OrderConflictError(
            f"Stock cannot go negative (on hand {prod.on_hand_boxes}, requested delta {delta})."
        )
    if new_on_hand < prod.reserved_boxes:
        db.rollback()
        raise OrderConflictError(
            f"On hand ({new_on_hand}) cannot drop below reserved boxes ({prod.reserved_boxes})."
        )

    prod.on_hand_boxes = new_on_hand
    prod.stock_boxes = prod.available_boxes
    mv = _append_movement(
        db,
        product=prod,
        movement_type=movement_type,
        delta_on_hand=delta,
        delta_reserved=0,
        reason=reason.strip(),
        admin_user_id=admin_user.id,
    )
    db.commit()
    db.refresh(mv)
    return db.scalar(
        select(StockMovement)
        .options(selectinload(StockMovement.product), selectinload(StockMovement.order))
        .where(StockMovement.id == mv.id)
    )


def get_dashboard_summary(db: Session) -> dict:
    cfg_settings = db.scalar(select(AdminSettings).limit(1))
    currency_symbol = cfg_settings.currency_symbol if cfg_settings else "₹"

    orders = db.scalars(select(Order)).all()
    counts: dict[str, int] = {st: 0 for st in ORDER_STATUSES}
    totals: dict[str, Decimal] = {st: Decimal("0.00") for st in ORDER_STATUSES}

    for o in orders:
        counts[o.status] = counts.get(o.status, 0) + 1
        totals[o.status] = totals.get(o.status, Decimal("0.00")) + Decimal(o.grand_total)

    committed_statuses = ("confirmed", "dispatched", "delivered")
    committed_order_value = sum((totals[s] for s in committed_statuses), Decimal("0.00"))
    committed_order_count = sum(counts[s] for s in committed_statuses)

    all_products = db.scalars(
        select(Product).where(Product.is_active.is_(True)).order_by(Product.id.asc())
    ).all()
    low_stock_products = [
        p
        for p in all_products
        if p.low_stock_threshold_boxes is not None and p.available_boxes <= p.low_stock_threshold_boxes
    ]

    recent_movements = db.scalars(
        select(StockMovement)
        .options(selectinload(StockMovement.product), selectinload(StockMovement.order))
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .limit(25)
    ).all()

    return {
        "currency_symbol": currency_symbol,
        "committed_order_value": committed_order_value,
        "committed_order_count": committed_order_count,
        "draft_order_value": totals["draft"],
        "draft_order_count": counts["draft"],
        "cancelled_order_value": totals["cancelled"],
        "cancelled_order_count": counts["cancelled"],
        "orders_by_status": [
            {"status": st, "count": counts[st], "total_value": totals[st]}
            for st in ORDER_STATUSES
        ],
        "low_stock_products": low_stock_products,
        "recent_movements": recent_movements,
    }
