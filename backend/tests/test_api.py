from decimal import Decimal
from io import BytesIO
from PIL import Image
from pypdf import PdfReader

from app.config import get_settings
from app.models import AdminSettings, Product, QuotationSurface
from app.rate_limit import admin_login_limiter, quotation_create_limiter
from app.services.seed import seed_demo_data
from tests.conftest import make_product


def _admin_token(client) -> str:
    res = client.post("/api/admin/login", json={"email": "admin@test.local", "password": "testpass123"})
    assert res.status_code == 200
    return res.json()["access_token"]


def test_item_1_token_urls_admin_lookup_and_rate_limits(client, db_session, seeded_settings):
    tile = make_product(db_session, code="SMP-TOK", length_mm=600, width_mm=600, tiles_per_box=4)

    # Create quotation
    res = client.post(
        "/api/quotations",
        json={
            "surfaces": [
                {
                    "product_id": tile.id,
                    "surface_type": "floor",
                    "label": "Hall",
                    "length_mm": 3000,
                    "width_mm": 3000,
                }
            ]
        },
    )
    assert res.status_code == 201
    q = res.json()
    quote_number = q["quote_number"]
    public_token = q["public_token"]

    assert quote_number.startswith("QT-")
    assert len(public_token) >= 32
    assert quote_number not in q["whatsapp_url"].split("text=")[0]
    assert public_token in q["whatsapp_url"]
    assert quote_number in q["whatsapp_url"]

    # Public view & PDF work ONLY with public_token, NEVER with sequential quote_number
    assert client.get(f"/api/quotations/{public_token}").status_code == 200
    assert client.get(f"/api/quotations/{public_token}/pdf").status_code == 200
    assert client.get(f"/api/quotations/{quote_number}").status_code == 404
    assert client.get(f"/api/quotations/{quote_number}/pdf").status_code == 404

    # Unauthenticated admin lookup & listing rejected
    assert client.get("/api/admin/quotations").status_code == 401
    assert client.get(f"/api/admin/quotations/{quote_number}").status_code == 401

    # Authenticated admin can list & look up by sequential quote_number
    tok = _admin_token(client)
    headers = {"Authorization": f"Bearer {tok}"}
    admin_list = client.get("/api/admin/quotations", headers=headers)
    assert admin_list.status_code == 200
    assert any(item["quote_number"] == quote_number for item in admin_list.json())

    admin_lookup = client.get(f"/api/admin/quotations/{quote_number}", headers=headers)
    assert admin_lookup.status_code == 200
    assert admin_lookup.json()["public_token"] == public_token

    # Verify quotation_surfaces stored product_id (Item 3)
    surf_row = db_session.query(QuotationSurface).first()
    assert surf_row is not None
    assert surf_row.product_id == tile.id

    # Rate limiting on quotation creation
    quotation_create_limiter.reset()
    quotation_create_limiter.configure(2, 60)
    payload = {
        "surfaces": [
            {"product_id": tile.id, "surface_type": "floor", "label": "R", "length_mm": 1200, "width_mm": 1200}
        ]
    }
    assert client.post("/api/quotations", json=payload).status_code == 201
    assert client.post("/api/quotations", json=payload).status_code == 201
    rate_limited = client.post("/api/quotations", json=payload)
    assert rate_limited.status_code == 429

    # Rate limiting on admin login
    admin_login_limiter.reset()
    admin_login_limiter.configure(2, 60)
    bad_login = {"email": "admin@test.local", "password": "wrong"}
    assert client.post("/api/admin/login", json=bad_login).status_code == 401
    assert client.post("/api/admin/login", json=bad_login).status_code == 401
    assert client.post("/api/admin/login", json=bad_login).status_code == 429


