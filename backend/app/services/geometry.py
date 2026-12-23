from dataclasses import dataclass
import math
from typing import Literal
from shapely.affinity import rotate as shapely_rotate
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon, box
from shapely.ops import unary_union

SQRT2 = math.sqrt(2.0)
MIN_TILE_AREA_MM2 = 1.0
FULL_AREA_EPSILON_MM2 = 1e-2

PatternType = Literal["straight", "diagonal", "brick", "herringbone", "chevron"]
DirectionType = Literal["auto", "lengthwise", "rotated"]
ResolvedDirection = Literal["lengthwise", "rotated"]
LayoutOriginType = Literal["bottom-left", "center"]


class GeometryLimitError(ValueError):
    """Raised when pattern constraints or surface/tile limits are violated."""


@dataclass(frozen=True)
class CandidateTile:
    source_tile_id: int
    tile_poly: Polygon
    cell_poly: Polygon


@dataclass(frozen=True)
class ClippedTilePolygon:
    source_tile_id: int
    status: Literal["full", "cut"]
    area_mm2: float
    rings: list[list[tuple[float, float]]]
    holes: list[list[list[tuple[float, float]]]]


@dataclass(frozen=True)
class SurfaceGeometryResult:
    pattern: PatternType
    resolved_direction: ResolvedDirection
    layout_origin: LayoutOriginType
    tile_a_mm: int
    tile_b_mm: int
    n_length: int
    n_width: int
    tile_count_n: int
    full_tiles: int
    cut_tiles: int
    tiles: list[ClippedTilePolygon]
    candidate_cells_clipped: list[Polygon]
    net_surface_area_mm2: float
    clipped_tile_area_mm2: float

    @property
    def orientation(self) -> ResolvedDirection:
        return self.resolved_direction


def _extract_polygons(geom) -> list[Polygon]:
    if geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom] if geom.area > 0 else []
    if isinstance(geom, (MultiPolygon, GeometryCollection)):
        out: list[Polygon] = []
        for g in geom.geoms:
            out.extend(_extract_polygons(g))
        return out
    return []


def _round_ring(coords) -> list[tuple[float, float]]:
    pts = [(round(float(x), 3), round(float(y), 3)) for x, y in coords]
    # Drop closing duplicate if present for compact JSON; frontend SVG/Three closes rings
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


def _generate_straight_candidates(
    length_mm: int,
    width_mm: int,
    joint_mm: int,
    tile_a_mm: int,
    tile_b_mm: int,
    layout_origin: LayoutOriginType,
    max_tiles: int,
) -> tuple[list[CandidateTile], int, int]:
    step_a = tile_a_mm + joint_mm
    step_b = tile_b_mm + joint_mm
    g_half = joint_mm / 2.0

    if layout_origin == "bottom-left":
        n_len = math.ceil(length_mm / step_a) if length_mm > 0 else 0
        n_wid = math.ceil(width_mm / step_b) if width_mm > 0 else 0
        i_min = 0
        i_max = math.floor((length_mm + g_half) / step_a) if length_mm > 0 else -1
        j_min = 0
        j_max = math.floor((width_mm + g_half) / step_b) if width_mm > 0 else -1
        ox, oy = 0.0, 0.0
    else:
        ox = length_mm / 2.0 - tile_a_mm / 2.0
        oy = width_mm / 2.0 - tile_b_mm / 2.0
        i_min = math.floor((0.0 - ox - tile_a_mm - g_half) / step_a)
        i_max = math.ceil((length_mm - ox + g_half) / step_a)
        j_min = math.floor((0.0 - oy - tile_b_mm - g_half) / step_b)
        j_max = math.ceil((width_mm - oy + g_half) / step_b)
        n_len = max(0, i_max - i_min + 1)
        n_wid = max(0, j_max - j_min + 1)

    if n_len * n_wid > max_tiles * 2:
        raise GeometryLimitError(f"Surface tile count exceeds limit of {max_tiles} tiles per surface")

    candidates: list[CandidateTile] = []
    tid = 0
    for i in range(i_min, i_max + 1):
        tx0 = ox + i * step_a
        tx1 = tx0 + tile_a_mm
        for j in range(j_min, j_max + 1):
            ty0 = oy + j * step_b
            ty1 = ty0 + tile_b_mm
            if tx1 + g_half < 0 or tx0 - g_half > length_mm or ty1 + g_half < 0 or ty0 - g_half > width_mm:
                continue
            tid += 1
            candidates.append(
                CandidateTile(
                    source_tile_id=tid,
                    tile_poly=box(tx0, ty0, tx1, ty1),
                    cell_poly=box(tx0 - g_half, ty0 - g_half, tx1 + g_half, ty1 + g_half),
                )
            )
    return candidates, n_len, n_wid


