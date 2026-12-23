from dataclasses import dataclass, field
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from shapely.affinity import translate as shapely_translate

from app.models import AdminSettings, Product
from app.schemas import (
    BorderedFloorInput,
    OpeningInput,
    RoomInput,
    SkirtingInput,
    SkirtingWallSegmentInput,
    StaircaseInput,
    SurfaceInput,
)
from app.services.geometry import (
    ClippedTilePolygon,
    DirectionType,
    GeometryLimitError,
    LayoutOriginType,
    PatternType,
    SurfaceGeometryResult,
    compute_surface_geometry,
)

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


def get_pattern_wastage_pct(settings: AdminSettings, pattern: PatternType) -> Decimal:
    mapping = {
        "straight": settings.wastage_pct,
        "diagonal": settings.wastage_diagonal_pct,
        "brick": settings.wastage_brick_pct,
        "herringbone": settings.wastage_herringbone_pct,
        "chevron": settings.wastage_chevron_pct,
    }
    raw = mapping.get(pattern)
    if raw is None:
        raise CalculationError(
            f"Wastage % for pattern '{pattern}' is not configured in Admin Settings."
        )
    return Decimal(raw)


def _check_product_suitability(product: Product, room_type: str) -> None:
    if room_type == "parking" and not product.suitable_parking:
        raise CalculationError(f"Product {product.code} is not marked suitable for parking areas.")
    if room_type == "exterior_elevation" and not product.suitable_exterior:
        raise CalculationError(f"Product {product.code} is not marked suitable for exterior elevation.")


