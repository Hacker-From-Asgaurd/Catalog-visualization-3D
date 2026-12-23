from decimal import Decimal
import pytest

from app.schemas import OpeningInput, SurfaceInput
from app.services.calculator import CalculationError, calculate_quotation
from tests.conftest import make_product


def test_required_case_a_floor_1200x600_no_accessories_or_transport(db_session, seeded_settings):
    """Test A: Floor 4000x3000, tile 1200x600 (1200 along 4000), g=2, wastage 5%,
    2 tiles/box, price 800/m2, labour 300/m2, tax 18%, adhesive/grout/transport disabled.
    Expect: N=20 (12 full, 8 cut), required=21, boxes=11, billed=15.84 m2, total=19200.96
    """
    tile = make_product(
        db_session,
        code="SMP-A",
        length_mm=1200,
        width_mm=600,
        tiles_per_box=2,
        price_per_m2=Decimal("800.00"),
    )
    surface = SurfaceInput(
        product_id=tile.id,
        surface_type="floor",
        label="Floor A",
        length_mm=4000,
        width_mm=3000,
        joint_mm=2,
        orientation="lengthwise",
    )
    result = calculate_quotation(
        surface_inputs=[surface],
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=True,
        include_transport=False,
    )

    s = result.surfaces[0].selected
    assert s.tile_count_n == 20
    assert s.full_tiles == 12
    assert s.cut_tiles == 8

    pool = result.product_pools[0]
    assert pool.required_tiles == 21
    assert pool.boxes_required == 11
    assert pool.billed_area_m2 == Decimal("15.8400")

    assert [l.line_type for l in result.lines] == ["tile", "labour"]
    assert result.grand_total == Decimal("19200.96")


def test_required_case_b_floor_1200x600_rotated(db_session, seeded_settings):
    """Test B: Same floor 4000x3000, tile rotated (600 along 4000): N=21, required=23, boxes=12."""
    tile = make_product(
        db_session,
        code="SMP-B",
        length_mm=1200,
        width_mm=600,
        tiles_per_box=2,
        price_per_m2=Decimal("800.00"),
    )
    surface = SurfaceInput(
        product_id=tile.id,
        surface_type="floor",
        label="Floor B",
        length_mm=4000,
        width_mm=3000,
        joint_mm=2,
        orientation="rotated",
    )
    result = calculate_quotation(
        surface_inputs=[surface],
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=True,
        include_transport=False,
    )

    assert result.surfaces[0].selected.tile_count_n == 21
    pool = result.product_pools[0]
    assert pool.required_tiles == 23
    assert pool.boxes_required == 12


def test_required_case_c_exact_joint_fit(db_session, seeded_settings):
    """Test C: Floor 1202x1202, tile 600x600, g=2: N=4, cut=0."""
    tile = make_product(
        db_session,
        code="SMP-C",
        length_mm=600,
        width_mm=600,
        tiles_per_box=4,
    )
    surface = SurfaceInput(
        product_id=tile.id,
        surface_type="floor",
        label="Floor C",
        length_mm=1202,
        width_mm=1202,
        joint_mm=2,
        orientation="auto",
    )
    result = calculate_quotation(
        surface_inputs=[surface],
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=False,
        include_transport=False,
    )
    s = result.surfaces[0].selected
    assert s.tile_count_n == 4
    assert s.full_tiles == 4
    assert s.cut_tiles == 0


def test_required_case_d_wall_with_opening(db_session, seeded_settings):
    """Test D: Wall 3000x2400, tile 600x600, g=0, opening 1200x1800 at 600 from left, floor level: N=14."""
    tile = make_product(
        db_session,
        code="SMP-D",
        length_mm=600,
        width_mm=600,
        tiles_per_box=4,
    )
    surface = SurfaceInput(
        product_id=tile.id,
        surface_type="wall",
        label="Wall D",
        length_mm=3000,
        width_mm=2400,
        joint_mm=0,
        orientation="auto",
        openings=[
            OpeningInput(width_mm=1200, height_mm=1800, offset_left_mm=600, offset_bottom_mm=0)
        ],
    )
    result = calculate_quotation(
        surface_inputs=[surface],
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=False,
        include_transport=False,
    )
    s = result.surfaces[0].selected
    assert s.tile_count_n == 14
    assert s.full_tiles == 14
    assert s.cut_tiles == 0