def _generate_brick_candidates(
    length_mm: int,
    width_mm: int,
    joint_mm: int,
    tile_a_mm: int,
    tile_b_mm: int,
    layout_origin: LayoutOriginType,
    max_tiles: int,
) -> tuple[list[CandidateTile], int, int]:
    step_a = tile_a_mm + joint_mm
    step_b = tile_b_mm + joint_mm
    g_half = joint_mm / 2.0
    row_shift = 0.5 * step_a

    if layout_origin == "bottom-left":
        ox, oy = 0.0, 0.0
        j_min = 0
        j_max = math.floor((width_mm + g_half) / step_b) if width_mm > 0 else -1
    else:
        ox = length_mm / 2.0 - tile_a_mm / 2.0
        oy = width_mm / 2.0 - tile_b_mm / 2.0
        j_min = math.floor((0.0 - oy - tile_b_mm - g_half) / step_b)
        j_max = math.ceil((width_mm - oy + g_half) / step_b)

    est_cols = math.ceil(length_mm / step_a) + 3
    est_rows = max(0, j_max - j_min + 1)
    if est_cols * est_rows > max_tiles * 2:
        raise GeometryLimitError(f"Surface tile count exceeds limit of {max_tiles} tiles per surface")

    candidates: list[CandidateTile] = []
    tid = 0
    for j in range(j_min, j_max + 1):
        ty0 = oy + j * step_b
        ty1 = ty0 + tile_b_mm
        if ty1 + g_half < 0 or ty0 - g_half > width_mm:
            continue
        x_offset = row_shift if (j % 2 != 0) else 0.0
        i_min = math.floor((0.0 - ox - x_offset - tile_a_mm - g_half) / step_a)
        i_max = math.ceil((length_mm - ox - x_offset + g_half) / step_a)
        for i in range(i_min, i_max + 1):
            tx0 = ox + x_offset + i * step_a
            tx1 = tx0 + tile_a_mm
            if tx1 + g_half <= 0 or tx0 - g_half >= length_mm:
                continue
            tid += 1
            candidates.append(
                CandidateTile(
                    source_tile_id=tid,
                    tile_poly=box(tx0, ty0, tx1, ty1),
                    cell_poly=box(tx0 - g_half, ty0 - g_half, tx1 + g_half, ty1 + g_half),
                )
            )
    return candidates, est_cols, est_rows


