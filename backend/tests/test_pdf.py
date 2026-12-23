from decimal import Decimal
from io import BytesIO
from pypdf import PdfReader

from app.services.calculator import PROVISIONAL_NOTICE
from tests.conftest import make_product


def test_item_8_pdf_embeds_unicode_ttf_renders_rupee_and_provisional_notice(client, db_session, seeded_settings):
    """Item 8: Embed Unicode TTF font in PDF, test that ₹ renders, and include provisional disclaimer."""
    tile = make_product(
        db_session,
        code="SMP-PDF",
        name="Sample Marble Tile",
        length_mm=1200,
        width_mm=600,
        tiles_per_box=2,
        price_per_m2=Decimal("800.00"),
    )

    create_res = client.post(
        "/api/quotations",
        json={
            "surfaces": [
                {
                    "product_id": tile.id,
                    "surface_type": "floor",
                    "label": "Living Room",
                    "length_mm": 4000,
                    "width_mm": 3000,
                    "joint_mm": 2,
                }
            ],
            "include_adhesive": False,
            "include_grout": False,
            "include_labour": True,
            "include_transport": False,
            "customer_name": "Sample Customer",
        },
    )
    assert create_res.status_code == 201
    q = create_res.json()

    pdf_res = client.get(f"/api/quotations/{q['public_token']}/pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    pdf_bytes = pdf_res.content
    assert pdf_bytes.startswith(b"%PDF-")

    reader = PdfReader(BytesIO(pdf_bytes))
    extracted_text = "\n".join(page.extract_text() or "" for page in reader.pages)

    # Verify Unicode ₹ renders cleanly in extracted PDF text
    assert "₹" in extracted_text
    assert "19,200.96" in extracted_text
    assert PROVISIONAL_NOTICE in extracted_text
    assert q["quote_number"] in extracted_text

    # Verify embedded TrueType font (/FontFile2 & DejaVuSans) exists in PDF objects
    raw_lower = pdf_bytes
    assert b"DejaVuSans" in raw_lower
    assert b"/FontFile2" in raw_lower