def largest_remainder_allocate(total_amount: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Split total_amount across items proportional to weights using largest-remainder rounding to 0.01."""
    if not weights:
        return []
    total_cents = int((round_money(total_amount) * Decimal("100")).to_integral_value(rounding=ROUND_HALF_UP))
    total_weight = sum(weights, Decimal("0"))
    if total_cents == 0 or total_weight <= Decimal("0"):
        return [Decimal("0.00") for _ in weights]

    exact_shares = [(Decimal(total_cents) * w) / total_weight for w in weights]
    floored = [int(x) for x in exact_shares]
    remainders = [exact_shares[i] - Decimal(floored[i]) for i in range(len(weights))]
    diff = total_cents - sum(floored)

    order = sorted(range(len(weights)), key=lambda i: (-remainders[i], i))
    for k in range(diff):
        floored[order[k]] += 1

    return [(Decimal(c) / Decimal("100")).quantize(Decimal("0.01")) for c in floored]


@dataclass(frozen=True)
class SurfaceResult:
    room_index: int
    room_name: str
    room_type: str
    surface_role: str
    unit_multiplier: int
    parent_group_id: str | None
    extra_meta: dict
    product: Product
    surface_type: str
    label: str
    length_mm: int
    width_mm: int
    joint_mm: int
    pattern: PatternType
    requested_direction: DirectionType
    layout_origin: LayoutOriginType
    grout_color: str
    wastage_pct: Decimal
    selected: SurfaceGeometryResult
    lengthwise: SurfaceGeometryResult
    rotated: SurfaceGeometryResult
    openings: list[OpeningInput]
    net_area_m2_exact: Decimal
    net_area_m2: Decimal
    # Exact areas for labour & adhesive (allows bordered floor to use parent floor area once)
    labour_area_m2_exact: Decimal
    adhesive_area_m2_exact: Decimal
    # Seam grout in kg (for bordered floor interface joints)
    extra_grout_kg: Decimal = Decimal("0")
    # Effective tile count contributed to product pooling (for skirting, equals source_tiles_needed)
    pool_tile_count: int | None = None
    # Skirting linear run in mm (for skirting_labour_rate_per_m)
    skirting_run_mm: int = 0
    # Labour category: 'standard' | 'staircase' | 'skirting' | 'none'
    labour_category: str = "standard"


@dataclass(frozen=True)
class RoomSubtotalResult:
    room_index: int
    name: str
    room_type: str
    net_area_m2: Decimal
    tile_count_n: int
    tile_share_total: Decimal
    labour_total: Decimal
    subtotal_amount: Decimal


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
    is_project_level: bool = False
    meta_json: dict = field(default_factory=dict)


@dataclass(frozen=True)
class QuotationCalculationResult:
    rooms: list[RoomSubtotalResult]
    surfaces: list[SurfaceResult]
    product_pools: list[ProductPoolResult]
    stock_warnings: list[dict]
    total_net_area_m2: Decimal
    adhesive_kg: Decimal
    adhesive_packs: int
    grout_kg: Decimal
    grout_packs: int
    lines: list[LineItemResult]
    project_lines: list[LineItemResult]
    rooms_total: Decimal
    project_lines_total: Decimal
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


def _translate_geometry(geom: SurfaceGeometryResult, dx: float, dy: float) -> SurfaceGeometryResult:
    if dx == 0.0 and dy == 0.0:
        return geom
    translated_tiles = [
        ClippedTilePolygon(
            source_tile_id=t.source_tile_id,
            status=t.status,
            area_mm2=t.area_mm2,
            rings=[[(round(x + dx, 3), round(y + dy, 3)) for x, y in ring] for ring in t.rings],
            holes=[
                [[(round(x + dx, 3), round(y + dy, 3)) for x, y in h] for h in hole_list]
                for hole_list in t.holes
            ],
        )
        for t in geom.tiles
    ]
    translated_cells = [shapely_translate(c, xoff=dx, yoff=dy) for c in geom.candidate_cells_clipped]
    return SurfaceGeometryResult(
        pattern=geom.pattern,
        resolved_direction=geom.resolved_direction,
        layout_origin=geom.layout_origin,
        tile_a_mm=geom.tile_a_mm,
        tile_b_mm=geom.tile_b_mm,
        n_length=geom.n_length,
        n_width=geom.n_width,
        tile_count_n=geom.tile_count_n,
        full_tiles=geom.full_tiles,
        cut_tiles=geom.cut_tiles,
        tiles=translated_tiles,
        candidate_cells_clipped=translated_cells,
        net_surface_area_mm2=geom.net_surface_area_mm2,
        clipped_tile_area_mm2=geom.clipped_tile_area_mm2,
    )


def _scale_geometry_multiplier(geom: SurfaceGeometryResult, multiplier: int) -> SurfaceGeometryResult:
    if multiplier == 1:
        return geom
    return SurfaceGeometryResult(
        pattern=geom.pattern,
        resolved_direction=geom.resolved_direction,
        layout_origin=geom.layout_origin,
        tile_a_mm=geom.tile_a_mm,
        tile_b_mm=geom.tile_b_mm,
        n_length=geom.n_length,
        n_width=geom.n_width,
        tile_count_n=geom.tile_count_n * multiplier,
        full_tiles=geom.full_tiles * multiplier,
        cut_tiles=geom.cut_tiles * multiplier,
        tiles=geom.tiles,
        candidate_cells_clipped=geom.candidate_cells_clipped,
        net_surface_area_mm2=geom.net_surface_area_mm2 * multiplier,
        clipped_tile_area_mm2=round(geom.clipped_tile_area_mm2 * multiplier, 3),
    )


def calculate_surface(
    surface: SurfaceInput,
    product: Product,
    settings: AdminSettings,
    *,
    room_index: int = 0,
    room_name: str = "Room 1",
    room_type: str = "interior",
    max_surface_dimension_mm: int = 25000,
    max_tiles_per_surface: int = 2500,
) -> SurfaceResult:
    _check_product_suitability(product, room_type)
    joint_mm = settings.default_joint_mm if surface.joint_mm is None else surface.joint_mm
    requested_direction: DirectionType = surface.direction or surface.orientation
    wastage_pct = get_pattern_wastage_pct(settings, surface.pattern)

    validate_openings(surface.length_mm, surface.width_mm, surface.openings)
    opening_tuples = [
        (
            op.offset_left_mm,
            op.offset_bottom_mm,
            op.offset_left_mm + op.width_mm,
            op.offset_bottom_mm + op.height_mm,
        )
        for op in surface.openings
    ]

    try:
        selected, lengthwise, rotated = compute_surface_geometry(
            length_mm=surface.length_mm,
            width_mm=surface.width_mm,
            joint_mm=joint_mm,
            product_length_mm=product.length_mm,
            product_width_mm=product.width_mm,
            pattern=surface.pattern,
            direction=requested_direction,
            layout_origin=surface.layout_origin,
            openings=opening_tuples,
            max_surface_dimension_mm=max_surface_dimension_mm,
            max_tiles_per_surface=max_tiles_per_surface,
        )
    except GeometryLimitError as exc:
        raise CalculationError(str(exc)) from exc

    opening_area_mm2 = sum(op.width_mm * op.height_mm for op in surface.openings)
    net_area_mm2 = surface.length_mm * surface.width_mm - opening_area_mm2
    net_area_exact = Decimal(net_area_mm2) / Decimal(1_000_000)

    return SurfaceResult(
        room_index=room_index,
        room_name=room_name,
        room_type=room_type,
        surface_role="standard" if room_type == "interior" else room_type,
        unit_multiplier=1,
        parent_group_id=None,
        extra_meta={},
        product=product,
        surface_type=surface.surface_type,
        label=surface.label,
        length_mm=surface.length_mm,
        width_mm=surface.width_mm,
        joint_mm=joint_mm,
        pattern=surface.pattern,
        requested_direction=requested_direction,
        layout_origin=surface.layout_origin,
        grout_color=surface.grout_color,
        wastage_pct=wastage_pct,
        selected=selected,
        lengthwise=lengthwise,
        rotated=rotated,
        openings=surface.openings,
        net_area_m2_exact=net_area_exact,
        net_area_m2=round_area(net_area_exact),
        labour_area_m2_exact=net_area_exact,
        adhesive_area_m2_exact=net_area_exact,
        labour_category="standard",
    )


def _calculate_bordered_floor(
    bf: BorderedFloorInput,
    products_by_id: dict[int, Product],
    settings: AdminSettings,
    *,
    room_index: int,
    room_name: str,
    room_type: str,
    group_id: str,
    max_surface_dimension_mm: int,
    max_tiles_per_surface: int,
) -> list[SurfaceResult]:
    field_product = products_by_id.get(bf.product_id)
    border_product = products_by_id.get(bf.border_product_id)
    corner_product = products_by_id.get(bf.corner_product_id) if bf.corner_product_id is not None else None

    if field_product is None or not field_product.is_active:
        raise CalculationError(f"Field product {bf.product_id} not found or inactive")
    if border_product is None or not border_product.is_active:
        raise CalculationError(f"Border product {bf.border_product_id} not found or inactive")
    if bf.corner_product_id is not None and (corner_product is None or not corner_product.is_active):
        raise CalculationError(f"Corner product {bf.corner_product_id} not found or inactive")

    _check_product_suitability(field_product, room_type)
    _check_product_suitability(border_product, room_type)
    if corner_product is not None:
        _check_product_suitability(corner_product, room_type)

    L = bf.length_mm
    W = bf.width_mm
    if L > max_surface_dimension_mm or W > max_surface_dimension_mm:
        raise CalculationError(f"Bordered floor dimensions must not exceed {max_surface_dimension_mm} mm")

    border_width_b = min(border_product.length_mm, border_product.width_mm)
    border_joint = settings.default_joint_mm if bf.border_joint_mm is None else bf.border_joint_mm
    field_joint = settings.default_joint_mm if bf.field_joint_mm is None else bf.field_joint_mm

    if corner_product is not None:
        if corner_product.length_mm != border_width_b or corner_product.width_mm != border_width_b:
            raise CalculationError(
                f"Corner tile ({corner_product.length_mm}x{corner_product.width_mm} mm) must have "
                f"corner width = corner height = border width ({border_width_b} mm)."
            )

    field_l = L - 2 * (border_width_b + border_joint)
    field_w = W - 2 * (border_width_b + border_joint)
    if field_l <= 0 or field_w <= 0:
        raise CalculationError("Floor is too small for the selected border width and joint.")

    border_h_len = L - 2 * (border_width_b + border_joint) if corner_product is not None else L
    border_v_len = W - 2 * (border_width_b + border_joint)
    if border_h_len <= 0 or border_v_len <= 0:
        raise CalculationError("Floor is too small for border strips and corners.")

    border_wastage = get_pattern_wastage_pct(settings, "straight")
    field_wastage = get_pattern_wastage_pct(settings, bf.field_pattern)

    # Border orientation: long side along perimeter for horizontal strips, rotated for vertical strips
    h_dir: DirectionType = "lengthwise" if border_product.length_mm >= border_product.width_mm else "rotated"
    v_dir: DirectionType = "rotated" if h_dir == "lengthwise" else "lengthwise"

    results: list[SurfaceResult] = []
    sub_area_mm2_total = 0

    def _add_sub(
        *,
        prod: Product,
        role: str,
        sub_label: str,
        sub_l: int,
        sub_w: int,
        dx: int,
        dy: int,
        joint: int,
        pattern: PatternType,
        direction: DirectionType,
        origin: LayoutOriginType,
        grout_color: str,
        wastage: Decimal,
        is_parent_carrier: bool = False,
        seam_grout_kg: Decimal = Decimal("0"),
    ) -> None:
        nonlocal sub_area_mm2_total
        try:
            sel, lw, rot = compute_surface_geometry(
                length_mm=sub_l,
                width_mm=sub_w,
                joint_mm=joint,
                product_length_mm=prod.length_mm,
                product_width_mm=prod.width_mm,
                pattern=pattern,
                direction=direction,
                layout_origin=origin,
                openings=[],
                max_surface_dimension_mm=max_surface_dimension_mm,
                max_tiles_per_surface=max_tiles_per_surface,
            )
        except GeometryLimitError as exc:
            raise CalculationError(str(exc)) from exc

        sel_t = _translate_geometry(sel, float(dx), float(dy))
        lw_t = _translate_geometry(lw, float(dx), float(dy))
        rot_t = _translate_geometry(rot, float(dx), float(dy))
        sub_mm2 = sub_l * sub_w
        sub_area_mm2_total += sub_mm2
        sub_area_exact = Decimal(sub_mm2) / Decimal(1_000_000)
        parent_area_exact = Decimal(L * W) / Decimal(1_000_000)

        results.append(
            SurfaceResult(
                room_index=room_index,
                room_name=room_name,
                room_type=room_type,
                surface_role=role,
                unit_multiplier=1,
                parent_group_id=group_id,
                extra_meta={
                    "parent_length_mm": L,
                    "parent_width_mm": W,
                    "border_width_mm": border_width_b,
                    "offset_x_mm": dx,
                    "offset_y_mm": dy,
                },
                product=prod,
                surface_type="floor",
                label=sub_label,
                length_mm=sub_l,
                width_mm=sub_w,
                joint_mm=joint,
                pattern=pattern,
                requested_direction=direction,
                layout_origin=origin,
                grout_color=grout_color,
                wastage_pct=wastage,
                selected=sel_t,
                lengthwise=lw_t,
                rotated=rot_t,
                openings=[],
                net_area_m2_exact=sub_area_exact,
                net_area_m2=round_area(sub_area_exact),
                labour_area_m2_exact=parent_area_exact if is_parent_carrier else Decimal("0"),
                adhesive_area_m2_exact=parent_area_exact if is_parent_carrier else Decimal("0"),
                extra_grout_kg=seam_grout_kg if is_parent_carrier else Decimal("0"),
                labour_category="standard",
            )
        )

    # 1. Corners (if present)
    if corner_product is not None:
        corner_coords = [
            ("Corner Bottom-Left", 0, 0),
            ("Corner Bottom-Right", L - border_width_b, 0),
            ("Corner Top-Left", 0, W - border_width_b),
            ("Corner Top-Right", L - border_width_b, W - border_width_b),
        ]
        for cname, cx, cy in corner_coords:
            _add_sub(
                prod=corner_product,
                role="floor_corner",
                sub_label=f"{bf.label} — {cname}",
                sub_l=border_width_b,
                sub_w=border_width_b,
                dx=cx,
                dy=cy,
                joint=border_joint,
                pattern="straight",
                direction="lengthwise",
                origin="bottom-left",
                grout_color=bf.border_grout_color,
                wastage=border_wastage,
            )

    # 2. Four border strips
    h_dx = (border_width_b + border_joint) if corner_product is not None else 0
    v_dy = border_width_b + border_joint
    border_specs = [
        ("Border Bottom", border_h_len, border_width_b, h_dx, 0, h_dir),
        ("Border Top", border_h_len, border_width_b, h_dx, W - border_width_b, h_dir),
        ("Border Left", border_width_b, border_v_len, 0, v_dy, v_dir),
        ("Border Right", border_width_b, border_v_len, L - border_width_b, v_dy, v_dir),
    ]
    for bname, bl, bw, bdx, bdy, bdir in border_specs:
        _add_sub(
            prod=border_product,
            role="floor_border",
            sub_label=f"{bf.label} — {bname}",
            sub_l=bl,
            sub_w=bw,
            dx=bdx,
            dy=bdy,
            joint=border_joint,
            pattern="straight",
            direction=bdir,
            origin=bf.border_layout_origin,
            grout_color=bf.border_grout_color,
            wastage=border_wastage,
        )

    # 3. Reduced interior field (carries parent floor area for labour & adhesive, plus seam grout)
    field_mm2 = field_l * field_w
    seam_area_mm2 = (L * W) - (sub_area_mm2_total + field_mm2)
    seam_grout_kg = (
        (Decimal(seam_area_mm2) / Decimal(1_000_000))
        * Decimal(settings.grout_depth_mm)
        * Decimal(settings.grout_density_kg_dm3)
        if border_joint > 0 and seam_area_mm2 > 0
        else Decimal("0")
    )

    _add_sub(
        prod=field_product,
        role="floor_field",
        sub_label=f"{bf.label} — Field",
        sub_l=field_l,
        sub_w=field_w,
        dx=border_width_b + border_joint,
        dy=border_width_b + border_joint,
        joint=field_joint,
        pattern=bf.field_pattern,
        direction=bf.field_orientation,
        origin=bf.field_layout_origin,
        grout_color=bf.field_grout_color,
        wastage=field_wastage,
        is_parent_carrier=True,
        seam_grout_kg=seam_grout_kg,
    )

    return results


def _calculate_staircase(
    stair: StaircaseInput,
    products_by_id: dict[int, Product],
    settings: AdminSettings,
    *,
    room_index: int,
    room_name: str,
    room_type: str,
    group_id: str,
    max_surface_dimension_mm: int,
    max_tiles_per_surface: int,
) -> list[SurfaceResult]:
    tread_prod = products_by_id.get(stair.tread_product_id)
    riser_prod = products_by_id.get(stair.riser_product_id)
    if tread_prod is None or not tread_prod.is_active:
        raise CalculationError(f"Tread product {stair.tread_product_id} not found or inactive")
    if riser_prod is None or not riser_prod.is_active:
        raise CalculationError(f"Riser product {stair.riser_product_id} not found or inactive")

    _check_product_suitability(tread_prod, room_type)
    _check_product_suitability(riser_prod, room_type)

    results: list[SurfaceResult] = []
    specs = [
        (
            "stair_tread",
            f"{stair.label} — Treads ({stair.step_count} × {stair.step_width_mm}×{stair.tread_depth_mm} mm)",
            tread_prod,
            stair.step_width_mm,
            stair.tread_depth_mm,
            settings.default_joint_mm if stair.tread_joint_mm is None else stair.tread_joint_mm,
            stair.tread_pattern,
            stair.tread_orientation,
            stair.tread_layout_origin,
            stair.tread_grout_color,
        ),
        (
            "stair_riser",
            f"{stair.label} — Risers ({stair.step_count} × {stair.step_width_mm}×{stair.riser_height_mm} mm)",
            riser_prod,
            stair.step_width_mm,
            stair.riser_height_mm,
            settings.default_joint_mm if stair.riser_joint_mm is None else stair.riser_joint_mm,
            stair.riser_pattern,
            stair.riser_orientation,
            stair.riser_layout_origin,
            stair.riser_grout_color,
        ),
    ]

    for role, lbl, prod, w_mm, d_mm, joint, pat, direction, origin, grout_col in specs:
        wastage = get_pattern_wastage_pct(settings, pat)
        try:
            sel, lw, rot = compute_surface_geometry(
                length_mm=w_mm,
                width_mm=d_mm,
                joint_mm=joint,
                product_length_mm=prod.length_mm,
                product_width_mm=prod.width_mm,
                pattern=pat,
                direction=direction,
                layout_origin=origin,
                openings=[],
                max_surface_dimension_mm=max_surface_dimension_mm,
                max_tiles_per_surface=max_tiles_per_surface,
            )
        except GeometryLimitError as exc:
            raise CalculationError(str(exc)) from exc

        sel_scaled = _scale_geometry_multiplier(sel, stair.step_count)
        lw_scaled = _scale_geometry_multiplier(lw, stair.step_count)
        rot_scaled = _scale_geometry_multiplier(rot, stair.step_count)
        net_exact = (Decimal(w_mm * d_mm * stair.step_count)) / Decimal(1_000_000)

        results.append(
            SurfaceResult(
                room_index=room_index,
                room_name=room_name,
                room_type=room_type,
                surface_role=role,
                unit_multiplier=stair.step_count,
                parent_group_id=group_id,
                extra_meta={
                    "step_count": stair.step_count,
                    "step_width_mm": stair.step_width_mm,
                    "tread_depth_mm": stair.tread_depth_mm,
                    "riser_height_mm": stair.riser_height_mm,
                },
                product=prod,
                surface_type=role,
                label=lbl,
                length_mm=w_mm,
                width_mm=d_mm,
                joint_mm=joint,
                pattern=pat,
                requested_direction=direction,
                layout_origin=origin,
                grout_color=grout_col,
                wastage_pct=wastage,
                selected=sel_scaled,
                lengthwise=lw_scaled,
                rotated=rot_scaled,
                openings=[],
                net_area_m2_exact=net_exact,
                net_area_m2=round_area(net_exact),
                labour_area_m2_exact=net_exact,
                adhesive_area_m2_exact=net_exact,
                labour_category="staircase",
            )
        )

    return results


def _split_wall_segment_runs(seg: SkirtingWallSegmentInput) -> list[int]:
    """Validate non-overlapping in-bounds doors and return continuous skirting run lengths in mm."""
    doors = sorted(seg.doors, key=lambda d: d.offset_mm)
    prev_end = 0
    runs: list[int] = []
    for idx, d in enumerate(doors):
        start = d.offset_mm
        end = start + d.width_mm
        if end > seg.length_mm:
            raise CalculationError(
                f"Door #{idx + 1} on skirting wall '{seg.label}' ({start}..{end} mm) extends past wall ({seg.length_mm} mm)."
            )
        if start < prev_end:
            raise CalculationError(
                f"Door #{idx + 1} on skirting wall '{seg.label}' overlaps a previous door."
            )
        if start > prev_end:
            runs.append(start - prev_end)
        prev_end = end
    if prev_end < seg.length_mm:
        runs.append(seg.length_mm - prev_end)
    return runs


def _calculate_skirting(
    sk: SkirtingInput,
    products_by_id: dict[int, Product],
    settings: AdminSettings,
    *,
    room_index: int,
    room_name: str,
    room_type: str,
    group_id: str,
    max_surface_dimension_mm: int,
    max_tiles_per_surface: int,
) -> list[SurfaceResult]:
    if settings.cutting_kerf_mm is None:
        raise CalculationError("Skirting cutting_kerf_mm is not configured in Admin Settings.")
    if settings.wastage_skirting_pct is None:
        raise CalculationError("Skirting wastage_skirting_pct is not configured in Admin Settings.")

    prod = products_by_id.get(sk.product_id)
    if prod is None or not prod.is_active:
        raise CalculationError(f"Skirting product {sk.product_id} not found or inactive")
    _check_product_suitability(prod, room_type)

    kerf = int(settings.cutting_kerf_mm)
    wastage_sk = Decimal(settings.wastage_skirting_pct)
    joint = settings.default_joint_mm if sk.joint_mm is None else sk.joint_mm

    # Cut strips across the short side; strip length is the tile's long side.
    strip_length = max(prod.length_mm, prod.width_mm)
    tile_short_side = min(prod.length_mm, prod.width_mm)
    strips_per_tile = (tile_short_side + kerf) // (sk.height_mm + kerf)
    if strips_per_tile < 1:
        raise CalculationError(
            f"Skirting height ({sk.height_mm} mm) exceeds tile short side ({tile_short_side} mm)."
        )

    run_lengths: list[tuple[str, int]] = []
    for seg in sk.wall_segments:
        seg_runs = _split_wall_segment_runs(seg)
        for r_idx, r_len in enumerate(seg_runs):
            suffix = f" (part {r_idx + 1})" if len(seg_runs) > 1 else ""
            run_lengths.append((f"{seg.label}{suffix}", r_len))

    if not run_lengths:
        raise CalculationError(f"Skirting '{sk.label}' has zero net wall length after doors.")

    run_geoms: list[tuple[str, int, SurfaceGeometryResult, SurfaceGeometryResult, SurfaceGeometryResult]] = []
    total_strips = 0
    total_run_mm = 0

    for run_lbl, r_len in run_lengths:
        try:
            sel, lw, rot = compute_surface_geometry(
                length_mm=r_len,
                width_mm=sk.height_mm,
                joint_mm=joint,
                product_length_mm=strip_length,
                product_width_mm=sk.height_mm,
                pattern="straight",
                direction="lengthwise",
                layout_origin="bottom-left",
                openings=[],
                max_surface_dimension_mm=max_surface_dimension_mm,
                max_tiles_per_surface=max_tiles_per_surface,
            )
        except GeometryLimitError as exc:
            raise CalculationError(str(exc)) from exc

        strips_for_run = sel.tile_count_n
        total_strips += strips_for_run
        total_run_mm += r_len
        run_geoms.append((run_lbl, r_len, sel, lw, rot))

    source_tiles_needed = ceil_div(total_strips, strips_per_tile)

    results: list[SurfaceResult] = []
    for idx, (run_lbl, r_len, sel, lw, rot) in enumerate(run_geoms):
        is_first = idx == 0
        net_exact = Decimal(r_len * sk.height_mm) / Decimal(1_000_000)
        results.append(
            SurfaceResult(
                room_index=room_index,
                room_name=room_name,
                room_type=room_type,
                surface_role="skirting_run",
                unit_multiplier=1,
                parent_group_id=group_id,
                extra_meta={
                    "skirting_label": sk.label,
                    "kerf_mm": kerf,
                    "strip_length_mm": strip_length,
                    "tile_short_side_mm": tile_short_side,
                    "strips_per_tile": strips_per_tile,
                    "strips_for_run": sel.tile_count_n,
                    "total_strips": total_strips,
                    "source_tiles_needed": source_tiles_needed,
                    "total_run_mm": total_run_mm,
                },
                product=prod,
                surface_type="skirting",
                label=f"{sk.label} — {run_lbl}",
                length_mm=r_len,
                width_mm=sk.height_mm,
                joint_mm=joint,
                pattern="straight",
                requested_direction="lengthwise",
                layout_origin="bottom-left",
                grout_color=sk.grout_color,
                wastage_pct=wastage_sk,
                selected=sel,
                lengthwise=lw,
                rotated=rot,
                openings=[],
                net_area_m2_exact=net_exact,
                net_area_m2=round_area(net_exact),
                labour_area_m2_exact=Decimal("0"),
                adhesive_area_m2_exact=net_exact,
                # Pool source tiles once across the skirting group
                pool_tile_count=source_tiles_needed if is_first else 0,
                skirting_run_mm=r_len,
                labour_category="skirting",
            )
        )

    return results


def calculate_quotation(
    surface_inputs: list[SurfaceInput] | None = None,
    products_by_id: dict[int, Product] | None = None,
    settings: AdminSettings | None = None,
    include_adhesive: bool = True,
    include_grout: bool = True,
    include_labour: bool = True,
    include_transport: bool = False,
    *,
    rooms_input: list[RoomInput] | None = None,
    max_surface_dimension_mm: int = 25000,
    max_tiles_per_surface: int = 2500,
    max_total_tiles_per_request: int = 6000,
) -> QuotationCalculationResult:
    if settings is None or products_by_id is None:
        raise CalculationError("Settings and products map are required")

    if rooms_input is None:
        rooms_list = [
            RoomInput(name="Room 1", room_type="interior", surfaces=surface_inputs or [])
        ]
    else:
        rooms_list = rooms_input

    surface_results: list[SurfaceResult] = []
    total_tiles_requested = 0

    for r_idx, room in enumerate(rooms_list):
        for s_in in room.surfaces:
            prod = products_by_id.get(s_in.product_id)
            if prod is None or not prod.is_active:
                raise CalculationError(f"Product {s_in.product_id} not found or inactive")
            s_res = calculate_surface(
                s_in,
                prod,
                settings,
                room_index=r_idx,
                room_name=room.name,
                room_type=room.room_type,
                max_surface_dimension_mm=max_surface_dimension_mm,
                max_tiles_per_surface=max_tiles_per_surface,
            )
            total_tiles_requested += s_res.selected.tile_count_n
            if total_tiles_requested > max_total_tiles_per_request:
                raise CalculationError(
                    f"Total tile count across project exceeds limit of {max_total_tiles_per_request} tiles"
                )
            surface_results.append(s_res)

        for bf_idx, bf in enumerate(room.bordered_floors):
            bf_subs = _calculate_bordered_floor(
                bf,
                products_by_id,
                settings,
                room_index=r_idx,
                room_name=room.name,
                room_type=room.room_type,
                group_id=f"r{r_idx}-bf{bf_idx}",
                max_surface_dimension_mm=max_surface_dimension_mm,
                max_tiles_per_surface=max_tiles_per_surface,
            )
            total_tiles_requested += sum(s.selected.tile_count_n for s in bf_subs)
            if total_tiles_requested > max_total_tiles_per_request:
                raise CalculationError(
                    f"Total tile count across project exceeds limit of {max_total_tiles_per_request} tiles"
                )
            surface_results.extend(bf_subs)

        for st_idx, stair in enumerate(room.staircases):
            st_subs = _calculate_staircase(
                stair,
                products_by_id,
                settings,
                room_index=r_idx,
                room_name=room.name,
                room_type=room.room_type,
                group_id=f"r{r_idx}-st{st_idx}",
                max_surface_dimension_mm=max_surface_dimension_mm,
                max_tiles_per_surface=max_tiles_per_surface,
            )
            total_tiles_requested += sum(s.selected.tile_count_n for s in st_subs)
            if total_tiles_requested > max_total_tiles_per_request:
                raise CalculationError(
                    f"Total tile count across project exceeds limit of {max_total_tiles_per_request} tiles"
                )
            surface_results.extend(st_subs)

        for sk_idx, sk in enumerate(room.skirtings):
            sk_subs = _calculate_skirting(
                sk,
                products_by_id,
                settings,
                room_index=r_idx,
                room_name=room.name,
                room_type=room.room_type,
                group_id=f"r{r_idx}-sk{sk_idx}",
                max_surface_dimension_mm=max_surface_dimension_mm,
                max_tiles_per_surface=max_tiles_per_surface,
            )
            total_tiles_requested += sum(s.selected.tile_count_n for s in sk_subs)
            if total_tiles_requested > max_total_tiles_per_request:
                raise CalculationError(
                    f"Total tile count across project exceeds limit of {max_total_tiles_per_request} tiles"
                )
            surface_results.extend(sk_subs)

    # Pool tile count, per-pattern/skirting wastage and box rounding per product across all rooms/surfaces.
    surfaces_by_product: dict[int, list[SurfaceResult]] = {}
    for s in surface_results:
        surfaces_by_product.setdefault(s.product.id, []).append(s)

    product_pools: list[ProductPoolResult] = []
    stock_warnings: list[dict] = []
    lines: list[LineItemResult] = []
    project_lines: list[LineItemResult] = []

    room_tile_shares = [Decimal("0.00") for _ in rooms_list]
    room_labour_shares = [Decimal("0.00") for _ in rooms_list]

    def _effective_n(s: SurfaceResult) -> int:
        return s.selected.tile_count_n if s.pool_tile_count is None else s.pool_tile_count

    for product_id, p_surfaces in surfaces_by_product.items():
        product = p_surfaces[0].product
        total_n = sum(_effective_n(s) for s in p_surfaces)
        required_exact = sum(
            (Decimal(_effective_n(s)) * (Decimal("1") + s.wastage_pct / Decimal("100")) for s in p_surfaces),
            Decimal("0"),
        )
        required_tiles = ceil_decimal(required_exact)
        boxes_required = ceil_div(required_tiles, product.tiles_per_box) if required_tiles > 0 else 0
        exceeds_stock = boxes_required > product.stock_boxes

        billed_area_m2 = (
            Decimal(boxes_required * product.tiles_per_box * product.length_mm * product.width_mm)
            / Decimal(1_000_000)
        )
        billed_area_m2_rounded = round_area(billed_area_m2)

        distinct_wastages = {s.wastage_pct for s in p_surfaces}
        pool_wastage_pct = (
            p_surfaces[0].wastage_pct
            if len(distinct_wastages) == 1
            else (((required_exact / Decimal(total_n)) - Decimal("1")) * Decimal("100")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if total_n > 0
            else Decimal(settings.wastage_pct)
        )

        pool = ProductPoolResult(
            product=product,
            total_n=total_n,
            wastage_pct=pool_wastage_pct,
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
        surface_labels = ", ".join(
            f"{s.room_name}: {s.label} ({s.pattern})"
            for s in p_surfaces
            if s.pool_tile_count is None or s.pool_tile_count > 0
        )

        lines.append(
            LineItemResult(
                line_type="tile",
                description=(
                    f"{product.name} ({product.code}) — {product.length_mm}x{product.width_mm} mm "
                    f"[{boxes_required} boxes, {total_n} tiles + {pool_wastage_pct}% wastage = {required_tiles} tiles; "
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
                is_project_level=False,
                meta_json={
                    "total_n": total_n,
                    "wastage_pct": str(pool_wastage_pct),
                    "required_tiles": required_tiles,
                    "tiles_per_box": product.tiles_per_box,
                    "boxes_required": boxes_required,
                    "stock_boxes_snapshot": product.stock_boxes,
                    "exceeds_stock": exceeds_stock,
                    "billed_area_m2": str(billed_area_m2_rounded),
                },
            )
        )

        # Allocate pooled tile line across rooms proportional to tiles with wastage (largest remainder)
        room_weights = [Decimal("0") for _ in rooms_list]
        for s in p_surfaces:
            room_weights[s.room_index] += Decimal(_effective_n(s)) * (
                Decimal("1") + s.wastage_pct / Decimal("100")
            )
        shares = largest_remainder_allocate(line_total, room_weights)
        for r_i, sh in enumerate(shares):
            room_tile_shares[r_i] += sh

    # Labour lines per category (allocated across rooms by largest remainder so rooms + project lines = grand_total)
    if include_labour:
        # 1. Standard floor/wall/bordered/exterior/parking labour (per m²)
        std_room_areas = [Decimal("0") for _ in rooms_list]
        for s in surface_results:
            if s.labour_category == "standard":
                std_room_areas[s.room_index] += s.labour_area_m2_exact
        std_area_total = sum(std_room_areas, Decimal("0"))
        if std_area_total > 0:
            rate = Decimal(settings.labour_rate_per_m2)
            tax_pct = Decimal(settings.labour_tax_pct)
            std_area_rounded = round_area(std_area_total)
            line_total = round_money(std_area_total * rate * (Decimal("1") + tax_pct / Decimal("100")))
            lines.append(
                LineItemResult(
                    line_type="labour",
                    description=f"Tile Laying Labour ({std_area_rounded} m² net tiled area)",
                    product_id=None,
                    product_code_snapshot=None,
                    quantity=std_area_rounded,
                    unit="m²",
                    unit_price=round_money(rate),
                    discount_amount=Decimal("0.00"),
                    tax_pct=tax_pct,
                    line_total=line_total,
                    is_project_level=False,
                    meta_json={"net_area_m2": str(std_area_rounded)},
                )
            )
            for r_i, sh in enumerate(largest_remainder_allocate(line_total, std_room_areas)):
                room_labour_shares[r_i] += sh

        # 2. Staircase labour (per m²)
        stair_room_areas = [Decimal("0") for _ in rooms_list]
        for s in surface_results:
            if s.labour_category == "staircase":
                stair_room_areas[s.room_index] += s.labour_area_m2_exact
        stair_area_total = sum(stair_room_areas, Decimal("0"))
        if stair_area_total > 0:
            if settings.staircase_labour_rate_per_m2 is None:
                raise CalculationError("Staircase labour rate is not configured in Admin Settings.")
            rate = Decimal(settings.staircase_labour_rate_per_m2)
            tax_pct = Decimal(settings.labour_tax_pct)
            stair_area_rounded = round_area(stair_area_total)
            line_total = round_money(stair_area_total * rate * (Decimal("1") + tax_pct / Decimal("100")))
            lines.append(
                LineItemResult(
                    line_type="labour",
                    description=f"Staircase Tile Laying Labour ({stair_area_rounded} m²)",
                    product_id=None,
                    product_code_snapshot=None,
                    quantity=stair_area_rounded,
                    unit="m²",
                    unit_price=round_money(rate),
                    discount_amount=Decimal("0.00"),
                    tax_pct=tax_pct,
                    line_total=line_total,
                    is_project_level=False,
                    meta_json={"staircase_area_m2": str(stair_area_rounded)},
                )
            )
            for r_i, sh in enumerate(largest_remainder_allocate(line_total, stair_room_areas)):
                room_labour_shares[r_i] += sh

        # 3. Skirting labour (per linear metre)
        sk_room_m = [Decimal("0") for _ in rooms_list]
        for s in surface_results:
            if s.labour_category == "skirting":
                sk_room_m[s.room_index] += Decimal(s.skirting_run_mm) / Decimal(1000)
        sk_m_total = sum(sk_room_m, Decimal("0"))
        if sk_m_total > 0:
            if settings.skirting_labour_rate_per_m is None:
                raise CalculationError("Skirting labour rate is not configured in Admin Settings.")
            rate = Decimal(settings.skirting_labour_rate_per_m)
            tax_pct = Decimal(settings.labour_tax_pct)
            sk_m_rounded = round_area(sk_m_total)
            line_total = round_money(sk_m_total * rate * (Decimal("1") + tax_pct / Decimal("100")))
            lines.append(
                LineItemResult(
                    line_type="labour",
                    description=f"Skirting Installation Labour ({sk_m_rounded} m)",
                    product_id=None,
                    product_code_snapshot=None,
                    quantity=sk_m_rounded,
                    unit="m",
                    unit_price=round_money(rate),
                    discount_amount=Decimal("0.00"),
                    tax_pct=tax_pct,
                    line_total=line_total,
                    is_project_level=False,
                    meta_json={"skirting_run_m": str(sk_m_rounded)},
                )
            )
            for r_i, sh in enumerate(largest_remainder_allocate(line_total, sk_room_m)):
                room_labour_shares[r_i] += sh

    # Sum adhesive and grout kg across all surfaces, then round up to packs once (project-level lines).
    total_adhesive_area_exact = sum((s.adhesive_area_m2_exact for s in surface_results), Decimal("0"))
    total_net_area_rounded = round_area(total_adhesive_area_exact)

    adhesive_kg_exact = total_adhesive_area_exact * Decimal(settings.adhesive_kg_per_m2)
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
            grout_kg_exact += s.net_area_m2_exact * ((a + b) / (a * b)) * g * grout_depth * grout_density
        grout_kg_exact += s.extra_grout_kg

    grout_pack_kg = Decimal(settings.grout_pack_kg)
    grout_packs = ceil_decimal(grout_kg_exact / grout_pack_kg) if grout_kg_exact > 0 else 0

    if include_adhesive and adhesive_packs > 0:
        unit_price = Decimal(settings.adhesive_price_per_pack)
        tax_pct = Decimal(settings.adhesive_tax_pct)
        raw_amount = Decimal(adhesive_packs) * unit_price
        line_total = round_money(raw_amount * (Decimal("1") + tax_pct / Decimal("100")))
        item = LineItemResult(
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
            is_project_level=True,
            meta_json={
                "kg_required": str(adhesive_kg_exact.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)),
                "pack_kg": str(adhesive_pack_kg),
                "packs": adhesive_packs,
            },
        )
        lines.append(item)
        project_lines.append(item)

    if include_grout and grout_packs > 0:
        unit_price = Decimal(settings.grout_price_per_pack)
        tax_pct = Decimal(settings.grout_tax_pct)
        raw_amount = Decimal(grout_packs) * unit_price
        line_total = round_money(raw_amount * (Decimal("1") + tax_pct / Decimal("100")))
        item = LineItemResult(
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
            is_project_level=True,
            meta_json={
                "kg_required": str(grout_kg_exact.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)),
                "pack_kg": str(grout_pack_kg),
                "packs": grout_packs,
            },
        )
        lines.append(item)
        project_lines.append(item)

    if include_transport:
        flat_rate = Decimal(settings.transport_flat_rate)
        tax_pct = Decimal(settings.transport_tax_pct)
        line_total = round_money(flat_rate * (Decimal("1") + tax_pct / Decimal("100")))
        item = LineItemResult(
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
            is_project_level=True,
            meta_json={},
        )
        lines.append(item)
        project_lines.append(item)

    # Room subtotals
    room_subtotals: list[RoomSubtotalResult] = []
    for r_idx, room in enumerate(rooms_list):
        r_surfaces = [s for s in surface_results if s.room_index == r_idx]
        r_net_area = round_area(sum((s.adhesive_area_m2_exact for s in r_surfaces), Decimal("0")))
        r_tile_n = sum(_effective_n(s) for s in r_surfaces)
        r_sub = room_tile_shares[r_idx] + room_labour_shares[r_idx]
        room_subtotals.append(
            RoomSubtotalResult(
                room_index=r_idx,
                name=room.name,
                room_type=room.room_type,
                net_area_m2=r_net_area,
                tile_count_n=r_tile_n,
                tile_share_total=room_tile_shares[r_idx],
                labour_total=room_labour_shares[r_idx],
                subtotal_amount=r_sub,
            )
        )

    rooms_total = sum((r.subtotal_amount for r in room_subtotals), Decimal("0.00"))
    project_lines_total = sum((pl.line_total for pl in project_lines), Decimal("0.00"))

    subtotal_before_tax = sum((round_money(line.quantity * line.unit_price) for line in lines), Decimal("0.00"))
    total_discount = sum((line.discount_amount for line in lines), Decimal("0.00"))
    grand_total = sum((line.line_total for line in lines), Decimal("0.00"))
    total_tax = grand_total - (subtotal_before_tax - total_discount)

    return QuotationCalculationResult(
        rooms=room_subtotals,
        surfaces=surface_results,
        product_pools=product_pools,
        stock_warnings=stock_warnings,
        total_net_area_m2=total_net_area_rounded,
        adhesive_kg=adhesive_kg_exact.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        adhesive_packs=adhesive_packs,
        grout_kg=grout_kg_exact.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
        grout_packs=grout_packs,
        lines=lines,
        project_lines=project_lines,
        rooms_total=rooms_total,
        project_lines_total=project_lines_total,
        subtotal_before_tax=subtotal_before_tax,
        total_discount=total_discount,
        total_tax=total_tax,
        grand_total=grand_total,
    )
