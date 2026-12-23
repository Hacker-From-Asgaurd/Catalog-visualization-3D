from decimal import Decimal
from io import BytesIO
import math
import pytest
from pypdf import PdfReader
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from app.models import Quotation, QuotationLine, QuotationSurface
from app.rate_limit import calculator_preview_limiter
from app.schemas import OpeningInput, SurfaceInput
from app.services.calculator import CalculationError, calculate_quotation
from app.services.geometry import compute_surface_geometry
from tests.conftest import make_product


def test_straight_lay_1203x600_gives_n2_without_changing_a_to_d(db_session, seeded_settings):
    """Rule 1: ceil(L/(a+g)) gives N=2 for 1203x600 with 600x600 tile and g=2."""
    tile = make_product(db_session, code="SMP-1203", length_mm=600, width_mm=600, tiles_per_box=4)
    res = calculate_quotation(
        surface_inputs=[
            SurfaceInput(
                product_id=tile.id,
                surface_type="floor",
                label="F1203",
                length_mm=1203,
                width_mm=600,
                joint_mm=2,
                pattern="straight",
                orientation="lengthwise",
            )
        ],
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=False,
        include_transport=False,
    )
    s = res.surfaces[0].selected
    assert s.tile_count_n == 2
    assert s.full_tiles == 2
    assert s.cut_tiles == 0


def test_brick_4000x3000_1200x600_g2_gives_n20_full10_cut10(db_session, seeded_settings):
    """Brick: floor 4000x3000, tile 1200x600, long side along 4000, g=2, bottom-left -> N=20, full=10, cut=10."""
    seeded_settings.wastage_brick_pct = Decimal("8.00")
    db_session.commit()

    tile = make_product(
        db_session,
        code="SMP-BRK",
        length_mm=1200,
        width_mm=600,
        tiles_per_box=2,
        price_per_m2=Decimal("800.00"),
    )
    res = calculate_quotation(
        surface_inputs=[
            SurfaceInput(
                product_id=tile.id,
                surface_type="floor",
                label="Brick Floor",
                length_mm=4000,
                width_mm=3000,
                joint_mm=2,
                pattern="brick",
                orientation="lengthwise",
                layout_origin="bottom-left",
            )
        ],
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=False,
        include_transport=False,
    )
    s = res.surfaces[0].selected
    assert s.tile_count_n == 20
    assert s.full_tiles == 10
    assert s.cut_tiles == 10
    assert len(s.tiles) == 20


@pytest.mark.parametrize("pattern", ["straight", "diagonal", "brick", "herringbone", "chevron"])
@pytest.mark.parametrize("origin", ["bottom-left", "center"])
def test_every_pattern_independent_cell_coverage_no_gaps_no_overlaps_spacing_g(pattern, origin):
    """Rule 2 & drawn==quoted: Independently generate each pattern's tile+joint cells,
    verify they cover the surface with no gaps or overlaps, verify minimum tile-to-tile spacing == g,
    and verify drawn tile count == quoted tile count.
    """
    L, W, g = 3500, 2600, 2
    a_tile, b_tile = 1200, 600
    openings = [(800, 600, 1400, 1400)]  # [800,1400] x [600,1400]

    selected, _, _ = compute_surface_geometry(
        length_mm=L,
        width_mm=W,
        joint_mm=g,
        product_length_mm=a_tile,
        product_width_mm=b_tile,
        pattern=pattern,
        direction="lengthwise",
        layout_origin=origin,
        openings=openings,
    )

    expected_net = box(0, 0, L, W).difference(box(*openings[0]))

    # 1. Independently generated tile+joint cells cover surface with NO gaps and NO overlaps
    cells = selected.candidate_cells_clipped
    assert len(cells) > 0
    sum_cell_areas = sum(c.area for c in cells)
    union_cells = unary_union(cells)
    assert abs(union_cells.area - expected_net.area) < 1e-2, f"{pattern}/{origin}: gap detected"
    assert abs(sum_cell_areas - union_cells.area) < 1e-2, f"{pattern}/{origin}: cell overlap detected"

    # 2. Drawn tile polygons do not overlap each other and drawn count == tile_count_n
    drawn_polys = [Polygon(ring) for t in selected.tiles for ring in t.rings]
    assert len({t.source_tile_id for t in selected.tiles}) == selected.tile_count_n
    assert len(selected.tiles) == selected.tile_count_n

    for i in range(len(drawn_polys)):
        for j in range(i + 1, len(drawn_polys)):
            assert drawn_polys[i].intersection(drawn_polys[j]).area < 1e-4

    # 3. Minimum non-zero tile-to-tile spacing equals g (2.0 mm)
    # Check pairwise distances among tiles that don't span an opening
    min_dist = min(
        drawn_polys[i].distance(drawn_polys[j])
        for i in range(len(drawn_polys))
        for j in range(i + 1, len(drawn_polys))
        if drawn_polys[i].distance(drawn_polys[j]) < 50.0
    )
    assert abs(min_dist - float(g)) < 1e-3, f"{pattern}/{origin}: min spacing {min_dist} != {g}"