def _generate_diagonal_candidates(
    length_mm: int,
    width_mm: int,
    joint_mm: int,
    tile_a_mm: int,
    tile_b_mm: int,
    layout_origin: LayoutOriginType,
    max_tiles: int,
) -> tuple[list[CandidateTile], int, int]:
    step_a = tile_a_mm + joint_mm
    step_b = tile_b_mm + joint_mm
    g_half = joint_mm / 2.0

    pivot = (0.0, 0.0) if layout_origin == "bottom-left" else (length_mm / 2.0, width_mm / 2.0)
    surf = box(0, 0, length_mm, width_mm)
    # Inverse rotate surface by -45 deg around pivot to bound local (u, v) grid
    inv_surf = shapely_rotate(surf, -45.0, origin=pivot)
    minx, miny, maxx, maxy = inv_surf.bounds

    local_ox, local_oy = pivot if layout_origin == "bottom-left" else (pivot[0] - tile_a_mm / 2.0, pivot[1] - tile_b_mm / 2.0)
    i_min = math.floor((minx - local_ox - tile_a_mm - g_half) / step_a) - 1
    i_max = math.ceil((maxx - local_ox + g_half) / step_a) + 1
    j_min = math.floor((miny - local_oy - tile_b_mm - g_half) / step_b) - 1
    j_max = math.ceil((maxy - local_oy + g_half) / step_b) + 1

    n_cols = max(0, i_max - i_min + 1)
    n_rows = max(0, j_max - j_min + 1)
    if n_cols * n_rows > max_tiles * 3:
        raise GeometryLimitError(f"Surface tile count exceeds limit of {max_tiles} tiles per surface")

    candidates: list[CandidateTile] = []
    tid = 0
    for i in range(i_min, i_max + 1):
        u0 = local_ox + i * step_a
        u1 = u0 + tile_a_mm
        for j in range(j_min, j_max + 1):
            v0 = local_oy + j * step_b
            v1 = v0 + tile_b_mm
            t_rot = shapely_rotate(box(u0, v0, u1, v1), 45.0, origin=pivot)
            c_rot = shapely_rotate(box(u0 - g_half, v0 - g_half, u1 + g_half, v1 + g_half), 45.0, origin=pivot)
            if not c_rot.intersects(surf):
                continue
            tid += 1
            candidates.append(CandidateTile(source_tile_id=tid, tile_poly=t_rot, cell_poly=c_rot))
    return candidates, n_cols, n_rows


def _generate_herringbone_candidates(
    length_mm: int,
    width_mm: int,
    joint_mm: int,
    tile_a_mm: int,
    tile_b_mm: int,
    direction: ResolvedDirection,
    layout_origin: LayoutOriginType,
    max_tiles: int,
) -> tuple[list[CandidateTile], int, int]:
    # Use long side as a and short side as b; direction="rotated" rotates pattern 90 deg
    long_side = max(tile_a_mm, tile_b_mm)
    short_side = min(tile_a_mm, tile_b_mm)
    a = float(long_side)
    b = float(short_side)
    g = float(joint_mm)
    g_half = g / 2.0

    # Lattice basis vectors: d1 = (b+g, b+g), d2 = (a+g, -(a+g))
    step = b + g
    braid = a + g
    d1x, d1y = step, step
    d2x, d2y = braid, -braid

    pivot = (0.0, 0.0) if layout_origin == "bottom-left" else (length_mm / 2.0, width_mm / 2.0)
    surf = box(0, 0, length_mm, width_mm)
    work_surf = shapely_rotate(surf, -90.0, origin=pivot) if direction == "rotated" else surf
    minx, miny, maxx, maxy = work_surf.bounds

    # Solve (x, y) = k * d1 + m * d2 + pivot for bounds of k, m
    # k = ((x - px)/step + (y - py)/step)/2 ... exact linear inverse:
    # u = x - px = k*step + m*braid; v = y - py = k*step - m*braid
    # => k = (u + v) / (2 * step), m = (u - v) / (2 * braid)
    corners = [(minx - a - g, miny - a - g), (maxx + a + g, miny - a - g), (minx - a - g, maxy + a + g), (maxx + a + g, maxy + a + g)]
    ks = [((cx - pivot[0]) + (cy - pivot[1])) / (2.0 * step) for cx, cy in corners]
    ms = [((cx - pivot[0]) - (cy - pivot[1])) / (2.0 * braid) for cx, cy in corners]

    k_min, k_max = math.floor(min(ks)) - 2, math.ceil(max(ks)) + 2
    m_min, m_max = math.floor(min(ms)) - 2, math.ceil(max(ms)) + 2

    est = max(0, (k_max - k_min + 1) * (m_max - m_min + 1) * 2)
    if est > max_tiles * 6:
        raise GeometryLimitError(f"Surface tile count exceeds limit of {max_tiles} tiles per surface")

    candidates: list[CandidateTile] = []
    tid = 0
    for k in range(k_min, k_max + 1):
        for m in range(m_min, m_max + 1):
            ox = pivot[0] + k * d1x + m * d2x
            oy = pivot[1] + k * d1y + m * d2y

            # Horizontal tile H: [ox, ox + a] x [oy, oy + b]
            h_tile = box(ox, oy, ox + a, oy + b)
            h_cell = box(ox - g_half, oy - g_half, ox + a + g_half, oy + b + g_half)
            # Vertical tile V: [ox, ox + b] x [oy + step, oy + step + a]
            v_tile = box(ox, oy + step, ox + b, oy + step + a)
            v_cell = box(ox - g_half, oy + step - g_half, ox + b + g_half, oy + step + a + g_half)

            for t_p, c_p in ((h_tile, h_cell), (v_tile, v_cell)):
                if direction == "rotated":
                    t_p = shapely_rotate(t_p, 90.0, origin=pivot)
                    c_p = shapely_rotate(c_p, 90.0, origin=pivot)
                if c_p.intersects(surf):
                    tid += 1
                    candidates.append(CandidateTile(source_tile_id=tid, tile_poly=t_p, cell_poly=c_p))

    return candidates, max(0, k_max - k_min + 1), max(0, m_max - m_min + 1)


