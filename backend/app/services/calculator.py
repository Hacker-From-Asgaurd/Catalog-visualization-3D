from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from typing import Literal

from app.models import AdminSettings, Product
from app.schemas import OpeningInput, SurfaceInput

PROVISIONAL_NOTICE = "Provisional, subject to site measurement and stock confirmation"


class CalculationError(ValueError):
    """Raised when geometry or configuration inputs are invalid."""


def ceil_div(numerator: int, denominator: int) -> int:
    if denominator <= 0:
        raise CalculationError("Denominator must be positive")
    if numerator <= 0:
        return 0
    return (numerator + denominator - 1) // denominator


def ceil_decimal(value: Decimal) -> int:
    if value <= Decimal("0"):
        return 0
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def round_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def round_area(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class OrientationMetrics:
    orientation: Literal["lengthwise", "rotated"]
    tile_a_mm: int
    tile_b_mm: int
    n_length: int
    n_width: int
    tile_count_n: int
    full_tiles: int
    cut_tiles: int


@dataclass(frozen=True)
class SurfaceResult:
    product: Product
    surface_type: Literal["floor", "wall"]
    label: str
    length_mm: int
    width_mm: int
    joint_mm: int
    selected: OrientationMetrics
    lengthwise: OrientationMetrics
    rotated: OrientationMetrics
    openings: list[OpeningInput]
    net_area_m2_exact: Decimal
    net_area_m2: Decimal


@dataclass(frozen=True)
class ProductPoolResult:
    product: Product
    total_n: int
    wastage_pct: Decimal
    required_tiles: int
    boxes_required: int
    exceeds_stock: bool
    billed_area_m2: Decimal


@dataclass(frozen=True)
class LineItemResult:
    line_type: str
    description: str
    product_id: int | None
    product_code_snapshot: str | None
    quantity: Decimal
    unit: str
    unit_price: Decimal
    discount_amount: Decimal
    tax_pct: Decimal
    line_total: Decimal
    meta_json: dict


@dataclass(frozen=True)
class QuotationCalculationResult:
    surfaces: list[SurfaceResult]
    product_pools: list[ProductPoolResult]
    stock_warnings: list[dict]
    total_net_area_m2: Decimal
    adhesive_kg: Decimal
    adhesive_packs: int
    grout_kg: Decimal
    grout_packs: int
    lines: list[LineItemResult]
    subtotal_before_tax: Decimal
    total_discount: Decimal
    total_tax: Decimal
    grand_total: Decimal


def validate_openings(length_mm: int, width_mm: int, openings: list[OpeningInput]) -> None:
    """Reject openings that extend outside the surface or overlap each other with area > 0."""
    boxes: list[tuple[int, int, int, int]] = []
    for idx, op in enumerate(openings):
        x0 = op.offset_left_mm
        y0 = op.offset_bottom_mm
        x1 = x0 + op.width_mm
        y1 = y0 + op.height_mm

        if x0 < 0 or y0 < 0 or x1 > length_mm or y1 > width_mm:
            raise CalculationError(
                f"Opening #{idx + 1} ({x0}..{x1} x {y0}..{y1} mm) extends outside surface ({length_mm}x{width_mm} mm)"
            )

        for prev_idx, (px0, py0, px1, py1) in enumerate(boxes):
            overlap_x = min(x1, px1) - max(x0, px0)
            overlap_y = min(y1, py1) - max(y0, py0)
            if overlap_x > 0 and overlap_y > 0:
                raise CalculationError(f"Opening #{idx + 1} overlaps opening #{prev_idx + 1}")

        boxes.append((x0, y0, x1, y1))


def evaluate_orientation(
    length_mm: int,
    width_mm: int,
    joint_mm: int,
    tile_a_mm: int,
    tile_b_mm: int,
    orientation: Literal["lengthwise", "rotated"],
    openings: list[OpeningInput],
) -> OrientationMetrics:
    step_a = tile_a_mm + joint_mm
    step_b = tile_b_mm + joint_mm
    n_length = ceil_div(length_mm + joint_mm, step_a)
    n_width = ceil_div(width_mm + joint_mm, step_b)

    if not openings:
        tile_count_n = n_length * n_width
        full_tiles = ((length_mm + joint_mm) // step_a) * ((width_mm + joint_mm) // step_b)
        cut_tiles = tile_count_n - full_tiles
        return OrientationMetrics(
            orientation=orientation,
            tile_a_mm=tile_a_mm,
            tile_b_mm=tile_b_mm,
            n_length=n_length,
            n_width=n_width,
            tile_count_n=tile_count_n,
            full_tiles=full_tiles,
            cut_tiles=cut_tiles,
        )

    opening_boxes = [
        (op.offset_left_mm, op.offset_bottom_mm, op.offset_left_mm + op.width_mm, op.offset_bottom_mm + op.height_mm)
        for op in openings
    ]

    kept = 0
    full = 0
    for i in range(n_length):
        tx0 = i * step_a
        tx1 = tx0 + tile_a_mm
        cx0 = tx0
        cx1 = min(tx1, length_mm)
        for j in range(n_width):
            ty0 = j * step_b
            ty1 = ty0 + tile_b_mm
            cy0 = ty0
            cy1 = min(ty1, width_mm)

            # Remove only tiles lying entirely inside an opening.
            inside_opening = any(
                cx0 >= ox0 and cx1 <= ox1 and cy0 >= oy0 and cy1 <= oy1
                for ox0, oy0, ox1, oy1 in opening_boxes
            )
            if inside_opening:
                continue

            kept += 1
            fits_wall = (tx1 <= length_mm) and (ty1 <= width_mm)
            if not fits_wall:
                continue

            # A tile is cut by an opening only if the overlap area is above zero.
            cut_by_opening = any(
                (min(cx1, ox1) - max(cx0, ox0)) > 0 and (min(cy1, oy1) - max(cy0, oy0)) > 0
                for ox0, oy0, ox1, oy1 in opening_boxes
            )
            if not cut_by_opening:
                full += 1

    return OrientationMetrics(
        orientation=orientation,
        tile_a_mm=tile_a_mm,
        tile_b_mm=tile_b_mm,
        n_length=n_length,
        n_width=n_width,
        tile_count_n=kept,
        full_tiles=full,
        cut_tiles=kept - full,
    )


def calculate_surface(surface: SurfaceInput, product: Product, default_joint_mm: int) -> SurfaceResult:
    joint_mm = default_joint_mm if surface.joint_mm is None else surface.joint_mm
    validate_openings(surface.length_mm, surface.width_mm, surface.openings)

    lengthwise = evaluate_orientation(
        length_mm=surface.length_mm,
        width_mm=surface.width_mm,
        joint_mm=joint_mm,
        tile_a_mm=product.length_mm,
        tile_b_mm=product.width_mm,
        orientation="lengthwise",
        openings=surface.openings,
    )
    rotated = evaluate_orientation(
        length_mm=surface.length_mm,
        width_mm=surface.width_mm,
        joint_mm=joint_mm,
        tile_a_mm=product.width_mm,
        tile_b_mm=product.length_mm,
        orientation="rotated",
        openings=surface.openings,
    )

    if surface.orientation == "lengthwise":
        selected = lengthwise
    elif surface.orientation == "rotated":
        selected = rotated
    else:
        # Auto orientation picks the fewest tiles N per surface; on a tie, use lengthwise.
        selected = rotated if rotated.tile_count_n < lengthwise.tile_count_n else lengthwise

    opening_area_mm2 = sum(op.width_mm * op.height_mm for op in surface.openings)
    net_area_mm2 = surface.length_mm * surface.width_mm - opening_area_mm2
    net_area_exact = Decimal(net_area_mm2) / Decimal(1_000_000)

    return SurfaceResult(
        product=product,
        surface_type=surface.surface_type,
        label=surface.label,
        length_mm=surface.length_mm,
        width_mm=surface.width_mm,
        joint_mm=joint_mm,
        selected=selected,
        lengthwise=lengthwise,
        rotated=rotated,
        openings=surface.openings,
        net_area_m2_exact=net_area_exact,
        net_area_m2=round_area(net_area_exact),
    )


def calculate_quotation(
    surface_inputs: list[SurfaceInput],
    products_by_id: dict[int, Product],
    settings: AdminSettings,
    include_adhesive: bool,
    include_grout: bool,
    include_labour: bool,
    include_transport: bool,
) -> QuotationCalculationResult:
    surface_results: list[SurfaceResult] = []
    surfaces_by_product: dict[int, list[SurfaceResult]] = {}

    for s_in in surface_inputs:
        product = products_by_id.get(s_in.product_id)
        if product is None or not product.is_active:
            raise CalculationError(f"Product {s_in.product_id} not found or inactive")
        s_res = calculate_surface(s_in, product, settings.default_joint_mm)
        surface_results.append(s_res)
        surfaces_by_product.setdefault(product.id, []).append(s_res)

    wastage_pct = Decimal(settings.wastage_pct)
    product_pools: list[ProductPoolResult] = []
    stock_warnings: list[dict] = []
    lines: list[LineItemResult] = []

    # Pool tile count, wastage and box rounding per product across surfaces.
    for product_id, p_surfaces in surfaces_by_product.items():
        product = p_surfaces[0].product
        total_n = sum(s.selected.tile_count_n for s in p_surfaces)
        required_exact = Decimal(total_n) * (Decimal("1") + wastage_pct / Decimal("100"))
        required_tiles = ceil_decimal(required_exact)
        boxes_required = ceil_div(required_tiles, product.tiles_per_box) if required_tiles > 0 else 0
        exceeds_stock = boxes_required > product.stock_boxes

        billed_area_m2 = (
            Decimal(boxes_required * product.tiles_per_box * product.length_mm * product.width_mm)
            / Decimal(1_000_000)
        )
        billed_area_m2_rounded = round_area(billed_area_m2)

        pool = ProductPoolResult(
            product=product,
            total_n=total_n,
            wastage_pct=wastage_pct,
            required_tiles=required_tiles,
            boxes_required=boxes_required,
            exceeds_stock=exceeds_stock,
            billed_area_m2=billed_area_m2_rounded,
        )
        product_pools.append(pool)

        if exceeds_stock:
            shortfall = boxes_required - product.stock_boxes
            stock_warnings.append(
                {
                    "product_id": product.id,
                    "product_code": product.code,
                    "product_name": product.name,
                    "boxes_required": boxes_required,
                    "stock_boxes": product.stock_boxes,
                    "shortfall_boxes": shortfall,
                    "message": (
                        f"Low stock for {product.code}: {boxes_required} boxes required, "
                        f"only {product.stock_boxes} in stock (shortfall: {shortfall} boxes)."
                    ),
                }
            )

        price_per_m2 = Decimal(product.price_per_m2)
        tax_pct = Decimal(settings.tile_tax_pct)
        raw_amount = billed_area_m2 * price_per_m2
        line_total = round_money(raw_amount * (Decimal("1") + tax_pct / Decimal("100")))
        surface_labels = ", ".join(s.label for s in p_surfaces)

        lines.append(
            LineItemResult(
                line_type="tile",
                description=(
                    f"{product.name} ({product.code}) — {product.length_mm}x{product.width_mm} mm "
                    f"[{boxes_required} boxes, {total_n} tiles + {wastage_pct}% wastage = {required_tiles} tiles; "
                    f"Surfaces: {surface_labels}]"
                ),
                product_id=product.id,
                product_code_snapshot=product.code,
                quantity=billed_area_m2_rounded,
                unit="m²",
                unit_price=round_money(price_per_m2),
                discount_amount=Decimal("0.00"),
                tax_pct=tax_pct,
                line_total=line_total,
                meta_json={
                    "total_n": total_n,
                    "wastage_pct": str(wastage_pct),
                    "required_tiles": required_tiles,
                    "tiles_per_box": product.tiles_per_box,
                    "boxes_required": boxes_required,
                    "stock_boxes_snapshot": product.stock_boxes,
                    "exceeds_stock": exceeds_stock,
                    "billed_area_m2": str(billed_area_m2_rounded),
                },
            )
        )

    # Sum adhesive and grout kg across all surfaces, then round up to packs once.
    total_net_area_exact = sum((s.net_area_m2_exact for s in surface_results), Decimal("0"))
    total_net_area_rounded = round_area(total_net_area_exact)

    adhesive_kg_exact = sum(
        (s.net_area_m2_exact * Decimal(settings.adhesive_kg_per_m2) for s in surface_results),
        Decimal("0"),
    )
    adhesive_pack_kg = Decimal(settings.adhesive_pack_kg)
    adhesive_packs = ceil_decimal(adhesive_kg_exact / adhesive_pack_kg) if adhesive_kg_exact > 0 else 0

    grout_depth = Decimal(settings.grout_depth_mm)
    grout_density = Decimal(settings.grout_density_kg_dm3)
    grout_kg_exact = Decimal("0")
    for s in surface_results:
        a = Decimal(s.selected.tile_a_mm)
        b = Decimal(s.selected.tile_b_mm)
        g = Decimal(s.joint_mm)
        if g > 0 and s.net_area_m2_exact > 0:
            surface_grout = s.net_area_m2_exact * ((a + b) / (a * b)) * g * grout_depth * grout_density
            grout_kg_exact += surface_grout

    grout_pack_kg = Decimal(settings.grout_pack_kg)
    grout_packs = ceil_decimal(grout_kg_exact / grout_pack_kg) if grout_kg_exact > 0 else 0

    if include_adhesive and adhesive_packs > 0:
        unit_price = Decimal(settings.adhesive_price_per_pack)
        tax_pct = Decimal(settings.adhesive_tax_pct)
        raw_amount = Decimal(adhesive_packs) * unit_price
        line_total = round_money(raw_amount * (Decimal("1") + tax_pct / Decimal("100")))
        lines.append(
            LineItemResult(
                line_type="adhesive",
                description=(
                    f"Tile Adhesive ({adhesive_pack_kg} kg pack; "
                    f"est. {adhesive_kg_exact.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)} kg across {total_net_area_rounded} m²)"
                ),
                product_id=None,
                product_code_snapshot=None,
                quantity=Decimal(adhesive_packs),
                unit="packs",
                unit_price=round_money(unit_price),
                discount_amount=Decimal("0.00"),
                tax_pct=tax_pct,
                line_total=line_total,
                meta_json={
                    "kg_required": str(adhesive_kg_exact.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)),
                    "pack_kg": str(adhesive_pack_kg),
                    "packs": adhesive_packs,
                },
            )
        )

    if include_grout and grout_packs > 0:
        unit_price = Decimal(settings.grout_price_per_pack)
        tax_pct = Decimal(settings.grout_tax_pct)
        raw_amount = Decimal(grout_packs) * unit_price
        line_total = round_money(raw_amount * (Decimal("1") + tax_pct / Decimal("100")))
        lines.append(
            LineItemResult(
                line_type="grout",
                description=(
                    f"Tile Grout ({grout_pack_kg} kg pack; "
                    f"est. {grout_kg_exact.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)} kg)"
                ),
                product_id=None,
                product_code_snapshot=None,
                quantity=Decimal(grout_packs),
                unit="packs",
                unit_price=round_money(unit_price),
                discount_amount=Decimal("0.00"),
                tax_pct=tax_pct,
                line_total=line_total,
                meta_json={
                    "kg_required": str(grout_kg_exact.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)),
                    "pack_kg": str(grout_pack_kg),
                    "packs": grout_packs,
                },
            )
        )

    if include_labour and total_net_area_exact > 0:
        rate = Decimal(settings.labour_rate_per_m2)
        tax_pct = Decimal(settings.labour_tax_pct)
        raw_amount = total_net_area_exact * rate
        line_total = round_money(raw_amount * (Decimal("1") + tax_pct / Decimal("100")))
        lines.append(
            LineItemResult(
                line_type="labour",
                description=f"Tile Laying Labour ({total_net_area_rounded} m² net tiled area)",
                product_id=None,
                product_code_snapshot=None,
                quantity=total_net_area_rounded,
                unit="m²",
                unit_price=round_money(rate),
                discount_amount=Decimal("0.00"),
                tax_pct=tax_pct,
                line_total=line_total,
                meta_json={"net_area_m2": str(total_net_area_rounded)},
            )
        )

    if include_transport:
        flat_rate = Decimal(settings.transport_flat_rate)
        tax_pct = Decimal(settings.transport_tax_pct)
        line_total = round_money(flat_rate * (Decimal("1") + tax_pct / Decimal("100")))
        lines.append(
            LineItemResult(
                line_type="transport",
                description="Transport & Delivery (flat rate)",
                product_id=None,
                product_code_snapshot=None,
                quantity=Decimal("1"),
                unit="trip",
                unit_price=round_money(flat_rate),
                discount_amount=Decimal("0.00"),
                tax_pct=tax_pct,
                line_total=line_total,
                meta_json={},
            )
        )

    subtotal_before_tax = sum((round_money(line.quantity * line.unit_price) for line in lines), Decimal("0.00"))
    total_discount = sum((line.discount_amount for line in lines), Decimal("0.00"))
    grand_total = sum((line.line_total for line in lines), Decimal("0.00"))
    total_tax = grand_total - (subtotal_before_tax - total_discount)

    return QuotationCalculationResult(
        surfaces=surface_results,
        product_pools=product_pools,
        stock_warnings=stock_warnings,
        total_net_area_m2=total_net_area_rounded,
        adhesive_kg=adhesive_kg_exact.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        adhesive_packs=adhesive_packs,
        grout_kg=grout_kg_exact.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        grout_packs=grout_packs,
        lines=lines,
        subtotal_before_tax=subtotal_before_tax,
        total_discount=total_discount,
        total_tax=total_tax,
        grand_total=grand_total,
    )
