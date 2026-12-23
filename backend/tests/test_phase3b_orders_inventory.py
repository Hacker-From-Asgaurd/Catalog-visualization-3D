from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import os
import threading
import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.models import Order, Product, Quotation, QuotationLine, QuotationSurface, StockMovement
from app.services.orders import OrderConflictError, confirm_order
from tests.conftest import make_product, run_alembic_upgrade


def _admin_headers(client) -> dict[str, str]:
    login = client.post("/api/admin/login", json={"email": "admin@test.local", "password": "testpass123"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _create_phase1_quote(client, product_id: int, length_mm: int = 4000, width_mm: int = 3000) -> dict:
    resp = client.post(
        "/api/quotations",
        json={
            "surfaces": [
                {
                    "product_id": product_id,
                    "surface_type": "floor",
                    "label": "Main Floor",
                    "length_mm": length_mm,
                    "width_mm": width_mm,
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
    assert resp.status_code == 201
    return resp.json()


def _create_two_room_test_a_quote(client, product_id: int) -> dict:
    resp = client.post(
        "/api/quotations",
        json={
            "rooms": [
                {
                    "name": "Room 1",
                    "room_type": "interior",
                    "surfaces": [
                        {
                            "product_id": product_id,
                            "surface_type": "floor",
                            "label": "Floor 1",
                            "length_mm": 4000,
                            "width_mm": 3000,
                            "joint_mm": 2,
                            "orientation": "lengthwise",
                        }
                    ],
                },
                {
                    "name": "Room 2",
                    "room_type": "interior",
                    "surfaces": [
                        {
                            "product_id": product_id,
                            "surface_type": "floor",
                            "label": "Floor 2",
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
    assert resp.status_code == 201
    return resp.json()


def _assert_ledger_matches_stock(db_session, product_id: int) -> None:
    prod = db_session.get(Product, product_id)
    assert prod is not None
    db_session.refresh(prod)
    sums = db_session.execute(
        select(
            func.coalesce(func.sum(StockMovement.delta_on_hand_boxes), 0),
            func.coalesce(func.sum(StockMovement.delta_reserved_boxes), 0),
        ).where(StockMovement.product_id == product_id)
    ).one()
    assert int(sums[0]) == prod.on_hand_boxes
    assert int(sums[1]) == prod.reserved_boxes
    assert prod.available_boxes == prod.on_hand_boxes - prod.reserved_boxes


def test_pooled_two_rooms_reserve_21_boxes_and_lifecycle_dispatch_deliver(client, db_session, seeded_settings):
    """Change 1 + Lifecycle: On hand 30, two 4000x3000 rooms sharing 1200x600 reserve exactly 21 boxes;
    dispatch gives on_hand=9, reserved=0; deliver keeps stock unchanged; snapshots remain immutable.
    """
    headers = _admin_headers(client)
    tile = make_product(
        db_session,
        code="SMP-ORD-21",
        length_mm=1200,
        width_mm=600,
        tiles_per_box=2,
        price_per_m2=Decimal("800.00"),
        stock_boxes=30,
        low_stock_threshold_boxes=10,
    )
    quote = _create_two_room_test_a_quote(client, tile.id)
    assert Decimal(quote["grand_total"]) == Decimal("37042.56")

    # Convert to draft order -> does not reserve yet
    ord_resp = client.post(
        "/api/admin/orders/from-quotation",
        headers=headers,
        json={"quote_number": quote["quote_number"]},
    )
    assert ord_resp.status_code == 201
    order = ord_resp.json()
    assert order["status"] == "draft"
    assert Decimal(order["grand_total"]) == Decimal("37042.56")

    # Mutate product price & labour rate -> order snapshot must never recalculate
    tile.price_per_m2 = Decimal("1999.00")
    seeded_settings.labour_rate_per_m2 = Decimal("999.00")
    db_session.commit()

    # Confirm -> reserves pooled 21 boxes once (not per room)
    conf_resp = client.post(f"/api/admin/orders/{order['id']}/confirm", headers=headers)
    assert conf_resp.status_code == 200
    assert conf_resp.json()["status"] == "confirmed"
    assert Decimal(conf_resp.json()["grand_total"]) == Decimal("37042.56")

    db_session.refresh(tile)
    assert tile.on_hand_boxes == 30
    assert tile.reserved_boxes == 21
    assert tile.available_boxes == 9
    assert tile.stock_boxes == 9
    _assert_ledger_matches_stock(db_session, tile.id)

    # Repeating confirm must NOT reserve stock twice
    conf2 = client.post(f"/api/admin/orders/{order['id']}/confirm", headers=headers)
    assert conf2.status_code == 200
    db_session.refresh(tile)
    assert tile.reserved_boxes == 21

    # Dispatch -> reduces on_hand to 9 and reserved to 0
    disp_resp = client.post(f"/api/admin/orders/{order['id']}/dispatch", headers=headers)
    assert disp_resp.status_code == 200
    assert disp_resp.json()["status"] == "dispatched"
    db_session.refresh(tile)
    assert tile.on_hand_boxes == 9
    assert tile.reserved_boxes == 0
    assert tile.available_boxes == 9
    _assert_ledger_matches_stock(db_session, tile.id)

    # Repeating dispatch must NOT move stock twice
    assert client.post(f"/api/admin/orders/{order['id']}/dispatch", headers=headers).status_code == 200
    db_session.refresh(tile)
    assert tile.on_hand_boxes == 9

    # Cancel after dispatch is blocked
    assert client.post(f"/api/admin/orders/{order['id']}/cancel", headers=headers).status_code == 409

    # Deliver -> delivered without moving stock
    deliv_resp = client.post(f"/api/admin/orders/{order['id']}/deliver", headers=headers)
    assert deliv_resp.status_code == 200
    assert deliv_resp.json()["status"] == "delivered"
    db_session.refresh(tile)
    assert tile.on_hand_boxes == 9
    assert tile.reserved_boxes == 0


def test_concurrent_confirmations_two_orders_and_same_order(client, db_engine, db_session, seeded_settings):
    """Test both concurrency invariants on PostgreSQL:
    1. On hand 30, two concurrent confirmations of DIFFERENT 21-box orders: exact 1 succeeds, 1 fails (no oversell).
    2. Two concurrent confirmations of the SAME order: after locking, status is re-read, so stock moves once.
    """
    assert db_engine.dialect.name == "postgresql"
    headers = _admin_headers(client)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)

    # Part A: Two distinct 21-box orders competing for 30 boxes
    tile_a = make_product(
        db_session,
        code="SMP-CONC-2",
        length_mm=1200,
        width_mm=600,
        tiles_per_box=2,
        price_per_m2=Decimal("800.00"),
        stock_boxes=30,
    )
    q1 = _create_two_room_test_a_quote(client, tile_a.id)
    q2 = _create_two_room_test_a_quote(client, tile_a.id)
    o1_id = client.post("/api/admin/orders/from-quotation", headers=headers, json={"quote_number": q1["quote_number"]}).json()["id"]
    o2_id = client.post("/api/admin/orders/from-quotation", headers=headers, json={"quote_number": q2["quote_number"]}).json()["id"]

    barrier_two = threading.Barrier(2)

    def _confirm_worker(oid: int) -> str:
        with SessionLocal() as s:
            from app.models import AdminUser
            adm = s.scalar(select(AdminUser).limit(1))
            barrier_two.wait(timeout=10)
            try:
                confirm_order(s, order_id=oid, admin_user=adm)
                return "ok"
            except OrderConflictError:
                return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_confirm_worker, o1_id)
        f2 = pool.submit(_confirm_worker, o2_id)
        outcomes = [f1.result(timeout=15), f2.result(timeout=15)]

    assert sorted(outcomes) == ["conflict", "ok"]
    db_session.expire_all()
    t_after = db_session.get(Product, tile_a.id)
    assert t_after.on_hand_boxes == 30
    assert t_after.reserved_boxes == 21
    assert t_after.available_boxes == 9
    _assert_ledger_matches_stock(db_session, tile_a.id)

    # Part B (Change 7): Two concurrent confirmations of the SAME order move stock ONCE
    tile_b = make_product(
        db_session,
        code="SMP-CONC-SAME",
        length_mm=1200,
        width_mm=600,
        tiles_per_box=2,
        price_per_m2=Decimal("800.00"),
        stock_boxes=30,
    )
    q_same = _create_two_room_test_a_quote(client, tile_b.id)
    same_oid = client.post(
        "/api/admin/orders/from-quotation",
        headers=headers,
        json={"quote_number": q_same["quote_number"]},
    ).json()["id"]

    barrier_same = threading.Barrier(2)

    def _same_worker() -> str:
        with SessionLocal() as s:
            from app.models import AdminUser
            adm = s.scalar(select(AdminUser).limit(1))
            barrier_same.wait(timeout=10)
            confirm_order(s, order_id=same_oid, admin_user=adm)
            return "ok"

    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(_same_worker)
        fb = pool.submit(_same_worker)
        assert fa.result(timeout=15) == "ok"
        assert fb.result(timeout=15) == "ok"

    db_session.expire_all()
    tb_after = db_session.get(Product, tile_b.id)
    assert tb_after.on_hand_boxes == 30
    assert tb_after.reserved_boxes == 21
    assert tb_after.available_boxes == 9
    reserve_rows = db_session.scalars(
        select(StockMovement).where(
            StockMovement.product_id == tile_b.id,
            StockMovement.order_id == same_oid,
            StockMovement.movement_type == "reserve",
        )
    ).all()
    assert len(reserve_rows) == 1
    _assert_ledger_matches_stock(db_session, tile_b.id)


def test_cancel_restores_stock_and_one_active_order_per_quotation(client, db_session, seeded_settings):
    headers = _admin_headers(client)
    tile = make_product(db_session, code="SMP-CAN", length_mm=1200, width_mm=600, tiles_per_box=2, stock_boxes=30)
    quote = _create_two_room_test_a_quote(client, tile.id)

    ord1 = client.post(
        "/api/admin/orders/from-quotation", headers=headers, json={"quote_number": quote["quote_number"]}
    ).json()

    # Second active order for same quotation is blocked (DB partial unique index + API guard)
    dup = client.post(
        "/api/admin/orders/from-quotation", headers=headers, json={"quote_number": quote["quote_number"]}
    )
    assert dup.status_code == 409

    # Confirm -> available 9
    assert client.post(f"/api/admin/orders/{ord1['id']}/confirm", headers=headers).status_code == 200
    db_session.refresh(tile)
    assert tile.available_boxes == 9

    # Cancel -> restores available 30
    can = client.post(
        f"/api/admin/orders/{ord1['id']}/cancel", headers=headers, json={"reason": "Customer postponed"}
    )
    assert can.status_code == 200
    assert can.json()["status"] == "cancelled"
    db_session.refresh(tile)
    assert tile.reserved_boxes == 0
    assert tile.available_boxes == 30
    _assert_ledger_matches_stock(db_session, tile.id)

    # Repeating cancel does not double release
    assert client.post(f"/api/admin/orders/{ord1['id']}/cancel", headers=headers).status_code == 200
    db_session.refresh(tile)
    assert tile.reserved_boxes == 0 and tile.available_boxes == 30

    # After cancellation, a new order can be created for the same quotation
    ord2 = client.post(
        "/api/admin/orders/from-quotation", headers=headers, json={"quote_number": quote["quote_number"]}
    )
    assert ord2.status_code == 201


def test_multi_product_atomic_all_or_nothing_reservation(client, db_session, seeded_settings):
    """A multi-product order with one short line must reserve NOTHING."""
    headers = _admin_headers(client)
    tile_ok = make_product(db_session, code="SMP-MULTI-OK", length_mm=1200, width_mm=600, tiles_per_box=2, stock_boxes=30)
    tile_short = make_product(db_session, code="SMP-MULTI-SH", length_mm=600, width_mm=600, tiles_per_box=4, stock_boxes=2)

    q_resp = client.post(
        "/api/quotations",
        json={
            "rooms": [
                {
                    "name": "Room 1",
                    "room_type": "interior",
                    "surfaces": [
                        {"product_id": tile_ok.id, "surface_type": "floor", "label": "F1", "length_mm": 4000, "width_mm": 3000, "joint_mm": 2, "orientation": "lengthwise"},
                        {"product_id": tile_short.id, "surface_type": "floor", "label": "F2", "length_mm": 4000, "width_mm": 3000, "joint_mm": 2, "orientation": "lengthwise"},
                    ],
                }
            ],
            "include_adhesive": False,
            "include_grout": False,
            "include_labour": True,
            "include_transport": False,
        },
    )
    assert q_resp.status_code == 201
    ord_id = client.post(
        "/api/admin/orders/from-quotation", headers=headers, json={"quote_number": q_resp.json()["quote_number"]}
    ).json()["id"]

    conf_resp = client.post(f"/api/admin/orders/{ord_id}/confirm", headers=headers)
    assert conf_resp.status_code == 409

    db_session.refresh(tile_ok)
    db_session.refresh(tile_short)
    assert tile_ok.reserved_boxes == 0
    assert tile_ok.available_boxes == 30
    assert tile_short.reserved_boxes == 0
    assert tile_short.available_boxes == 2
    assert (
        db_session.scalar(
            select(func.count(StockMovement.id)).where(StockMovement.order_id == ord_id)
        )
        == 0
    )


def test_reject_missing_boxes_required_across_phase1_2_3a_and_allow_valid_ones(client, db_session, seeded_settings):
    """Change 2: Reject conversion if tile line has no valid boxes_required (Phase 1, 2, 3A)."""
    headers = _admin_headers(client)
    seeded_settings.wastage_brick_pct = Decimal("8.00")
    db_session.commit()

    tile = make_product(db_session, code="SMP-LEGACY", length_mm=1200, width_mm=600, tiles_per_box=2, stock_boxes=40)

    # 1. Valid Phase 1, Phase 2 (brick), and Phase 3A quotations convert cleanly
    q_p1 = _create_phase1_quote(client, tile.id)
    q_p2 = client.post(
        "/api/quotations",
        json={
            "surfaces": [
                {"product_id": tile.id, "surface_type": "floor", "label": "Brick", "length_mm": 4000, "width_mm": 3000, "joint_mm": 2, "pattern": "brick", "orientation": "lengthwise"}
            ]
        },
    ).json()
    q_p3a = _create_two_room_test_a_quote(client, tile.id)

    for q_valid in (q_p1, q_p2, q_p3a):
        res = client.post("/api/admin/orders/from-quotation", headers=headers, json={"quote_number": q_valid["quote_number"]})
        assert res.status_code == 201

    # 2. Legacy / malformed Phase 1, 2, 3A quotation snapshots missing valid boxes_required must return 422
    for idx, (tag, bad_meta) in enumerate(
        [
            ("QT-BAD-P1", {}),
            ("QT-BAD-P2", {"boxes_required": None}),
            ("QT-BAD-P3A", {"boxes_required": 0}),
        ],
        start=1,
    ):
        q_row = Quotation(
            quote_number=tag,
            public_token=f"bad-token-{idx}-0123456789",
            settings_snapshot={"currency_symbol": "₹"},
            stock_warnings_json=[],
            subtotal_before_tax=Decimal("1000.00"),
            total_discount=Decimal("0.00"),
            total_tax=Decimal("180.00"),
            grand_total=Decimal("1180.00"),
        )
        db_session.add(q_row)
        db_session.flush()
        db_session.add(
            QuotationSurface(
                quotation_id=q_row.id,
                product_id=tile.id,
                surface_type="floor",
                label="Legacy S",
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
                quotation_id=q_row.id,
                line_type="tile",
                description="Tile line without valid boxes_required",
                product_id=tile.id,
                product_code_snapshot=tile.code,
                quantity=Decimal("15.84"),
                unit="m²",
                unit_price=Decimal("800.00"),
                discount_amount=Decimal("0.00"),
                tax_pct=Decimal("18.00"),
                line_total=Decimal("14952.96"),
                meta_json=bad_meta,
            )
        )
        db_session.commit()

        bad_res = client.post("/api/admin/orders/from-quotation", headers=headers, json={"quote_number": tag})
        assert bad_res.status_code == 422
        assert "boxes_required" in bad_res.json()["detail"]


def test_stock_protection_on_edit_csv_and_dashboard_value_rules(client, db_session, seeded_settings):
    """Changes 3, 4, 6 & admin auth:
    - Product edit and existing-product CSV import do not change stock and report ignored values.
    - Stock changes only via receipt or adjustment, keeping ledger sums equal to on_hand and reserved.
    - Dashboard order value counts confirmed, dispatched, delivered only (draft/cancelled separate).
    """
    # Unauthenticated endpoints blocked (401)
    assert client.get("/api/admin/orders").status_code == 401
    assert client.get("/api/admin/inventory").status_code == 401
    assert client.get("/api/admin/dashboard").status_code == 401

    headers = _admin_headers(client)

    # Create via API with initial stock 30 -> opening balance receipt created
    c_res = client.post(
        "/api/admin/products",
        headers=headers,
        json={
            "code": "SMP-INV-1",
            "name": "Sample Inv Tile",
            "brand": "Sample Brand",
            "tile_type": "vitrified",
            "length_mm": 1200,
            "width_mm": 600,
            "thickness_mm": "9.0",
            "finish": "Glossy",
            "tiles_per_box": 2,
            "price_per_m2": "800.00",
            "stock_boxes": 30,
            "low_stock_threshold_boxes": 12,
        },
    )
    assert c_res.status_code == 201
    prod_id = c_res.json()["id"]
    _assert_ledger_matches_stock(db_session, prod_id)

    # Product edit must NOT change stock_boxes and must report ignored value
    u_res = client.put(
        f"/api/admin/products/{prod_id}",
        headers=headers,
        json={"name": "Sample Inv Tile Updated", "stock_boxes": 999},
    )
    assert u_res.status_code == 200
    assert u_res.json()["on_hand_boxes"] == 30
    assert u_res.json()["stock_boxes"] == 30
    assert "stock_boxes" in u_res.json()["ignored_fields"]
    assert "999" in (u_res.json()["warning_message"] or "")

    # CSV import on existing product must NOT change stock and must report ignored stock
    csv_body = (
        "code,name,brand,tile_type,length_mm,width_mm,thickness_mm,finish,tiles_per_box,price_per_m2,stock_boxes,low_stock_threshold_boxes\n"
        "SMP-INV-1,Sample Inv CSV Name,Sample Brand,vitrified,1200,600,9.0,Glossy,2,820.00,777,15\n"
        "SMP-INV-NEW,Sample Inv CSV Created,Sample Brand,ceramic,300,300,7.5,Matt,10,400.00,20,5\n"
    )
    imp = client.post(
        "/api/admin/products/import-csv",
        headers=headers,
        files={"file": ("upd.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert imp.status_code == 200
    imp_body = imp.json()
    assert imp_body["created"] == 1 and imp_body["updated"] == 1
    assert len(imp_body["ignored_stock"]) == 1
    assert imp_body["ignored_stock"][0]["code"] == "SMP-INV-1"
    assert imp_body["ignored_stock"][0]["submitted_stock_boxes"] == 777
    assert imp_body["ignored_stock"][0]["current_on_hand_boxes"] == 30

    p1 = db_session.get(Product, prod_id)
    db_session.refresh(p1)
    assert p1.on_hand_boxes == 30

    # Receipt +10 -> 40 on hand; Adjustment -5 -> 35 on hand
    assert (
        client.post(
            f"/api/admin/inventory/{prod_id}/movements",
            headers=headers,
            json={"movement_type": "receipt", "quantity_boxes": 10, "reason": "Supplier delivery #42"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/admin/inventory/{prod_id}/movements",
            headers=headers,
            json={"movement_type": "adjustment", "quantity_boxes": -5, "reason": "Damaged in showroom"},
        ).status_code
        == 201
    )
    _assert_ledger_matches_stock(db_session, prod_id)

    # Create 3 orders: 1 confirmed (counts + triggers low stock), 1 draft (excluded), 1 cancelled (excluded)
    # Current price is 820/m2 after CSV update; 1 floor 4000x3000 -> 11 boxes, billed 15.84 m2
    # Wait: Test A at 820/m2 -> 15.84*820*1.18 + 12*300*1.18 = 15326.78 + 4248.00 = 19574.78
    q_conf = _create_phase1_quote(client, prod_id)
    q_draft = _create_phase1_quote(client, prod_id)
    q_canc = _create_phase1_quote(client, prod_id)

    o_conf = client.post("/api/admin/orders/from-quotation", headers=headers, json={"quote_number": q_conf["quote_number"]}).json()
    o_draft = client.post("/api/admin/orders/from-quotation", headers=headers, json={"quote_number": q_draft["quote_number"]}).json()
    o_canc = client.post("/api/admin/orders/from-quotation", headers=headers, json={"quote_number": q_canc["quote_number"]}).json()

    assert client.post(f"/api/admin/orders/{o_conf['id']}/confirm", headers=headers).status_code == 200
    assert client.post(f"/api/admin/orders/{o_canc['id']}/cancel", headers=headers).status_code == 200

    # Try adjusting on_hand below reserved (reserved=11 -> -30 on 35 would be 5 < 11) -> 409
    assert (
        client.post(
            f"/api/admin/inventory/{prod_id}/movements",
            headers=headers,
            json={"movement_type": "adjustment", "quantity_boxes": -30, "reason": "Invalid negative below reserved"},
        ).status_code
        == 409
    )

    dash = client.get("/api/admin/dashboard", headers=headers).json()
    assert Decimal(dash["committed_order_value"]) == Decimal(o_conf["grand_total"])
    assert dash["committed_order_count"] == 1
    assert Decimal(dash["draft_order_value"]) == Decimal(o_draft["grand_total"])
    assert dash["draft_order_count"] == 1
    assert Decimal(dash["cancelled_order_value"]) == Decimal(o_canc["grand_total"])
    assert dash["cancelled_order_count"] == 1
    # on_hand 35 - reserved 11 = 24 (> threshold 15 -> not low); adjust -10 -> 14 <= 15 -> low!
    assert len(dash["low_stock_products"]) == 0
    assert (
        client.post(
            f"/api/admin/inventory/{prod_id}/movements",
            headers=headers,
            json={"movement_type": "adjustment", "quantity_boxes": -10, "reason": "Audit recount"},
        ).status_code
        == 201
    )
    dash2 = client.get("/api/admin/dashboard", headers=headers).json()
    assert [p["code"] for p in dash2["low_stock_products"]] == ["SMP-INV-1"]


def test_postgres_append_only_trigger_blocks_raw_sql_update_and_delete(client, db_engine, db_session):
    """Change 5: Verify Alembic-created PostgreSQL trigger blocks raw SQL UPDATE and DELETE on stock_movements."""
    assert db_engine.dialect.name == "postgresql"
    tile = make_product(db_session, code="SMP-TRG", stock_boxes=25)
    mv_id = db_session.scalar(select(StockMovement.id).where(StockMovement.product_id == tile.id))
    assert mv_id is not None

    with pytest.raises(Exception, match="append-only"):
        with db_engine.begin() as conn:
            conn.execute(text("UPDATE stock_movements SET reason = 'tampered' WHERE id = :id"), {"id": mv_id})

    with pytest.raises(Exception, match="append-only"):
        with db_engine.begin() as conn:
            conn.execute(text("DELETE FROM stock_movements WHERE id = :id"), {"id": mv_id})


def test_phase3a_to_phase3b_migration_with_existing_data(db_engine):
    """Change 8 + 3 + 5: Run 0004 migration on a populated Phase 3A database copy and verify opening balances,
    ledger sums, append-only trigger, and existing quotation conversion.
    """
    test_db_url = os.environ.get("TEST_DATABASE_URL", "")
    assert test_db_url.startswith("postgresql")

    # Spin up an isolated sibling database `tiles_mig_test` on the same PostgreSQL server
    mig_url = test_db_url.rsplit("/", 1)[0] + "/tiles_mig_test"

    with db_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("DROP DATABASE IF EXISTS tiles_mig_test"))
        conn.execute(text("CREATE DATABASE tiles_mig_test"))

    mig_engine = create_engine(mig_url, pool_pre_ping=True)
    try:
        # 1. Migrate ONLY to Phase 3A (0003)
        run_alembic_upgrade(mig_url, "0003_phase3a_rooms_features")

        # 2. Populate realistic Phase 3A data (raw SQL matching 0003 schema)
        with mig_engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO products (
                        code, name, brand, tile_type, length_mm, width_mm, thickness_mm, finish,
                        tiles_per_box, price_per_m2, stock_boxes, suitable_parking, suitable_exterior,
                        is_active, created_at, updated_at
                    ) VALUES
                    ('MIG-30', 'Sample Migrated Tile 30', 'Sample Brand', 'vitrified', 1200, 600, 9.5, 'Glossy', 2, 800.00, 30, false, false, true, NOW(), NOW()),
                    ('MIG-0',  'Sample Migrated Tile 0',  'Sample Brand', 'ceramic',   300,  300, 7.5, 'Matt',   10, 400.00, 0,  false, false, true, NOW(), NOW()),
                    ('MIG-INACT', 'Sample Inactive Tile', 'Sample Brand', 'vitrified', 600,  600, 9.0, 'Matt',   4, 600.00, 12, false, false, false, NOW(), NOW())
                    """
                )
            )
            p30_id = conn.execute(text("SELECT id FROM products WHERE code = 'MIG-30'")).scalar_one()

            conn.execute(
                text(
                    """
                    INSERT INTO admin_users (email, password_hash, is_active, created_at)
                    VALUES ('mig@test.local', 'hash', true, NOW())
                    """
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO quotations (
                        quote_number, public_token, settings_snapshot, stock_warnings_json,
                        subtotal_before_tax, total_discount, total_tax, grand_total, created_at
                    ) VALUES (
                        'QT-MIG-0001', 'mig-token-0123456789abcdef', '{"currency_symbol": "₹"}'::jsonb, '[]'::jsonb,
                        31392.00, 0.00, 5650.56, 37042.56, NOW()
                    )
                    """
                )
            )
            qid = conn.execute(text("SELECT id FROM quotations WHERE quote_number = 'QT-MIG-0001'")).scalar_one()
            conn.execute(
                text(
                    """
                    INSERT INTO quotation_lines (
                        quotation_id, product_id, line_type, description, product_code_snapshot,
                        quantity, unit, unit_price, discount_amount, tax_pct, line_total, meta_json
                    ) VALUES (
                        :qid, :pid, 'tile', 'Migrated pooled tile line', 'MIG-30',
                        30.24, 'm²', 800.00, 0.00, 18.00, 28546.56, '{"boxes_required": 21}'::jsonb
                    )
                    """
                ),
                {"qid": qid, "pid": p30_id},
            )

        # 3. Upgrade populated Phase 3A database -> Phase 3B (head / 0004)
        run_alembic_upgrade(mig_url, "head")

        # 4. Verify migrated balances, opening receipts, trigger, and order conversion
        with mig_engine.begin() as conn:
            prows = conn.execute(
                text("SELECT code, stock_boxes, on_hand_boxes, reserved_boxes FROM products ORDER BY code")
            ).fetchall()
            by_code = {r[0]: r for r in prows}
            assert by_code["MIG-30"][1:] == (30, 30, 0)
            assert by_code["MIG-0"][1:] == (0, 0, 0)
            assert by_code["MIG-INACT"][1:] == (12, 12, 0)

            mrows = conn.execute(
                text(
                    "SELECT p.code, m.movement_type, m.delta_on_hand_boxes, m.delta_reserved_boxes, m.reason "
                    "FROM stock_movements m JOIN products p ON p.id = m.product_id ORDER BY p.code"
                )
            ).fetchall()
            # Exactly one receipt per product with stock (> 0); MIG-0 has 0 movements
            assert [(r[0], r[1], r[2], r[3], r[4]) for r in mrows] == [
                ("MIG-30", "receipt", 30, 0, "opening balance"),
                ("MIG-INACT", "receipt", 12, 0, "opening balance"),
            ]

        # Raw SQL trigger check on migrated database
        with pytest.raises(Exception, match="append-only"):
            with mig_engine.begin() as conn:
                conn.execute(text("DELETE FROM stock_movements"))

        # Convert migrated Phase 3A quotation into an order & confirm 21 boxes
        MigSession = sessionmaker(autocommit=False, autoflush=False, bind=mig_engine)
        with MigSession() as s:
            from app.models import AdminUser
            from app.services.orders import create_order_from_quotation
            adm = s.scalar(select(AdminUser).limit(1))
            ord_obj = create_order_from_quotation(s, admin_user=adm, quote_number="QT-MIG-0001")
            confirm_order(s, order_id=ord_obj.id, admin_user=adm)
            p30 = s.scalar(select(Product).where(Product.code == "MIG-30"))
            assert p30.on_hand_boxes == 30
            assert p30.reserved_boxes == 21
            assert p30.available_boxes == 9
            _assert_ledger_matches_stock(s, p30.id)
    finally:
        mig_engine.dispose()
        with db_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text("DROP DATABASE IF EXISTS tiles_mig_test"))