def _generate_chevron_candidates(
    length_mm: int,
    width_mm: int,
    joint_mm: int,
    tile_a_mm: int,
    tile_b_mm: int,
    direction: ResolvedDirection,
    layout_origin: LayoutOriginType,
    max_tiles: int,
) -> tuple[list[CandidateTile], int, int]:
    # Chevron piece: parallel long edges (a - b), perpendicular width b, 45 deg ends, overall length a.
    long_side = max(tile_a_mm, tile_b_mm)
    short_side = min(tile_a_mm, tile_b_mm)
    if long_side <= short_side:
        raise GeometryLimitError("Chevron pattern requires rectangular tiles with a > b and is disabled for square tiles.")

    a = float(long_side)
    b = float(short_side)
    g = float(joint_mm)
    g_half = g / 2.0
    g_v = g * SQRT2
    g_v_half = g_v / 2.0

    s = (a - b) / SQRT2
    v_end = b * SQRT2
    dx = s + g
    dy = v_end + g_v

    pivot = (0.0, 0.0) if layout_origin == "bottom-left" else (length_mm / 2.0, width_mm / 2.0)
    surf = box(0, 0, length_mm, width_mm)
    work_surf = shapely_rotate(surf, -90.0, origin=pivot) if direction == "rotated" else surf
    minx, miny, maxx, maxy = work_surf.bounds

    c_min = math.floor((minx - pivot[0] - dx) / dx) - 1
    c_max = math.ceil((maxx - pivot[0] + dx) / dx) + 1
    r_min = math.floor((miny - pivot[1] - s - dy) / dy) - 1
    r_max = math.ceil((maxy - pivot[1] + s + dy) / dy) + 1

    est = max(0, (c_max - c_min + 1) * (r_max - r_min + 1))
    if est > max_tiles * 3:
        raise GeometryLimitError(f"Surface tile count exceeds limit of {max_tiles} tiles per surface")

    candidates: list[CandidateTile] = []
    tid = 0
    for c in range(c_min, c_max + 1):
        x0 = pivot[0] + c * dx
        x1 = x0 + s
        even = (c % 2 == 0)
        for r in range(r_min, r_max + 1):
            y_base = pivot[1] + r * dy
            if even:
                t_poly = Polygon([
                    (x0, y_base),
                    (x1, y_base + s),
                    (x1, y_base + s + v_end),
                    (x0, y_base + v_end),
                ])
                c_poly = Polygon([
                    (x0 - g_half, y_base - g_half - g_v_half),
                    (x1 + g_half, y_base + s + g_half - g_v_half),
                    (x1 + g_half, y_base + s + g_half + v_end + g_v_half),
                    (x0 - g_half, y_base + v_end - g_half + g_v_half),
                ])
            else:
                t_poly = Polygon([
                    (x0, y_base + s),
                    (x1, y_base),
                    (x1, y_base + v_end),
                    (x0, y_base + s + v_end),
                ])
                c_poly = Polygon([
                    (x0 - g_half, y_base + s + g_half - g_v_half),
                    (x1 + g_half, y_base - g_half - g_v_half),
                    (x1 + g_half, y_base + v_end - g_half + g_v_half),
                    (x0 - g_half, y_base + s + g_half + v_end + g_v_half),
                ])

            if direction == "rotated":
                t_poly = shapely_rotate(t_poly, 90.0, origin=pivot)
                c_poly = shapely_rotate(c_poly, 90.0, origin=pivot)

            if c_poly.intersects(surf):
                tid += 1
                candidates.append(CandidateTile(source_tile_id=tid, tile_poly=t_poly, cell_poly=c_poly))

    return candidates, max(0, c_max - c_min + 1), max(0, r_max - r_min + 1)