def test_item_2_server_recalculates_and_forbids_client_pricing_and_snapshots(client, db_session, seeded_settings):
    tile = make_product(
        db_session,
        code="SMP-SNAP",
        length_mm=1200,
        width_mm=600,
        tiles_per_box=2,
        price_per_m2=Decimal("800.00"),
    )

    # Attempting to pass price_per_m2, discount_amount, tax_pct, or wastage_pct is rejected (422)
    for forbidden_field, val in [
        ("price_per_m2", 1),
        ("discount_amount", 500),
        ("tax_pct", 0),
        ("wastage_pct", 0),
    ]:
        bad_payload = {
            "surfaces": [
                {"product_id": tile.id, "surface_type": "floor", "label": "F", "length_mm": 4000, "width_mm": 3000}
            ],
            forbidden_field: val,
        }
        assert client.post("/api/calculator/preview", json=bad_payload).status_code == 422
        assert client.post("/api/quotations", json=bad_payload).status_code == 422

    # Also test Test A over HTTP API
    res = client.post(
        "/api/quotations",
        json={
            "surfaces": [
                {
                    "product_id": tile.id,
                    "surface_type": "floor",
                    "label": "Floor A",
                    "length_mm": 4000,
                    "width_mm": 3000,
                    "joint_mm": 2,
                    "orientation": "auto",
                }
            ],
            "include_adhesive": False,
            "include_grout": False,
            "include_labour": True,
            "include_transport": False,
        },
    )
    assert res.status_code == 201
    created = res.json()
    assert Decimal(created["grand_total"]) == Decimal("19200.96")

    # Mutate product price & admin labour rate -> saved quotation snapshot must remain unchanged!
    tile.price_per_m2 = Decimal("1500.00")
    seeded_settings.labour_rate_per_m2 = Decimal("900.00")
    db_session.commit()

    fetched = client.get(f"/api/quotations/{created['public_token']}").json()
    assert Decimal(fetched["grand_total"]) == Decimal("19200.96")


def test_item_5_api_rejects_invalid_openings(client, db_session, seeded_settings):
    tile = make_product(db_session, code="SMP-OPEN", length_mm=600, width_mm=600, tiles_per_box=4)
    res = client.post(
        "/api/calculator/preview",
        json={
            "surfaces": [
                {
                    "product_id": tile.id,
                    "surface_type": "wall",
                    "label": "W",
                    "length_mm": 2000,
                    "width_mm": 2000,
                    "openings": [
                        {"width_mm": 1000, "height_mm": 1000, "offset_left_mm": 1500, "offset_bottom_mm": 0}
                    ],
                }
            ]
        },
    )
    assert res.status_code == 422


def test_items_6_7_9_10_11_12(client, db_session, seeded_settings, monkeypatch):
    tok = _admin_token(client)
    headers = {"Authorization": f"Bearer {tok}"}

    # Item 6: thickness_mm is NUMERIC(4,1)
    create_res = client.post(
        "/api/admin/products",
        headers=headers,
        json={
            "code": "SMP-THK",
            "name": "Sample Thin Slab",
            "brand": "Sample Brand",
            "tile_type": "large-format",
            "length_mm": 1200,
            "width_mm": 600,
            "thickness_mm": "8.5",
            "finish": "Matt",
            "tiles_per_box": 2,
            "price_per_m2": "900.00",
            "stock_boxes": 2,  # low stock to test Item 9
        },
    )
    assert create_res.status_code == 201
    prod = create_res.json()
    assert Decimal(str(prod["thickness_mm"])) == Decimal("8.5")

    # Item 9: Warn when boxes required exceed stock_boxes
    prev_res = client.post(
        "/api/calculator/preview",
        json={
            "surfaces": [
                {
                    "product_id": prod["id"],
                    "surface_type": "floor",
                    "label": "Big Room",
                    "length_mm": 4000,
                    "width_mm": 3000,
                }
            ]
        },
    )
    assert prev_res.status_code == 200
    warnings = prev_res.json()["stock_warnings"]
    assert len(warnings) == 1
    assert warnings[0]["boxes_required"] > warnings[0]["stock_boxes"]

    # Item 10: Image uploads accept JPEG/PNG/WebP only and enforce size limit
    bad_file = ("evil.svg", b"<svg></svg>", "image/svg+xml")
    assert (
        client.post(f"/api/admin/products/{prod['id']}/images", headers=headers, files={"file": bad_file}).status_code
        == 415
    )

    spoof_jpg = ("fake.jpg", b"not-a-real-jpeg", "image/jpeg")
    assert (
        client.post(f"/api/admin/products/{prod['id']}/images", headers=headers, files={"file": spoof_jpg}).status_code
        == 415
    )

    # Oversized PNG (> 100 KB configured in conftest)
    oversized = b"\x89PNG\r\n\x1a\n" + (b"0" * 120_000)
    assert (
        client.post(
            f"/api/admin/products/{prod['id']}/images",
            headers=headers,
            files={"file": ("big.png", oversized, "image/png")},
        ).status_code
        == 413
    )

    # Valid PNG upload succeeds
    buf = BytesIO()
    Image.new("RGB", (32, 32), "#ABCDEF").save(buf, format="PNG")
    ok_upload = client.post(
        f"/api/admin/products/{prod['id']}/images",
        headers=headers,
        files={"file": ("tile.png", buf.getvalue(), "image/png")},
    )
    assert ok_upload.status_code == 201

    # Item 11: Sequential quote numbers increment from sequence
    q1 = client.post(
        "/api/quotations",
        json={"surfaces": [{"product_id": prod["id"], "surface_type": "floor", "label": "S1", "length_mm": 1200, "width_mm": 600}]},
    ).json()
    q2 = client.post(
        "/api/quotations",
        json={"surfaces": [{"product_id": prod["id"], "surface_type": "floor", "label": "S2", "length_mm": 1200, "width_mm": 600}]},
    ).json()
    assert q1["quote_number"].endswith("-0001")
    assert q2["quote_number"].endswith("-0002")

    # Item 7: Deactivate instead of hard delete
    del_res = client.delete(f"/api/admin/products/{prod['id']}", headers=headers)
    assert del_res.status_code == 200
    assert del_res.json()["is_active"] is False
    assert client.get(f"/api/products/{prod['code']}").status_code == 404
    db_row = db_session.get(Product, prod["id"])
    assert db_row is not None and db_row.is_active is False


