from decimal import Decimal

from app.schemas import SurfaceInput
from app.services.calculator import calculate_quotation
from tests.conftest import make_product


def test_csv_import_and_catalogue_filters(client, db_session, seeded_settings):
    login = client.post("/api/admin/login", json={"email": "admin@test.local", "password": "testpass123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    csv_body = (
        "code,name,brand,tile_type,length_mm,width_mm,thickness_mm,finish,tiles_per_box,price_per_m2,stock_boxes,description,is_active\n"
        "SMP-CSV-1,Sample Oak Plank,Sample Brand A,wooden finish,1200,200,9.0,Rustic,6,890.00,15,Wood plank,true\n"
        "SMP-CSV-2,Sample Bad Type,Sample Brand B,unknown_type,600,600,9.0,Matt,4,500.00,0,Bad row,true\n"
    )
    res = client.post(
        "/api/admin/products/import-csv",
        headers=headers,
        files={"file": ("products.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["created"] == 1
    assert len(body["errors"]) == 1

    # Filter catalogue by type, size, brand, finish, price, stock
    cat = client.get(
        "/api/products",
        params={
            "tile_type": "wooden finish",
            "size": "1200x200",
            "brand": "Sample Brand A",
            "finish": "Rustic",
            "min_price": "800",
            "max_price": "950",
            "in_stock": "true",
        },
    )
    assert cat.status_code == 200
    assert cat.json()["total"] == 1
    assert cat.json()["items"][0]["code"] == "SMP-CSV-1"


def test_grout_formula_units_and_packing(db_session, seeded_settings):
    """Verify Grout kg = net_area * ((a+b)/(a*b)) * g * depth * density, rounded up to packs."""
    tile = make_product(
        db_session,
        code="SMP-GRT",
        length_mm=600,
        width_mm=600,
        tiles_per_box=4,
        price_per_m2=Decimal("600.00"),
    )
    # 10 m2 net area: 5000 x 2000 mm
    # grout_kg = 10 * ((600+600)/(600*600)) * 2 * 8 * 1.6 = 10 * (1200/360000) * 25.6 = 0.8533... kg
    # pack = 1.00 kg -> 1 pack
    res = calculate_quotation(
        surface_inputs=[
            SurfaceInput(
                product_id=tile.id,
                surface_type="floor",
                label="F",
                length_mm=5000,
                width_mm=2000,
                joint_mm=2,
            )
        ],
        products_by_id={tile.id: tile},
        settings=seeded_settings,
        include_adhesive=False,
        include_grout=True,
        include_labour=False,
        include_transport=False,
    )
    assert res.grout_kg == Decimal("0.853")
    assert res.grout_packs == 1
