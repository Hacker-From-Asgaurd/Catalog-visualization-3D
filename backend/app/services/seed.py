from decimal import Decimal
from pathlib import Path
from PIL import Image, ImageDraw
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.config import get_settings
from app.models import AdminSettings, AdminUser, Product, ProductImage
from app.services.orders import record_opening_balance_if_positive


SAMPLE_PRODUCTS = [
    {
        "code": "SMP-VIT-001",
        "name": "Sample Ivory Nano Vitrified",
        "brand": "Sample Brand A",
        "tile_type": "vitrified",
        "length_mm": 600,
        "width_mm": 600,
        "thickness_mm": Decimal("9.0"),
        "finish": "Glossy",
        "tiles_per_box": 4,
        "price_per_m2": Decimal("650.00"),
        "stock_boxes": 45,
        "description": "Sample vitrified floor tile for residential living areas (demo catalogue item).",
        "color": "#EFEAE0",
    },
    {
        "code": "SMP-DC-002",
        "name": "Sample Sandstone Double Charge",
        "brand": "Sample Brand A",
        "tile_type": "double charge",
        "length_mm": 800,
        "width_mm": 800,
        "thickness_mm": Decimal("10.0"),
        "finish": "Glossy",
        "tiles_per_box": 3,
        "price_per_m2": Decimal("820.00"),
        "stock_boxes": 30,
        "description": "Sample heavy-traffic double charge tile (demo catalogue item).",
        "color": "#D9CEBC",
    },
    {
        "code": "SMP-GVT-003",
        "name": "Sample Mist Grey GVT",
        "brand": "Sample Brand B",
        "tile_type": "GVT/PGVT",
        "length_mm": 1200,
        "width_mm": 600,
        "thickness_mm": Decimal("9.5"),
        "finish": "Satin",
        "tiles_per_box": 2,
        "price_per_m2": Decimal("800.00"),
        "stock_boxes": 25,
        "description": "Sample glazed vitrified plank-format tile (demo catalogue item).",
        "color": "#B8BDC2",
    },
    {
        "code": "SMP-FB-004",
        "name": "Sample Basalt Full Body",
        "brand": "Demo Stone Works",
        "tile_type": "full body",
        "length_mm": 600,
        "width_mm": 600,
        "thickness_mm": Decimal("12.0"),
        "finish": "Matt",
        "tiles_per_box": 3,
        "price_per_m2": Decimal("1050.00"),
        "stock_boxes": 18,
        "description": "Sample through-body commercial floor tile (demo catalogue item).",
        "color": "#4E545A",
    },
    {
        "code": "SMP-CER-005",
        "name": "Sample Terracotta Classic Ceramic",
        "brand": "Demo Ceramics",
        "tile_type": "ceramic",
        "length_mm": 300,
        "width_mm": 300,
        "thickness_mm": Decimal("7.5"),
        "finish": "Matt",
        "tiles_per_box": 10,
        "price_per_m2": Decimal("420.00"),
        "stock_boxes": 60,
        "description": "Sample standard ceramic tile for utility areas (demo catalogue item).",
        "color": "#C47A5A",
    },
    {
        "code": "SMP-POR-006",
        "name": "Sample Slate Porcelain",
        "brand": "Sample Brand B",
        "tile_type": "porcelain",
        "length_mm": 600,
        "width_mm": 1200,
        "thickness_mm": Decimal("10.0"),
        "finish": "Matt",
        "tiles_per_box": 2,
        "price_per_m2": Decimal("980.00"),
        "stock_boxes": 20,
        "description": "Sample dense low-porosity porcelain tile (demo catalogue item).",
        "color": "#6C737A",
    },
    {
        "code": "SMP-WD-007",
        "name": "Sample Oak Wooden Plank",
        "brand": "Demo Ceramics",
        "tile_type": "wooden finish",
        "length_mm": 1200,
        "width_mm": 200,
        "thickness_mm": Decimal("9.0"),
        "finish": "Rustic",
        "tiles_per_box": 6,
        "price_per_m2": Decimal("890.00"),
        "stock_boxes": 22,
        "description": "Sample wood-grain plank tile for bedrooms and balconies (demo catalogue item).",
        "color": "#A87C56",
    },
    {
        "code": "SMP-PRK-008",
        "name": "Sample Cobble Heavy Parking",
        "brand": "Demo Stone Works",
        "tile_type": "parking",
        "length_mm": 400,
        "width_mm": 400,
        "thickness_mm": Decimal("12.0"),
        "finish": "Anti-Skid",
        "tiles_per_box": 5,
        "price_per_m2": Decimal("540.00"),
        "stock_boxes": 50,
        "description": "Sample high-thickness outdoor driveway tile (demo catalogue item).",
        "color": "#7D7B76",
    },
    {
        "code": "SMP-ELV-009",
        "name": "Sample Split-Face Elevation",
        "brand": "Demo Stone Works",
        "tile_type": "elevation",
        "length_mm": 450,
        "width_mm": 300,
        "thickness_mm": Decimal("10.5"),
        "finish": "Rustic",
        "tiles_per_box": 6,
        "price_per_m2": Decimal("710.00"),
        "stock_boxes": 35,
        "description": "Sample exterior facade cladding tile (demo catalogue item).",
        "color": "#9A8F80",
    },
    {
        "code": "SMP-DW-010",
        "name": "Sample Satin Kitchen Digital Wall",
        "brand": "Sample Brand A",
        "tile_type": "digital wall",
        "length_mm": 600,
        "width_mm": 300,
        "thickness_mm": Decimal("8.0"),
        "finish": "Glossy",
        "tiles_per_box": 6,
        "price_per_m2": Decimal("560.00"),
        "stock_boxes": 40,
        "description": "Sample digital printed bathroom and kitchen wall tile (demo catalogue item).",
        "color": "#E5ECEE",
    },
    {
        "code": "SMP-3D-011",
        "name": "Sample Geometric Wave Designer/3D",
        "brand": "Demo Ceramics",
        "tile_type": "designer/3D",
        "length_mm": 600,
        "width_mm": 300,
        "thickness_mm": Decimal("8.5"),
        "finish": "Sugar",
        "tiles_per_box": 5,
        "price_per_m2": Decimal("920.00"),
        "stock_boxes": 12,
        "description": "Sample textured feature wall tile (demo catalogue item).",
        "color": "#CFD8DC",
    },
    {
        "code": "SMP-MRB-012",
        "name": "Sample Vein White Marble-Look",
        "brand": "Sample Brand B",
        "tile_type": "marble-look",
        "length_mm": 1200,
        "width_mm": 600,
        "thickness_mm": Decimal("9.0"),
        "finish": "High Gloss",
        "tiles_per_box": 2,
        "price_per_m2": Decimal("1150.00"),
        "stock_boxes": 15,
        "description": "Sample marble-vein vitrified slab (demo catalogue item).",
        "color": "#F5F4F0",
    },
    {
        "code": "SMP-LF-013",
        "name": "Sample Travertine Large-Format Slab",
        "brand": "Sample Brand B",
        "tile_type": "large-format",
        "length_mm": 1600,
        "width_mm": 800,
        "thickness_mm": Decimal("9.5"),
        "finish": "Carving",
        "tiles_per_box": 2,
        "price_per_m2": Decimal("1450.00"),
        "stock_boxes": 8,
        "description": "Sample large-format architectural slab (demo catalogue item).",
        "color": "#DED5C5",
    },
]