def test_item_4_auto_orientation_picks_fewest_tiles_and_lengthwise_on_tie(db_session, seeded_settings):
    """Item 4: Auto orientation picks fewest tiles N per surface; on a tie, uses lengthwise."""
    tile = make_product(
        db_session,
        code="SMP-ORIENT",
        length_mm=1200,
        width_mm=600,
        tiles_per_box=2,
    )
    # 4000x3000: lengthwise N=20, rotated N=21 -> auto picks lengthwise
    surf1 = SurfaceInput(
        product_id=tile.id,
        surface_type="floor",
        label="F1",
        length_mm=4000,
        width_mm=3000,
        joint_mm=2,
        orientation="auto",
    )
    # 3000x4000: lengthwise N=21, rotated N=20 -> auto picks rotated
    surf2 = SurfaceInput(
        product_id=tile.id,
        surface_type="floor",
        label="F2",
        length_mm=3000,
        width_mm=4000,
        joint_mm=2,
        orientation="auto",
    )
    # 2402x2402: lengthwise N=8, rotated N=8 (tie) -> auto picks lengthwise
    surf3 = SurfaceInput(
        product_id=tile.id,
        surface_type="floor",
        label="F3",
        length_mm=2402,
        width_mm=2402,
        joint_mm=2,
        orientation="auto",
    )
    res = calculate_quotation(
        surface_inputs=[surf1, surf2, surf3],
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=False,
        include_transport=False,
    )
    assert res.surfaces[0].selected.orientation == "lengthwise"
    assert res.surfaces[1].selected.orientation == "rotated"
    assert res.surfaces[2].selected.orientation == "lengthwise"


def test_item_5_opening_validation_and_positive_overlap_cut_rule(db_session, seeded_settings):
    """Item 5: Reject overlapping or out-of-bounds openings; cut only when overlap area > 0."""
    tile = make_product(db_session, code="SMP-OP", length_mm=600, width_mm=600, tiles_per_box=4)

    # Opening extending outside wall -> rejected
    with pytest.raises(CalculationError, match="outside surface"):
        calculate_quotation(
            surface_inputs=[
                SurfaceInput(
                    product_id=tile.id,
                    surface_type="wall",
                    label="Bad Wall 1",
                    length_mm=3000,
                    width_mm=2400,
                    joint_mm=0,
                    openings=[OpeningInput(width_mm=1000, height_mm=1000, offset_left_mm=2500, offset_bottom_mm=0)],
                )
            ],
            products_by_id={tile.id: tile},
            settings=seeded_settings,
            include_adhesive=False,
            include_grout=False,
            include_labour=False,
            include_transport=False,
        )

    # Overlapping openings -> rejected
    with pytest.raises(CalculationError, match="overlaps"):
        calculate_quotation(
            surface_inputs=[
                SurfaceInput(
                    product_id=tile.id,
                    surface_type="wall",
                    label="Bad Wall 2",
                    length_mm=3000,
                    width_mm=2400,
                    joint_mm=0,
                    openings=[
                        OpeningInput(width_mm=1000, height_mm=1000, offset_left_mm=200, offset_bottom_mm=0),
                        OpeningInput(width_mm=600, height_mm=600, offset_left_mm=1100, offset_bottom_mm=500),
                    ],
                )
            ],
            products_by_id={tile.id: tile},
            settings=seeded_settings,
            include_adhesive=False,
            include_grout=False,
            include_labour=False,
            include_transport=False,
        )

    # Edge-touching openings (0 overlap area) allowed; partial overlap cuts only overlapped tiles
    res = calculate_quotation(
        surface_inputs=[
            SurfaceInput(
                product_id=tile.id,
                surface_type="wall",
                label="Partial Cut Wall",
                length_mm=1800,
                width_mm=1200,
                joint_mm=0,
                openings=[
                    # Covers [300, 900] x [0, 600]: partially overlaps col 0 [0,600] and col 1 [600,1200] in row 0
                    OpeningInput(width_mm=600, height_mm=600, offset_left_mm=300, offset_bottom_mm=0),
                    # Touches first opening at x=900, height 600 -> [900, 1200] x [0, 600] (0 overlap area)
                    OpeningInput(width_mm=300, height_mm=600, offset_left_mm=900, offset_bottom_mm=0),
                ],
            )
        ],
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=False,
        include_transport=False,
    )
    # 3x2 grid = 6 tiles. Union of the two touching openings covers [300, 1200] x [0, 600],
    # leaving 0 mm2 on col 1 [600,1200] (dropped by > 1 mm2 rule) -> N=5.
    # Row 0: col 0 [0,300] -> cut (1); col 2 [1200,1800] touches opening 2 at x=1200 (0 overlap area) -> FULL!
    # Row 1: all 3 tiles touch at y=600 (0 overlap area) -> FULL!
    s = res.surfaces[0].selected
    assert s.tile_count_n == 5
    assert s.cut_tiles == 1
    assert s.full_tiles == 4


