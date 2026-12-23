from decimal import Decimal
from io import BytesIO
import pytest
from pypdf import PdfReader
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from app.schemas import (
    BorderedFloorInput,
    RoomInput,
    SkirtingDoorInput,
    SkirtingInput,
    SkirtingWallSegmentInput,
    StaircaseInput,
    SurfaceInput,
)
from app.services.calculator import CalculationError, calculate_quotation
from tests.conftest import make_product


def _enable_phase3a_settings(settings, db_session):
    settings.wastage_skirting_pct = Decimal("5.00")
    settings.cutting_kerf_mm = 3
    settings.skirting_labour_rate_per_m = Decimal("120.00")
    settings.staircase_labour_rate_per_m2 = Decimal("400.00")
    db_session.commit()
    return settings


def test_two_rooms_sharing_product_pooled_and_subtotals(db_session, seeded_settings):
    """Hand-calculated Case 1: Two 4000x3000 rooms sharing 1200x600 tile -> N=40, boxes=21, total=37042.56."""
    _enable_phase3a_settings(seeded_settings, db_session)
    tile = make_product(
        db_session,
        code="SMP-R1206",
        length_mm=1200,
        width_mm=600,
        tiles_per_box=2,
        price_per_m2=Decimal("800.00"),
        stock_boxes=100,
    )

    rooms = [
        RoomInput(
            name="Room 1",
            room_type="interior",
            surfaces=[
                SurfaceInput(
                    product_id=tile.id,
                    surface_type="floor",
                    label="Floor 1",
                    length_mm=4000,
                    width_mm=3000,
                    joint_mm=2,
                    orientation="lengthwise",
                )
            ],
        ),
        RoomInput(
            name="Room 2",
            room_type="interior",
            surfaces=[
                SurfaceInput(
                    product_id=tile.id,
                    surface_type="floor",
                    label="Floor 2",
                    length_mm=4000,
                    width_mm=3000,
                    joint_mm=2,
                    orientation="lengthwise",
                )
            ],
        ),
    ]

    res = calculate_quotation(
        rooms_input=rooms,
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=True,
        include_transport=False,
    )

    pool = res.product_pools[0]
    assert pool.total_n == 40
    assert pool.required_tiles == 42
    assert pool.boxes_required == 21
    assert pool.billed_area_m2 == Decimal("30.24")

    assert len(res.rooms) == 2
    assert res.rooms[0].subtotal_amount == Decimal("18521.28")
    assert res.rooms[1].subtotal_amount == Decimal("18521.28")
    assert res.rooms_total + res.project_lines_total == res.grand_total
    assert res.grand_total == Decimal("37042.56")