def test_item_12_seed_demo_flag_controls_seeding(db_session, monkeypatch):
    # SEED_DEMO=false -> nothing seeded
    monkeypatch.setenv("SEED_DEMO", "false")
    get_settings.cache_clear()
    seed_demo_data(db_session)
    assert db_session.query(Product).count() == 0
    assert db_session.query(AdminSettings).count() == 0

    # SEED_DEMO=true -> sample products (all 13 types) and default rates seeded
    monkeypatch.setenv("SEED_DEMO", "true")
    get_settings.cache_clear()
    seed_demo_data(db_session)
    products = db_session.query(Product).all()
    assert len(products) >= 13
    assert all("Sample" in p.name or "Sample" in p.brand or "Demo" in p.brand for p in products)
    assert db_session.query(AdminSettings).count() == 1
    # Restore false for remaining tests
    monkeypatch.setenv("SEED_DEMO", "false")
    get_settings.cache_clear()


def test_production_refuses_default_secrets(monkeypatch):
    import pytest
    from pydantic import ValidationError
    from app.config import Settings

    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    # Default SEED_DEMO is False
    assert Settings(_env_file=None).seed_demo is False

    # Production with default JWT_SECRET fails
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql+psycopg://tiles:StrongDbPass99!@localhost:5432/tiles",
            admin_password="StrongAdminPass99!",
        )

    # Production with default ADMIN_PASSWORD fails
    with pytest.raises(ValidationError, match="ADMIN_PASSWORD"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql+psycopg://tiles:StrongDbPass99!@localhost:5432/tiles",
            jwt_secret="x" * 40,
        )

    # Production with default PostgreSQL password fails
    with pytest.raises(ValidationError, match="database password"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql+psycopg://tiles:tiles@localhost:5432/tiles",
            jwt_secret="x" * 40,
            admin_password="StrongAdminPass99!",
        )

    # Production with strong non-default secrets succeeds
    ok = Settings(
        _env_file=None,
        app_env="production",
        database_url="postgresql+psycopg://tiles:StrongDbPass99!@localhost:5432/tiles",
        jwt_secret="x" * 40,
        admin_password="StrongAdminPass99!",
    )
    assert ok.app_env == "production"
    assert ok.seed_demo is False