def test_item_3_pooling_across_surfaces_tiles_adhesive_grout(db_session, seeded_settings):
    """Item 3: Pool tile count, wastage & box rounding per product across surfaces;
    sum adhesive and grout kg across surfaces, then round up to packs once.
    """
    # Wastage 5%, tiles_per_box=4, adhesive 4.5 kg/m2 (20 kg pack), grout pack 1 kg
    tile = make_product(
        db_session,
        code="SMP-POOL",
        length_mm=600,
        width_mm=600,
        tiles_per_box=4,
        price_per_m2=Decimal("500.00"),
        stock_boxes=100,
    )
    # Two identical walls: each 1800x1200, g=2 -> nL=ceil(1802/602)=3, nW=ceil(1202/602)=2 -> N=6 per wall.
    # Per-surface box rounding would be: ceil(6*1.05)=7 -> 2 boxes each = 4 boxes total.
    # Pooled across both walls: total_N = 12, required = ceil(12 * 1.05) = ceil(12.6) = 13, boxes = ceil(13/4) = 4?
    # Better example: 3 walls of N=7 each:
    # Separate: ceil(7*1.05)=8 -> 2 boxes * 3 = 6 boxes.
    # Pooled: total_N = 21 -> ceil(21 * 1.05) = ceil(22.05) = 23 -> ceil(23/4) = 6 boxes;
    # Use 2 walls of 1800x1200 with N=6 and tiles_per_box=7? Let's use 4200x600 (N=7) x 2 walls with tiles_per_box=5:
    # Separate: ceil(7*1.05)=8 -> ceil(8/5)=2 boxes each -> 4 boxes.
    # Pooled: total_N=14 -> ceil(14*1.05)=ceil(14.7)=15 -> ceil(15/5)=3 boxes!
    tile.tiles_per_box = 5
    db_session.commit()

    # Adhesive: 2 surfaces each 4.2m x 0.6m = 2.52 m2 -> 2.52 * 4.5 = 11.34 kg each.
    # Separate rounding to 20 kg pack: 1 pack + 1 pack = 2 packs.
    # Summed first: 22.68 kg -> ceil(22.68 / 20) = 2 packs; let's make net area 2.0 m2 each -> 9.0 kg each!
    # Separate: ceil(9/20)=1 + 1 = 2 packs. Summed: 18.0 kg -> ceil(18/20) = 1 pack!
    # Let's use 3333 x 600? Simpler: 2000 x 1000 (2.0 m2 each):
    # Wait for N: 2000x1000 with 600x600 g=2 -> nL=ceil(2002/602)=4, nW=ceil(1002/602)=2 -> N=8.
    # 2 surfaces: N=8 each -> Separate (tiles_per_box=9?): ceil(8*1.05)=9 -> 1 box each = 2 boxes;
    # Pooled N=16 -> ceil(16*1.05)=17 -> 2 boxes. Wait with tiles_per_box=5:
    # N=7 per surface -> use 4000x500 = 2.0 m2! With 600x600 g=2 -> nL=ceil(4002/602)=7, nW=1 -> N=7!
    # Separate: ceil(7*1.05)=8 -> ceil(8/5)=2 boxes each (4 total). Pooled: 14 -> ceil(14.7)=15 -> ceil(15/5)=3 boxes!
    # Adhesive: 2.0 m2 * 2 = 4.0 m2 -> 18.0 kg -> 1 pack (vs 2 if rounded per surface)!
    # Grout: per 2.0 m2: 2 * ((1200)/360000) * 2 * 8 * 1.6 = 0.17067 kg each -> 2 surfaces = 0.3413 kg -> 1 pack (vs 2 if rounded per surface)!
    s1 = SurfaceInput(
        product_id=tile.id,
        surface_type="wall",
        label="Strip 1",
        length_mm=4000,
        width_mm=500,
        joint_mm=2,
    )
    s2 = SurfaceInput(
        product_id=tile.id,
        surface_type="wall",
        label="Strip 2",
        length_mm=4000,
        width_mm=500,
        joint_mm=2,
    )
    res = calculate_quotation(
        surface_inputs=[s1, s2],
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=True,
        include_grout=True,
        include_labour=False,
        include_transport=False,
    )
    assert len(res.product_pools) == 1
    assert res.product_pools[0].total_n == 14
    assert res.product_pools[0].required_tiles == 15
    assert res.product_pools[0].boxes_required == 3  # Pooled!
    assert res.adhesive_kg == Decimal("18.000")
    assert res.adhesive_packs == 1  # Summed before rounding!
    assert res.grout_packs == 1  # Summed before rounding!