def test_staircase_hand_calculated_total(db_session, seeded_settings):
    """Hand-calculated Case 2: Staircase 12 steps 1200mm wide, tread 300, riser 150 -> grand_total=13678.56."""
    _enable_phase3a_settings(seeded_settings, db_session)
    tread_tile = make_product(
        db_session,
        code="SMP-TRD",
        length_mm=1200,
        width_mm=300,
        tiles_per_box=4,
        price_per_m2=Decimal("1000.00"),
    )
    riser_tile = make_product(
        db_session,
        code="SMP-RSR",
        length_mm=600,
        width_mm=300,
        tiles_per_box=6,
        price_per_m2=Decimal("600.00"),
    )

    rooms = [
        RoomInput(
            name="Staircase Hall",
            room_type="interior",
            staircases=[
                StaircaseInput(
                    label="Main Stairs",
                    step_count=12,
                    step_width_mm=1200,
                    tread_depth_mm=300,
                    riser_height_mm=150,
                    tread_product_id=tread_tile.id,
                    tread_joint_mm=2,
                    tread_orientation="lengthwise",
                    riser_product_id=riser_tile.id,
                    riser_joint_mm=2,
                    riser_orientation="lengthwise",
                )
            ],
        )
    ]

    res = calculate_quotation(
        rooms_input=rooms,
        products_by_id={tread_tile.id: tread_tile, riser_tile.id: riser_tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=True,
        include_transport=False,
    )

    pools = {p.product.code: p for p in res.product_pools}
    assert pools["SMP-TRD"].total_n == 12
    assert pools["SMP-TRD"].required_tiles == 13
    assert pools["SMP-TRD"].boxes_required == 4
    assert pools["SMP-TRD"].billed_area_m2 == Decimal("5.76")

    assert pools["SMP-RSR"].total_n == 24
    assert pools["SMP-RSR"].required_tiles == 26
    assert pools["SMP-RSR"].boxes_required == 5
    assert pools["SMP-RSR"].billed_area_m2 == Decimal("5.40")

    lines_by_type = {}
    for ln in res.lines:
        lines_by_type.setdefault(ln.line_type, []).append(ln)

    tile_totals = {ln.product_code_snapshot: ln.line_total for ln in lines_by_type["tile"]}
    assert tile_totals["SMP-TRD"] == Decimal("6796.80")
    assert tile_totals["SMP-RSR"] == Decimal("3823.20")
    assert lines_by_type["labour"][0].line_total == Decimal("3058.56")
    assert res.grand_total == Decimal("13678.56")


def test_skirting_with_door_and_wall_segment_validation(db_session, seeded_settings, client):
    """Hand-calculated Case 3: Skirting 4000x3000 with 900 door -> 23 strips, 5 source tiles, 2 boxes, total=4063.92."""
    _enable_phase3a_settings(seeded_settings, db_session)
    tile = make_product(
        db_session,
        code="SMP-SK600",
        length_mm=600,
        width_mm=600,
        tiles_per_box=4,
        price_per_m2=Decimal("650.00"),
    )

    rooms = [
        RoomInput(
            name="Bedroom",
            room_type="interior",
            skirtings=[
                SkirtingInput(
                    label="Perimeter Skirting",
                    product_id=tile.id,
                    height_mm=100,
                    joint_mm=2,
                    wall_segments=[
                        SkirtingWallSegmentInput(
                            label="Door Wall",
                            length_mm=4000,
                            doors=[SkirtingDoorInput(offset_mm=0, width_mm=900)],
                        ),
                        SkirtingWallSegmentInput(label="Opposite Wall", length_mm=4000, doors=[]),
                        SkirtingWallSegmentInput(label="Left Wall", length_mm=3000, doors=[]),
                        SkirtingWallSegmentInput(label="Right Wall", length_mm=3000, doors=[]),
                    ],
                )
            ],
        )
    ]

    res = calculate_quotation(
        rooms_input=rooms,
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=True,
        include_transport=False,
    )

    pool = res.product_pools[0]
    assert pool.total_n == 5
    assert pool.required_tiles == 6
    assert pool.boxes_required == 2
    assert pool.billed_area_m2 == Decimal("2.88")
    assert res.surfaces[0].extra_meta["strips_per_tile"] == 5
    assert res.surfaces[0].extra_meta["total_strips"] == 23

    tile_line = next(l for l in res.lines if l.line_type == "tile")
    labour_line = next(l for l in res.lines if l.line_type == "labour")
    assert tile_line.line_total == Decimal("2208.96")
    assert labour_line.line_total == Decimal("1854.96")
    assert res.grand_total == Decimal("4063.92")

    # Door overlapping or extending outside wall must return 422
    bad_overlap = {
        "rooms": [
            {
                "name": "Bad Doors",
                "room_type": "interior",
                "skirtings": [
                    {
                        "label": "SK",
                        "product_id": tile.id,
                        "height_mm": 100,
                        "wall_segments": [
                            {
                                "label": "W1",
                                "length_mm": 4000,
                                "doors": [
                                    {"offset_mm": 200, "width_mm": 900},
                                    {"offset_mm": 1000, "width_mm": 800},
                                ],
                            }
                        ],
                    }
                ],
            }
        ]
    }
    resp_overlap = client.post("/api/calculator/preview", json=bad_overlap)
    assert resp_overlap.status_code == 422

    bad_oob = {
        "rooms": [
            {
                "name": "OOB Door",
                "room_type": "interior",
                "skirtings": [
                    {
                        "label": "SK",
                        "product_id": tile.id,
                        "height_mm": 100,
                        "wall_segments": [
                            {
                                "label": "W1",
                                "length_mm": 3000,
                                "doors": [{"offset_mm": 2500, "width_mm": 900}],
                            }
                        ],
                    }
                ],
            }
        ]
    }
    resp_oob = client.post("/api/calculator/preview", json=bad_oob)
    assert resp_oob.status_code == 422


def test_skirting_cut_across_short_side_and_floor_skirting_pooling(db_session, seeded_settings):
    """Rule 3 & 6: Strip length is tile long side (cut across short side), and pool across floor + skirting."""
    _enable_phase3a_settings(seeded_settings, db_session)
    seeded_settings.wastage_skirting_pct = Decimal("10.00")
    db_session.commit()

    # Rectangular tile 1200x600: strip_length=1200, cut across 600 with h=100, kerf=3 -> (600+3)//103 = 5
    rect_tile = make_product(db_session, code="SMP-RECT-SK", length_mm=1200, width_mm=600, tiles_per_box=2)
    res_rect = calculate_quotation(
        rooms_input=[
            RoomInput(
                name="Rect Room",
                room_type="interior",
                skirtings=[
                    SkirtingInput(
                        label="Rect Skirting",
                        product_id=rect_tile.id,
                        height_mm=100,
                        joint_mm=2,
                        wall_segments=[SkirtingWallSegmentInput(label="W1", length_mm=3000, doors=[])],
                    )
                ],
            )
        ],
        products_by_id={rect_tile.id: rect_tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=False,
        include_transport=False,
    )
    assert res_rect.surfaces[0].extra_meta["strip_length_mm"] == 1200
    assert res_rect.surfaces[0].extra_meta["tile_short_side_mm"] == 600
    assert res_rect.surfaces[0].extra_meta["strips_per_tile"] == 5

    # Floor + Skirting sharing 600x600 tile: floor=35 (5% -> 36.75), skirting=5 source tiles (10% -> 5.50)
    # Unpooled: ceil(36.75)=37 (10 boxes) + ceil(5.50)=6 (2 boxes) = 12 boxes
    # Pooled: ceil(36.75 + 5.50) = ceil(42.25) = 43 -> ceil(43/4) = 11 boxes
    sq_tile = make_product(db_session, code="SMP-POOL-SK", length_mm=600, width_mm=600, tiles_per_box=4)
    res_pool = calculate_quotation(
        rooms_input=[
            RoomInput(
                name="Pooled Room",
                room_type="interior",
                surfaces=[
                    SurfaceInput(
                        product_id=sq_tile.id,
                        surface_type="floor",
                        label="Main Floor",
                        length_mm=4000,
                        width_mm=3000,
                        joint_mm=2,
                        orientation="lengthwise",
                    )
                ],
                skirtings=[
                    SkirtingInput(
                        label="Perimeter Skirting",
                        product_id=sq_tile.id,
                        height_mm=100,
                        joint_mm=2,
                        wall_segments=[
                            SkirtingWallSegmentInput(
                                label="W1",
                                length_mm=4000,
                                doors=[SkirtingDoorInput(offset_mm=0, width_mm=900)],
                            ),
                            SkirtingWallSegmentInput(label="W2", length_mm=4000, doors=[]),
                            SkirtingWallSegmentInput(label="W3", length_mm=3000, doors=[]),
                            SkirtingWallSegmentInput(label="W4", length_mm=3000, doors=[]),
                        ],
                    )
                ],
            )
        ],
        products_by_id={sq_tile.id: sq_tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=False,
        include_transport=False,
    )
    pool = res_pool.product_pools[0]
    assert pool.total_n == 40
    assert pool.required_tiles == 43
    assert pool.boxes_required == 11


def test_border_with_corners_total_validation_coverage_and_grout(db_session, seeded_settings, client):
    """Hand-calculated Case 4 + Rule 1 & 2:
    Bordered floor 4000x3000 with corners -> total=16708.80, coverage with/without corners,
    corner size 422 validation, and parent-area labour/adhesive + exact grout verification.
    """
    _enable_phase3a_settings(seeded_settings, db_session)
    corner_tile = make_product(
        db_session,
        code="SMP-COR200",
        length_mm=200,
        width_mm=200,
        tiles_per_box=10,
        price_per_m2=Decimal("1200.00"),
    )
    bad_corner = make_product(
        db_session,
        code="SMP-BADCOR",
        length_mm=300,
        width_mm=200,
        tiles_per_box=10,
        price_per_m2=Decimal("1200.00"),
    )
    border_tile = make_product(
        db_session,
        code="SMP-BOR602",
        length_mm=600,
        width_mm=200,
        tiles_per_box=8,
        price_per_m2=Decimal("900.00"),
    )
    field_tile = make_product(
        db_session,
        code="SMP-FLD600",
        length_mm=600,
        width_mm=600,
        tiles_per_box=4,
        price_per_m2=Decimal("650.00"),
    )

    # 1. Exact total for Case 4 (accessories & transport off, labour on)
    bf_with_corners = BorderedFloorInput(
        label="Hall Floor",
        length_mm=4000,
        width_mm=3000,
        product_id=field_tile.id,
        field_joint_mm=2,
        border_product_id=border_tile.id,
        border_joint_mm=2,
        corner_product_id=corner_tile.id,
    )
    prods = {
        corner_tile.id: corner_tile,
        border_tile.id: border_tile,
        field_tile.id: field_tile,
    }
    res = calculate_quotation(
        rooms_input=[RoomInput(name="Hall", room_type="interior", bordered_floors=[bf_with_corners])],
        products_by_id=prods,
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=True,
        include_transport=False,
    )

    pools = {p.product.code: p for p in res.product_pools}
    assert pools["SMP-COR200"].total_n == 4
    assert pools["SMP-COR200"].boxes_required == 1
    assert pools["SMP-BOR602"].total_n == 22
    assert pools["SMP-BOR602"].boxes_required == 3
    assert pools["SMP-FLD600"].total_n == 30
    assert pools["SMP-FLD600"].boxes_required == 8

    assert res.total_net_area_m2 == Decimal("12.00")
    assert res.grand_total == Decimal("16708.80")

    # 2. Corner size validation -> 422 via API
    bad_resp = client.post(
        "/api/calculator/preview",
        json={
            "rooms": [
                {
                    "name": "Hall",
                    "room_type": "interior",
                    "bordered_floors": [
                        {
                            "label": "Bad Corner Floor",
                            "length_mm": 4000,
                            "width_mm": 3000,
                            "product_id": field_tile.id,
                            "border_product_id": border_tile.id,
                            "corner_product_id": bad_corner.id,
                        }
                    ],
                }
            ]
        },
    )
    assert bad_resp.status_code == 422

    # 3. Independent coverage test (with corners AND without corners)
    L, W, B, g = 4000, 3000, 200, 2
    bf_without_corners = BorderedFloorInput(
        label="No Corner Floor",
        length_mm=L,
        width_mm=W,
        product_id=field_tile.id,
        field_joint_mm=g,
        border_product_id=border_tile.id,
        border_joint_mm=g,
        corner_product_id=None,
    )
    for label_case, bf_in in [("with_corners", bf_with_corners), ("without_corners", bf_without_corners)]:
        calc_cov = calculate_quotation(
            rooms_input=[RoomInput(name="Cov", room_type="interior", bordered_floors=[bf_in])],
            products_by_id=prods,
            settings=seeded_settings,
            include_adhesive=True,
            include_grout=True,
            include_labour=True,
            include_transport=False,
        )
        # Drawn tile polygons across all 9 / 5 pieces must not overlap
        drawn_polys = [Polygon(ring) for s in calc_cov.surfaces for t in s.selected.tiles for ring in t.rings]
        for i in range(len(drawn_polys)):
            for j in range(i + 1, len(drawn_polys)):
                assert drawn_polys[i].intersection(drawn_polys[j]).area < 1e-4, f"{label_case} tile overlap"

        # Sub-surface tile+joint cells + explicit seam joint strips must tile L x W with zero gaps/overlaps
        sub_cells = [cell for s in calc_cov.surfaces for cell in s.selected.candidate_cells_clipped]
        # Build exact geometric complement strips for the 2 mm seams between border, corners, and field
        seam_union_boxes = [
            box(B + g, B, L - B - g, B + g),
            box(B + g, W - B - g, L - B - g, W - B),
            box(0, B, B, B + g),
            box(L - B, B, L, B + g),
            box(0, W - B - g, B, W - B),
            box(L - B, W - B - g, L, W - B),
            *(
                [
                    box(B, 0, B + g, W),
                    box(L - B - g, 0, L - B, W),
                ]
                if label_case == "with_corners"
                else [
                    box(B, B, B + g, W - B),
                    box(L - B - g, B, L - B, W - B),
                ]
            ),
        ]
        all_cells = sub_cells + seam_union_boxes
        sum_area = sum(c.area for c in all_cells)
        union_all = unary_union(all_cells)
        assert abs(union_all.area - (L * W)) < 1e-1, f"{label_case}: coverage gap"
        assert abs(sum_area - union_all.area) < 1e-1, f"{label_case}: cell overlap"

    # 4. Labour & adhesive use parent area 12.00 m2 + grout includes per-piece grout + seam grout
    res_mat = calculate_quotation(
        rooms_input=[RoomInput(name="Hall", room_type="interior", bordered_floors=[bf_with_corners])],
        products_by_id=prods,
        settings=seeded_settings,
        include_adhesive=True,
        include_grout=True,
        include_labour=True,
        include_transport=False,
    )
    # Adhesive: parent area = 12.00 m2 * 4.5 = 54.000 kg -> ceil(54 / 20) = 3 packs
    assert res_mat.adhesive_kg == Decimal("54.000")
    assert res_mat.adhesive_packs == 3
    # Labour uses parent floor 12.00 m2 (300 * 12 * 1.18 = 4248.00)
    labour_line = next(l for l in res_mat.lines if l.line_type == "labour")
    assert labour_line.quantity == Decimal("12.00")
    assert labour_line.line_total == Decimal("4248.00")

    # Grout: per-piece grout + seam grout ((12_000_000 - sum_sub_areas) / 1e6) * 8 * 1.6
    # Verify total grout kg strictly exceeds naive sum of sub-pieces (because seam grout > 0)
    sub_grout_only = sum(
        (
            Decimal(s.length_mm * s.width_mm) / Decimal(1_000_000)
            * (Decimal(s.selected.tile_a_mm + s.selected.tile_b_mm) / Decimal(s.selected.tile_a_mm * s.selected.tile_b_mm))
            * Decimal(s.joint_mm)
            * Decimal(seeded_settings.grout_depth_mm)
            * Decimal(seeded_settings.grout_density_kg_dm3)
        )
        for s in res_mat.surfaces
    )
    sub_area_sum_mm2 = sum(s.length_mm * s.width_mm for s in res_mat.surfaces)
    seam_mm2 = 12_000_000 - sub_area_sum_mm2
    expected_seam_grout = (Decimal(seam_mm2) / Decimal(1_000_000)) * Decimal("8") * Decimal("1.600")
    assert seam_mm2 > 0
    assert abs(res_mat.grout_kg - (sub_grout_only + expected_seam_grout).quantize(Decimal("0.001"))) <= Decimal("0.002")


def test_room_subtotals_largest_remainder_and_project_lines(db_session, seeded_settings):
    """Rule 5: Odd-cent splits across 3 rooms reconcile exactly: sum(room subtotals) + project_lines == grand_total."""
    _enable_phase3a_settings(seeded_settings, db_session)
    tile = make_product(
        db_session,
        code="SMP-LRM",
        length_mm=600,
        width_mm=600,
        tiles_per_box=4,
        price_per_m2=Decimal("777.00"),
    )

    rooms = [
        RoomInput(
            name=f"Room {i}",
            room_type="interior",
            surfaces=[
                SurfaceInput(
                    product_id=tile.id,
                    surface_type="floor",
                    label=f"Floor {i}",
                    length_mm=1800,
                    width_mm=1800,
                    joint_mm=2,
                )
            ],
        )
        for i in range(1, 4)
    ]

    res = calculate_quotation(
        rooms_input=rooms,
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=True,
        include_grout=True,
        include_labour=True,
        include_transport=True,
    )

    assert len(res.rooms) == 3
    assert {l.line_type for l in res.project_lines} == {"adhesive", "grout", "transport"}
    assert sum(r.subtotal_amount for r in res.rooms) == res.rooms_total
    assert sum(l.line_total for l in res.project_lines) == res.project_lines_total
    assert res.rooms_total + res.project_lines_total == res.grand_total


def test_suitability_flags_and_missing_phase3a_settings_rejected(db_session, seeded_settings, client):
    """Rule 4 & admin rate rule: suitable_parking/suitable_exterior default false -> 422 when unsuitable; no invented defaults."""
    plain = make_product(db_session, code="SMP-PLAIN", length_mm=600, width_mm=600)
    parking_ok = make_product(db_session, code="SMP-PRK", length_mm=400, width_mm=400)
    parking_ok.suitable_parking = True
    ext_ok = make_product(db_session, code="SMP-EXT", length_mm=600, width_mm=300)
    ext_ok.suitable_exterior = True
    db_session.commit()

    assert plain.suitable_parking is False
    assert plain.suitable_exterior is False

    # Filter endpoints return only matching products
    r_prk = client.get("/api/products", params={"suitable_parking": True})
    assert r_prk.status_code == 200
    assert [p["code"] for p in r_prk.json()["items"]] == ["SMP-PRK"]

    r_ext = client.get("/api/products", params={"suitable_exterior": True})
    assert r_ext.status_code == 200
    assert [p["code"] for p in r_ext.json()["items"]] == ["SMP-EXT"]

    # Unsuitable tile in parking or exterior_elevation -> 422
    bad_parking = client.post(
        "/api/calculator/preview",
        json={
            "rooms": [
                {
                    "name": "Driveway",
                    "room_type": "parking",
                    "surfaces": [
                        {
                            "product_id": plain.id,
                            "surface_type": "floor",
                            "label": "Driveway",
                            "length_mm": 4000,
                            "width_mm": 3000,
                        }
                    ],
                }
            ]
        },
    )
    assert bad_parking.status_code == 422

    ok_parking = client.post(
        "/api/calculator/preview",
        json={
            "rooms": [
                {
                    "name": "Driveway",
                    "room_type": "parking",
                    "surfaces": [
                        {
                            "product_id": parking_ok.id,
                            "surface_type": "floor",
                            "label": "Driveway",
                            "length_mm": 4000,
                            "width_mm": 3000,
                        }
                    ],
                }
            ]
        },
    )
    assert ok_parking.status_code == 200

    # Unset Phase 3A settings must reject staircase / skirting rather than inventing defaults
    bad_stair = client.post(
        "/api/calculator/preview",
        json={
            "rooms": [
                {
                    "name": "Stairs",
                    "room_type": "interior",
                    "staircases": [
                        {
                            "label": "Stair",
                            "step_count": 5,
                            "step_width_mm": 1000,
                            "tread_depth_mm": 300,
                            "riser_height_mm": 150,
                            "tread_product_id": plain.id,
                            "riser_product_id": plain.id,
                        }
                    ],
                }
            ],
            "include_labour": True,
        },
    )
    assert bad_stair.status_code == 422


def test_multiroom_quotation_persistence_pdf_and_legacy_surfaces_unchanged(db_session, seeded_settings, client):
    """Persist multi-room quote + verify PDF room subtotals + verify legacy Phase 1/2 quote unchanged."""
    _enable_phase3a_settings(seeded_settings, db_session)
    tile = make_product(db_session, code="SMP-Q3A", length_mm=1200, width_mm=600, tiles_per_box=2, price_per_m2=Decimal("800.00"))

    # Legacy single-surface Phase 1/2 payload
    legacy_resp = client.post(
        "/api/quotations",
        json={
            "surfaces": [
                {
                    "product_id": tile.id,
                    "surface_type": "floor",
                    "label": "Legacy",
                    "length_mm": 4000,
                    "width_mm": 3000,
                    "joint_mm": 2,
                    "orientation": "lengthwise",
                }
            ],
            "include_adhesive": False,
            "include_grout": False,
            "include_labour": True,
            "include_transport": False,
        },
    )
    assert legacy_resp.status_code == 201
    legacy_data = legacy_resp.json()
    assert Decimal(legacy_data["grand_total"]) == Decimal("19200.96")

    # Also verify pre-Phase-3A DB quotation row (no rooms rows) opens and produces PDF unchanged
    from app.models import Quotation, QuotationLine, QuotationSurface

    pre3a_q = Quotation(
        quote_number="QT-PRE3A-01",
        public_token="pre3a-fixed-token-value-12345",
        settings_snapshot={"showroom_name": "Sample", "currency_symbol": "₹"},
        stock_warnings_json=[],
        subtotal_before_tax=Decimal("16272.00"),
        total_discount=Decimal("0.00"),
        total_tax=Decimal("2928.96"),
        grand_total=Decimal("19200.96"),
    )
    db_session.add(pre3a_q)
    db_session.flush()
    db_session.add(
        QuotationSurface(
            quotation_id=pre3a_q.id,
            product_id=tile.id,
            surface_type="floor",
            label="Pre-3A Floor",
            length_mm=4000,
            width_mm=3000,
            joint_mm=2,
            orientation="lengthwise",
            openings_json=[],
            tile_count_n=20,
            full_tiles=12,
            cut_tiles=8,
            net_area_m2=Decimal("12.00"),
        )
    )
    db_session.add(
        QuotationLine(
            quotation_id=pre3a_q.id,
            line_type="tile",
            description="Sample Tile Line",
            product_id=tile.id,
            product_code_snapshot=tile.code,
            quantity=Decimal("15.84"),
            unit="m²",
            unit_price=Decimal("800.00"),
            discount_amount=Decimal("0.00"),
            tax_pct=Decimal("18.00"),
            line_total=Decimal("14952.96"),
            meta_json={},
        )
    )
    db_session.commit()

    pre_get = client.get("/api/quotations/pre3a-fixed-token-value-12345")
    assert pre_get.status_code == 200
    assert pre_get.json()["rooms"] == []
    assert Decimal(pre_get.json()["grand_total"]) == Decimal("19200.96")
    pre_pdf = client.get("/api/quotations/pre3a-fixed-token-value-12345/pdf")
    assert pre_pdf.status_code == 200
    assert b"%PDF" in pre_pdf.content[:16]

    # Multi-room Phase 3A quotation + PDF
    q3a_resp = client.post(
        "/api/quotations",
        json={
            "rooms": [
                {
                    "name": "Drawing Room",
                    "room_type": "interior",
                    "surfaces": [
                        {
                            "product_id": tile.id,
                            "surface_type": "floor",
                            "label": "Floor A",
                            "length_mm": 4000,
                            "width_mm": 3000,
                            "joint_mm": 2,
                            "orientation": "lengthwise",
                        }
                    ],
                },
                {
                    "name": "Dining Room",
                    "room_type": "interior",
                    "surfaces": [
                        {
                            "product_id": tile.id,
                            "surface_type": "floor",
                            "label": "Floor B",
                            "length_mm": 4000,
                            "width_mm": 3000,
                            "joint_mm": 2,
                            "orientation": "lengthwise",
                        }
                    ],
                },
            ],
            "include_adhesive": False,
            "include_grout": False,
            "include_labour": True,
            "include_transport": False,
        },
    )
    assert q3a_resp.status_code == 201
    q3a = q3a_resp.json()
    assert Decimal(q3a["grand_total"]) == Decimal("37042.56")
    assert len(q3a["rooms"]) == 2
    assert q3a["rooms"][0]["name"] == "Drawing Room"
    assert Decimal(q3a["rooms"][0]["subtotal_amount"]) == Decimal("18521.28")

    pdf_resp = client.get(f"/api/quotations/{q3a['public_token']}/pdf")
    assert pdf_resp.status_code == 200
    reader = PdfReader(BytesIO(pdf_resp.content))
    pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Drawing Room" in pdf_text
    assert "Dining Room" in pdf_text
    assert "37042.56" in pdf_text or "37,042.56" in pdf_text