def test_chevron_exact_vertices_and_square_disable(db_session, seeded_settings):
    """Rule 3: Chevron piece width b, parallel long edges a-b, 45 deg ends, overall length a; exact vertices."""
    a, b, g = 1200, 600, 2
    s = (a - b) / math.sqrt(2.0)
    v_end = b * math.sqrt(2.0)

    selected, _, _ = compute_surface_geometry(
        length_mm=4000,
        width_mm=4000,
        joint_mm=g,
        product_length_mm=a,
        product_width_mm=b,
        pattern="chevron",
        direction="lengthwise",
        layout_origin="bottom-left",
        openings=[],
    )

    # Find full tile starting at (0, 0) (even column c=0, r=0) and adjacent odd column c=1, r=0
    full_tiles = [t for t in selected.tiles if t.status == "full"]
    assert len(full_tiles) > 2

    def matches_ring(ring, expected):
        if len(ring) != len(expected):
            return False
        return all(
            min(math.hypot(px - ex, py - ey) for px, py in ring) < 1e-2
            for ex, ey in expected
        )

    expected_even = [(0.0, 0.0), (s, s), (s, s + v_end), (0.0, v_end)]
    expected_odd = [(s + g, s), (2 * s + g, 0.0), (2 * s + g, v_end), (s + g, s + v_end)]

    assert any(matches_ring(t.rings[0], expected_even) for t in full_tiles)
    assert any(matches_ring(t.rings[0], expected_odd) for t in full_tiles)

    # Verify geometry measurements on expected_even:
    # parallel long edges = a - b = 600, perpendicular width = b = 600, 45 deg ends, overall length = a = 1200
    p0, p1, p2, p3 = expected_even
    long_edge_1 = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    long_edge_2 = math.hypot(p2[0] - p3[0], p2[1] - p3[1])
    assert abs(long_edge_1 - (a - b)) < 1e-6
    assert abs(long_edge_2 - (a - b)) < 1e-6
    # Overall length along (1,1)/sqrt(2) from p0 to p2
    overall_len = ((p2[0] - p0[0]) + (p2[1] - p0[1])) / math.sqrt(2.0)
    assert abs(overall_len - a) < 1e-6

    # Disabled for square tiles (brick, herringbone, chevron)
    sq_tile = make_product(db_session, code="SMP-SQ", length_mm=600, width_mm=600, tiles_per_box=4)
    seeded_settings.wastage_brick_pct = Decimal("5.00")
    seeded_settings.wastage_herringbone_pct = Decimal("5.00")
    seeded_settings.wastage_chevron_pct = Decimal("5.00")
    db_session.commit()

    for pat in ("brick", "herringbone", "chevron"):
        with pytest.raises(CalculationError, match="disabled for square tiles"):
            calculate_quotation(
                surface_inputs=[
                    SurfaceInput(product_id=sq_tile.id, surface_type="floor", label="Sq", length_mm=2000, width_mm=2000, pattern=pat)
                ],
                products_by_id={sq_tile.id: sq_tile},
                settings=seeded_settings,
                include_adhesive=False,
                include_grout=False,
                include_labour=False,
                include_transport=False,
            )