def _evaluate_pattern_direction(
    length_mm: int,
    width_mm: int,
    joint_mm: int,
    product_length_mm: int,
    product_width_mm: int,
    pattern: PatternType,
    resolved_direction: ResolvedDirection,
    layout_origin: LayoutOriginType,
    openings: list[tuple[int, int, int, int]],
    max_tiles: int,
) -> SurfaceGeometryResult:
    if resolved_direction == "lengthwise":
        tile_a_mm, tile_b_mm = product_length_mm, product_width_mm
    else:
        tile_a_mm, tile_b_mm = product_width_mm, product_length_mm

    if pattern == "straight":
        candidates, n_len, n_wid = _generate_straight_candidates(
            length_mm, width_mm, joint_mm, tile_a_mm, tile_b_mm, layout_origin, max_tiles
        )
    elif pattern == "brick":
        candidates, n_len, n_wid = _generate_brick_candidates(
            length_mm, width_mm, joint_mm, tile_a_mm, tile_b_mm, layout_origin, max_tiles
        )
    elif pattern == "diagonal":
        candidates, n_len, n_wid = _generate_diagonal_candidates(
            length_mm, width_mm, joint_mm, tile_a_mm, tile_b_mm, layout_origin, max_tiles
        )
    elif pattern == "herringbone":
        candidates, n_len, n_wid = _generate_herringbone_candidates(
            length_mm, width_mm, joint_mm, tile_a_mm, tile_b_mm, resolved_direction, layout_origin, max_tiles
        )
    elif pattern == "chevron":
        candidates, n_len, n_wid = _generate_chevron_candidates(
            length_mm, width_mm, joint_mm, tile_a_mm, tile_b_mm, resolved_direction, layout_origin, max_tiles
        )
    else:
        raise GeometryLimitError(f"Unsupported pattern '{pattern}'")

    surface_rect = box(0, 0, length_mm, width_mm)
    if openings:
        opening_union = unary_union([box(ox0, oy0, ox1, oy1) for ox0, oy0, ox1, oy1 in openings])
        net_surface = surface_rect.difference(opening_union)
    else:
        net_surface = surface_rect

    kept_tiles: list[ClippedTilePolygon] = []
    clipped_cells: list[Polygon] = []
    full_count = 0
    total_tile_area = 0.0

    for cand in candidates:
        c_inter = cand.cell_poly.intersection(net_surface)
        c_polys = _extract_polygons(c_inter)
        clipped_cells.extend(c_polys)

        t_inter = cand.tile_poly.intersection(net_surface)
        t_polys = _extract_polygons(t_inter)
        if not t_polys:
            continue

        area_mm2 = sum(p.area for p in t_polys)
        if area_mm2 <= MIN_TILE_AREA_MM2:
            continue

        if len(kept_tiles) >= max_tiles:
            raise GeometryLimitError(f"Surface tile count exceeds limit of {max_tiles} tiles per surface")

        orig_area = cand.tile_poly.area
        has_holes = any(len(p.interiors) > 0 for p in t_polys)
        is_full = (len(t_polys) == 1) and (not has_holes) and (abs(area_mm2 - orig_area) <= FULL_AREA_EPSILON_MM2)
        if is_full:
            full_count += 1

        rings = [_round_ring(p.exterior.coords) for p in t_polys]
        holes = [[_round_ring(r.coords) for r in p.interiors] for p in t_polys]

        total_tile_area += area_mm2
        kept_tiles.append(
            ClippedTilePolygon(
                source_tile_id=cand.source_tile_id,
                status="full" if is_full else "cut",
                area_mm2=round(area_mm2, 3),
                rings=rings,
                holes=holes,
            )
        )

    tile_count_n = len(kept_tiles)
    return SurfaceGeometryResult(
        pattern=pattern,
        resolved_direction=resolved_direction,
        layout_origin=layout_origin,
        tile_a_mm=tile_a_mm,
        tile_b_mm=tile_b_mm,
        n_length=n_len,
        n_width=n_wid,
        tile_count_n=tile_count_n,
        full_tiles=full_count,
        cut_tiles=tile_count_n - full_count,
        tiles=kept_tiles,
        candidate_cells_clipped=clipped_cells,
        net_surface_area_mm2=net_surface.area,
        clipped_tile_area_mm2=round(total_tile_area, 3),
    )