def _generate_sample_swatch(upload_dir: str, code: str, hex_color: str, tile_type: str) -> str:
    sample_dir = Path(upload_dir) / "sample"
    sample_dir.mkdir(parents=True, exist_ok=True)
    filepath = sample_dir / f"{code}.png"
    if not filepath.exists():
        img = Image.new("RGB", (600, 450), hex_color)
        draw = ImageDraw.Draw(img)
        # Subtle tile grid border lines for visual realism
        draw.rectangle([16, 16, 583, 433], outline="#9CA3AF", width=3)
        draw.line([300, 16, 300, 433], fill="#9CA3AF", width=2)
        draw.line([16, 225, 583, 225], fill="#9CA3AF", width=2)
        draw.text((28, 28), f"SAMPLE: {code}", fill="#1F2937")
        draw.text((28, 52), tile_type.upper(), fill="#374151")
        img.save(filepath, format="PNG")
    return f"/uploads/sample/{code}.png"


def ensure_admin_user(db: Session) -> None:
    settings = get_settings()
    existing = db.scalar(select(AdminUser).where(AdminUser.email == settings.admin_email))
    if existing is None:
        db.add(
            AdminUser(
                email=settings.admin_email,
                password_hash=hash_password(settings.admin_password),
                is_active=True,
            )
        )
        db.commit()


def seed_demo_data(db: Session) -> None:
    settings = get_settings()
    if not settings.seed_demo:
        return

    existing_settings = db.scalar(select(AdminSettings).limit(1))
    if existing_settings is None:
        db.add(
            AdminSettings(
                showroom_name="Sample Tile Showroom (Demo)",
                currency_symbol="₹",
                quote_prefix="QT",
                wastage_pct=Decimal("5.00"),
                wastage_diagonal_pct=Decimal("10.00"),
                wastage_brick_pct=Decimal("8.00"),
                wastage_herringbone_pct=Decimal("12.00"),
                wastage_chevron_pct=Decimal("15.00"),
                wastage_skirting_pct=Decimal("5.00"),
                cutting_kerf_mm=3,
                default_joint_mm=2,
                adhesive_kg_per_m2=Decimal("4.500"),
                adhesive_pack_kg=Decimal("20.00"),
                adhesive_price_per_pack=Decimal("420.00"),
                grout_depth_mm=8,
                grout_density_kg_dm3=Decimal("1.600"),
                grout_pack_kg=Decimal("1.00"),
                grout_price_per_pack=Decimal("120.00"),
                labour_rate_per_m2=Decimal("300.00"),
                skirting_labour_rate_per_m=Decimal("120.00"),
                staircase_labour_rate_per_m2=Decimal("400.00"),
                transport_flat_rate=Decimal("1200.00"),
                tile_tax_pct=Decimal("18.00"),
                adhesive_tax_pct=Decimal("18.00"),
                grout_tax_pct=Decimal("18.00"),
                labour_tax_pct=Decimal("18.00"),
                transport_tax_pct=Decimal("18.00"),
                photo_retention_hours=24,
            )
        )
        db.commit()

    existing_products = db.scalar(select(Product.id).limit(1))
    if existing_products is None:
        for idx, item in enumerate(SAMPLE_PRODUCTS):
            item_data = {k: v for k, v in item.items() if k != "color"}
            item_data["colour_hex"] = item["color"]
            item_data["suitable_parking"] = item["tile_type"] in {"parking", "full body"}
            item_data["suitable_exterior"] = item["tile_type"] in {"elevation", "full body", "porcelain"}
            item_data["low_stock_threshold_boxes"] = 10
            product = Product(**item_data, is_active=True)
            db.add(product)
            db.flush()
            record_opening_balance_if_positive(db, product)
            img_url = _generate_sample_swatch(settings.upload_dir, item["code"], item["color"], item["tile_type"])
            db.add(
                ProductImage(
                    product_id=product.id,
                    url=img_url,
                    alt_text=f"{item['name']} sample swatch",
                    sort_order=0,
                    is_primary=True,
                )
            )
        db.commit()