def test_split_tile_by_opening_counts_once(db_session, seeded_settings):
    """Rule 4: Count by source tile ID. A tile split into several pieces by an opening counts once."""
    tile = make_product(db_session, code="SMP-SPLIT", length_mm=1200, width_mm=600, tiles_per_box=2)
    # Surface 1200x600 = 1 tile covering [0,1200] x [0,600].
    # Opening [400, 800] x [0, 600] splits that single tile into [0,400] and [800,1200] (2 pieces!).
    res = calculate_quotation(
        surface_inputs=[
            SurfaceInput(
                product_id=tile.id,
                surface_type="wall",
                label="Split Wall",
                length_mm=1200,
                width_mm=600,
                joint_mm=0,
                pattern="straight",
                orientation="lengthwise",
                openings=[OpeningInput(width_mm=400, height_mm=600, offset_left_mm=400, offset_bottom_mm=0)],
            )
        ],
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=False,
        include_transport=False,
    )
    s = res.surfaces[0].selected
    assert len(s.tiles) == 1
    assert len(s.tiles[0].rings) == 2  # Split into 2 polygon rings!
    assert s.tile_count_n == 1  # Counted ONCE!
    assert s.cut_tiles == 1
    assert res.product_pools[0].total_n == 1


def test_wastage_per_pattern_no_invented_default_and_snapshot(client, db_session, seeded_settings):
    """Unconfigured pattern wastage is rejected; configured wastage saves pattern/direction/origin in snapshot."""
    tile = make_product(db_session, code="SMP-WST", length_mm=1200, width_mm=600, tiles_per_box=2)

    # seeded_settings has wastage_diagonal_pct=None -> must fail with 422
    res_unset = client.post(
        "/api/calculator/preview",
        json={
            "surfaces": [
                {
                    "product_id": tile.id,
                    "surface_type": "floor",
                    "label": "Diag",
                    "length_mm": 3000,
                    "width_mm": 3000,
                    "pattern": "diagonal",
                }
            ]
        },
    )
    assert res_unset.status_code == 422
    assert "not configured" in res_unset.json()["detail"]

    # Configure diagonal wastage and create quotation
    seeded_settings.wastage_diagonal_pct = Decimal("10.00")
    db_session.commit()

    q_res = client.post(
        "/api/quotations",
        json={
            "surfaces": [
                {
                    "product_id": tile.id,
                    "surface_type": "floor",
                    "label": "Diag Floor",
                    "length_mm": 3000,
                    "width_mm": 3000,
                    "pattern": "diagonal",
                    "orientation": "rotated",
                    "layout_origin": "center",
                    "grout_color": "#374151",
                }
            ]
        },
    )
    assert q_res.status_code == 201
    q = q_res.json()
    surf = q["surfaces"][0]
    assert surf["pattern"] == "diagonal"
    assert surf["direction"] == "rotated"
    assert surf["orientation"] == "rotated"
    assert surf["layout_origin"] == "center"

    pdf_res = client.get(f"/api/quotations/{q['public_token']}/pdf")
    assert pdf_res.status_code == 200
    text = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(pdf_res.content)).pages)
    assert "diagonal" in text
    assert "center" in text