def compute_surface_geometry(
    *,
    length_mm: int,
    width_mm: int,
    joint_mm: int,
    product_length_mm: int,
    product_width_mm: int,
    pattern: PatternType,
    direction: DirectionType,
    layout_origin: LayoutOriginType,
    openings: list[tuple[int, int, int, int]],
    max_surface_dimension_mm: int = 25000,
    max_tiles_per_surface: int = 2500,
) -> tuple[SurfaceGeometryResult, SurfaceGeometryResult, SurfaceGeometryResult]:
    """Return (selected_result, lengthwise_result, rotated_result) from the shared polygon engine."""
    if length_mm <= 0 or width_mm <= 0 or length_mm > max_surface_dimension_mm or width_mm > max_surface_dimension_mm:
        raise GeometryLimitError(
            f"Surface dimensions must be between 1 and {max_surface_dimension_mm} mm"
        )

    if product_length_mm == product_width_mm and pattern in {"brick", "herringbone", "chevron"}:
        raise GeometryLimitError(
            f"Pattern '{pattern}' is disabled for square tiles ({product_length_mm}x{product_width_mm} mm)"
        )

    lengthwise = _evaluate_pattern_direction(
        length_mm=length_mm,
        width_mm=width_mm,
        joint_mm=joint_mm,
        product_length_mm=product_length_mm,
        product_width_mm=product_width_mm,
        pattern=pattern,
        resolved_direction="lengthwise",
        layout_origin=layout_origin,
        openings=openings,
        max_tiles=max_tiles_per_surface,
    )

    if product_length_mm == product_width_mm and pattern in {"straight", "diagonal"}:
        rotated = SurfaceGeometryResult(
            pattern=lengthwise.pattern,
            resolved_direction="rotated",
            layout_origin=lengthwise.layout_origin,
            tile_a_mm=lengthwise.tile_b_mm,
            tile_b_mm=lengthwise.tile_a_mm,
            n_length=lengthwise.n_width,
            n_width=lengthwise.n_length,
            tile_count_n=lengthwise.tile_count_n,
            full_tiles=lengthwise.full_tiles,
            cut_tiles=lengthwise.cut_tiles,
            tiles=lengthwise.tiles,
            candidate_cells_clipped=lengthwise.candidate_cells_clipped,
            net_surface_area_mm2=lengthwise.net_surface_area_mm2,
            clipped_tile_area_mm2=lengthwise.clipped_tile_area_mm2,
        )
    else:
        rotated = _evaluate_pattern_direction(
            length_mm=length_mm,
            width_mm=width_mm,
            joint_mm=joint_mm,
            product_length_mm=product_length_mm,
            product_width_mm=product_width_mm,
            pattern=pattern,
            resolved_direction="rotated",
            layout_origin=layout_origin,
            openings=openings,
            max_tiles=max_tiles_per_surface,
        )

    if direction == "lengthwise":
        selected = lengthwise
    elif direction == "rotated":
        selected = rotated
    else:
        selected = rotated if rotated.tile_count_n < lengthwise.tile_count_n else lengthwise

    return selected, lengthwise, rotated