def test_two_floors_pooling_check_4000x3000(db_session, seeded_settings):
    """Two 4000x3000 floors, same 1200x600 tile, g=2, wastage 5%, 2 tiles/box,
    price 800/m2, labour 300/m2, tax 18%, adhesive/grout/transport off.
    Expect N=40, required=42, boxes=21, billed=30.24 m2, total=37042.56.
    """
    tile = make_product(
        db_session,
        code="SMP-POOL2",
        length_mm=1200,
        width_mm=600,
        tiles_per_box=2,
        price_per_m2=Decimal("800.00"),
        stock_boxes=100,
    )
    f1 = SurfaceInput(
        product_id=tile.id,
        surface_type="floor",
        label="Floor 1",
        length_mm=4000,
        width_mm=3000,
        joint_mm=2,
        orientation="auto",
    )
    f2 = SurfaceInput(
        product_id=tile.id,
        surface_type="floor",
        label="Floor 2",
        length_mm=4000,
        width_mm=3000,
        joint_mm=2,
        orientation="auto",
    )
    res = calculate_quotation(
        surface_inputs=[f1, f2],
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=False,
        include_labour=True,
        include_transport=False,
    )
    assert len(res.product_pools) == 1
    pool = res.product_pools[0]
    assert pool.total_n == 40
    assert pool.required_tiles == 42
    assert pool.boxes_required == 21
    assert pool.billed_area_m2 == Decimal("30.2400")
    assert [l.line_type for l in res.lines] == ["tile", "labour"]
    assert res.grand_total == Decimal("37042.56")