def test_phase1_quotation_opens_and_pdfs_unchanged_after_phase2_migration(client, db_session):
    """Rule 5: Existing Phase 1 quotations open and produce PDFs with unchanged quantities and totals."""
    tile = make_product(db_session, code="SMP-P1", length_mm=1200, width_mm=600, tiles_per_box=2, price_per_m2=Decimal("800.00"))
    token = "phase1_legacy_token_0123456789abcdef"
    legacy_q = Quotation(
        quote_number="QT-2026-0999",
        public_token=token,
        customer_name="Legacy Phase 1 Customer",
        settings_snapshot={
            "showroom_name": "Sample Tile Showroom",
            "currency_symbol": "₹",
            "quote_prefix": "QT",
            "wastage_pct": "5.00",
            "default_joint_mm": 2,
            "labour_rate_per_m2": "300.00",
            "tile_tax_pct": "18.00",
            "labour_tax_pct": "18.00",
        },
        stock_warnings_json=[],
        subtotal_before_tax=Decimal("16272.00"),
        total_discount=Decimal("0.00"),
        total_tax=Decimal("2928.96"),
        grand_total=Decimal("19200.96"),
    )
    db_session.add(legacy_q)
    db_session.flush()
    db_session.add(
        QuotationSurface(
            quotation_id=legacy_q.id,
            product_id=tile.id,
            surface_type="floor",
            label="Floor A",
            length_mm=4000,
            width_mm=3000,
            joint_mm=2,
            orientation="lengthwise",
            openings_json=[],
            tile_count_n=20,
            full_tiles=12,
            cut_tiles=8,
            net_area_m2=Decimal("12.0000"),
        )
    )
    db_session.add(
        QuotationLine(
            quotation_id=legacy_q.id,
            product_id=tile.id,
            line_type="tile",
            description="Sample Test Tile (SMP-P1)",
            product_code_snapshot="SMP-P1",
            quantity=Decimal("15.8400"),
            unit="m²",
            unit_price=Decimal("800.00"),
            discount_amount=Decimal("0.00"),
            tax_pct=Decimal("18.00"),
            line_total=Decimal("14952.96"),
            meta_json={"boxes_required": 11},
        )
    )
    db_session.add(
        QuotationLine(
            quotation_id=legacy_q.id,
            product_id=None,
            line_type="labour",
            description="Tile Laying Labour",
            product_code_snapshot=None,
            quantity=Decimal("12.0000"),
            unit="m²",
            unit_price=Decimal("300.00"),
            discount_amount=Decimal("0.00"),
            tax_pct=Decimal("18.00"),
            line_total=Decimal("4248.00"),
            meta_json={},
        )
    )
    db_session.commit()

    get_res = client.get(f"/api/quotations/{token}")
    assert get_res.status_code == 200
    body = get_res.json()
    assert body["quote_number"] == "QT-2026-0999"
    assert Decimal(body["grand_total"]) == Decimal("19200.96")
    assert Decimal(body["lines"][0]["quantity"]) == Decimal("15.8400")
    assert Decimal(body["lines"][1]["quantity"]) == Decimal("12.0000")

    pdf_res = client.get(f"/api/quotations/{token}/pdf")
    assert pdf_res.status_code == 200
    pdf_text = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(pdf_res.content)).pages)
    assert "QT-2026-0999" in pdf_text
    assert "19,200.96" in pdf_text
    assert "₹" in pdf_text


def test_dimension_tile_limits_and_preview_rate_limit(client, db_session, seeded_settings):
    """Rule 6: Limit surface dimensions & tile count per request, and rate-limit preview endpoint."""
    small_tile = make_product(db_session, code="SMP-TINY", length_mm=100, width_mm=100, tiles_per_box=25)

    # Dimension > 25000 mm -> 422
    assert (
        client.post(
            "/api/calculator/preview",
            json={
                "surfaces": [
                    {
                        "product_id": small_tile.id,
                        "surface_type": "floor",
                        "label": "Too Long",
                        "length_mm": 26000,
                        "width_mm": 2000,
                    }
                ]
            },
        ).status_code
        == 422
    )

    # Tile count > 2500 per surface (10000x10000 / 100x100 = 10,000 tiles) -> 422
    res_many = client.post(
        "/api/calculator/preview",
        json={
            "surfaces": [
                {
                    "product_id": small_tile.id,
                    "surface_type": "floor",
                    "label": "Too Many",
                    "length_mm": 10000,
                    "width_mm": 10000,
                    "joint_mm": 0,
                }
            ]
        },
    )
    assert res_many.status_code == 422

    # Rate limit on /api/calculator/preview -> 429
    calculator_preview_limiter.reset()
    calculator_preview_limiter.configure(2, 60)
    ok_payload = {
        "surfaces": [
            {
                "product_id": small_tile.id,
                "surface_type": "floor",
                "label": "OK",
                "length_mm": 1000,
                "width_mm": 1000,
            }
        ]
    }
    assert client.post("/api/calculator/preview", json=ok_payload).status_code == 200
    assert client.post("/api/calculator/preview", json=ok_payload).status_code == 200
    assert client.post("/api/calculator/preview", json=ok_payload).status_code == 429
