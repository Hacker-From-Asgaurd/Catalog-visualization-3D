import csv
from decimal import Decimal, InvalidOperation
from io import StringIO
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.auth import create_access_token, get_current_admin, verify_password
from app.database import get_db
from app.models import TILE_TYPES, AdminSettings, AdminUser, Product, ProductImage, Quotation
from app.rate_limit import limit_admin_login
from app.routers.public import serialize_quotation_public
from app.schemas import (
    AdminLoginRequest,
    AdminSettingsSchema,
    CSVImportError,
    CSVImportIgnoredStock,
    CSVImportResponse,
    ProductCreate,
    ProductImageOut,
    ProductListResponse,
    ProductOut,
    ProductUpdate,
    QuotationAdminSummaryOut,
    QuotationPublicOut,
    TokenResponse,
)
from app.services.orders import record_opening_balance_if_positive
from app.services.pdf import generate_quotation_pdf
from app.services.uploads import save_product_image

router = APIRouter(prefix="/api/admin", tags=["admin"])

CSV_TEMPLATE = (
    "code,name,brand,tile_type,length_mm,width_mm,thickness_mm,finish,tiles_per_box,price_per_m2,stock_boxes,description,is_active\n"
    "SMP-DEMO-101,Sample Glacier Vitrified,Sample Brand A,vitrified,600,600,9.0,Glossy,4,680.00,25,Sample CSV import row,true\n"
)


@router.post("/login", response_model=TokenResponse, dependencies=[Depends(limit_admin_login)])
def admin_login(payload: AdminLoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(AdminUser).where(AdminUser.email == payload.email, AdminUser.is_active.is_(True)))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    return TokenResponse(access_token=create_access_token(user))


@router.get("/products", response_model=ProductListResponse)
def admin_list_products(
    include_inactive: bool = True,
    q: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    stmt = select(Product).options(selectinload(Product.images))
    if not include_inactive:
        stmt = stmt.where(Product.is_active.is_(True))
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(Product.code.ilike(pattern), Product.name.ilike(pattern), Product.brand.ilike(pattern)))
    all_rows = db.scalars(stmt.order_by(Product.id.desc())).all()
    total = len(all_rows)
    start = (page - 1) * page_size
    return ProductListResponse(items=list(all_rows[start : start + page_size]), total=total, page=page, page_size=page_size)


@router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def admin_create_product(
    payload: ProductCreate,
    db: Session = Depends(get_db),
    admin_user: AdminUser = Depends(get_current_admin),
):
    existing = db.scalar(select(Product).where(Product.code == payload.code))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Product code '{payload.code}' already exists")
    product = Product(**payload.model_dump())
    db.add(product)
    db.flush()
    record_opening_balance_if_positive(db, product, admin_user_id=admin_user.id)
    db.commit()
    db.refresh(product)
    return db.scalar(select(Product).options(selectinload(Product.images)).where(Product.id == product.id))


@router.put("/products/{product_id}", response_model=ProductOut)
def admin_update_product(
    product_id: int,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    product = db.scalar(select(Product).options(selectinload(Product.images)).where(Product.id == product_id))
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    updates = payload.model_dump(exclude_unset=True)
    ignored_fields: list[str] = []
    warning_message: str | None = None

    if "stock_boxes" in updates:
        submitted_stock = updates.pop("stock_boxes")
        if submitted_stock is not None and submitted_stock not in {product.on_hand_boxes, product.available_boxes}:
            ignored_fields.append("stock_boxes")
            warning_message = (
                f"Ignored stock_boxes={submitted_stock} on product edit "
                f"(on hand remains {product.on_hand_boxes}); use receipt or adjustment to change stock."
            )

    if "code" in updates and updates["code"] != product.code:
        conflict = db.scalar(select(Product).where(Product.code == updates["code"], Product.id != product_id))
        if conflict is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Product code already exists")

    for key, val in updates.items():
        setattr(product, key, val)

    db.commit()
    db.refresh(product)
    saved = db.scalar(select(Product).options(selectinload(Product.images)).where(Product.id == product.id))
    out = ProductOut.model_validate(saved)
    out.ignored_fields = ignored_fields
    out.warning_message = warning_message
    return out


@router.delete("/products/{product_id}", response_model=ProductOut)
def admin_deactivate_product(
    product_id: int,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    """Products are deactivated, never hard-deleted."""
    product = db.scalar(select(Product).options(selectinload(Product.images)).where(Product.id == product_id))
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    product.is_active = False
    db.commit()
    db.refresh(product)
    return product


@router.post("/products/{product_id}/images", response_model=ProductImageOut, status_code=status.HTTP_201_CREATED)
async def admin_upload_product_image(
    product_id: int,
    file: UploadFile = File(...),
    is_primary: bool = False,
    alt_text: str | None = None,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    product = db.scalar(select(Product).options(selectinload(Product.images)).where(Product.id == product_id))
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    url = await save_product_image(product_id, file)
    if is_primary or not product.images:
        for existing_img in product.images:
            existing_img.is_primary = False
        is_primary = True

    img = ProductImage(
        product_id=product_id,
        url=url,
        alt_text=alt_text or product.name,
        sort_order=len(product.images),
        is_primary=is_primary,
    )
    db.add(img)
    db.commit()
    db.refresh(img)
    return img


@router.delete("/products/{product_id}/images/{image_id}")
def admin_delete_product_image(
    product_id: int,
    image_id: int,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    img = db.scalar(
        select(ProductImage).where(ProductImage.id == image_id, ProductImage.product_id == product_id)
    )
    if img is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found")
    db.delete(img)
    db.commit()
    return {"deleted": True}


@router.get("/products/sample-csv")
def admin_sample_csv(_: AdminUser = Depends(get_current_admin)):
    return Response(
        content=CSV_TEMPLATE,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sample_products_import.csv"'},
    )


@router.post("/products/import-csv", response_model=CSVImportResponse)
async def admin_import_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin_user: AdminUser = Depends(get_current_admin),
):
    raw = await file.read()
    try:
        text_data = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="CSV must be UTF-8 encoded")

    reader = csv.DictReader(StringIO(text_data))
    required_cols = {
        "code",
        "name",
        "brand",
        "tile_type",
        "length_mm",
        "width_mm",
        "thickness_mm",
        "finish",
        "tiles_per_box",
        "price_per_m2",
        "stock_boxes",
    }
    if not reader.fieldnames or not required_cols.issubset(set(reader.fieldnames)):
        missing = sorted(required_cols - set(reader.fieldnames or []))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Missing required CSV columns: {', '.join(missing)}",
        )

    created = 0
    updated = 0
    errors: list[CSVImportError] = []
    ignored_stock: list[CSVImportIgnoredStock] = []

    for row_num, row in enumerate(reader, start=2):
        code = (row.get("code") or "").strip()
        try:
            tile_type = (row.get("tile_type") or "").strip()
            if tile_type not in TILE_TYPES:
                raise ValueError(f"Invalid tile_type '{tile_type}'")
            is_active_raw = (row.get("is_active") or "true").strip().lower()
            is_active = is_active_raw in {"true", "1", "yes", "y"}
            threshold_raw = (row.get("low_stock_threshold_boxes") or "").strip()
            low_stock_threshold = int(threshold_raw) if threshold_raw != "" else None
            parsed = ProductCreate(
                code=code,
                name=(row.get("name") or "").strip(),
                brand=(row.get("brand") or "").strip(),
                tile_type=tile_type,
                length_mm=int(row["length_mm"]),
                width_mm=int(row["width_mm"]),
                thickness_mm=Decimal(str(row["thickness_mm"]).strip()),
                finish=(row.get("finish") or "").strip(),
                tiles_per_box=int(row["tiles_per_box"]),
                price_per_m2=Decimal(str(row["price_per_m2"]).strip()),
                stock_boxes=int(row["stock_boxes"]),
                low_stock_threshold_boxes=low_stock_threshold,
                colour_hex=(row.get("colour_hex") or "").strip() or None,
                suitable_parking=(row.get("suitable_parking") or "false").strip().lower() in {"true", "1", "yes", "y"},
                suitable_exterior=(row.get("suitable_exterior") or "false").strip().lower() in {"true", "1", "yes", "y"},
                description=(row.get("description") or "").strip() or None,
                is_active=is_active,
            )
            existing = db.scalar(select(Product).where(Product.code == parsed.code))
            if existing is None:
                new_prod = Product(**parsed.model_dump())
                db.add(new_prod)
                db.flush()
                record_opening_balance_if_positive(db, new_prod, admin_user_id=admin_user.id)
                created += 1
            else:
                # Never alter stock on CSV import of existing products
                for k, v in parsed.model_dump(exclude={"stock_boxes"}).items():
                    if k == "low_stock_threshold_boxes" and "low_stock_threshold_boxes" not in (reader.fieldnames or []):
                        continue
                    setattr(existing, k, v)
                if parsed.stock_boxes != existing.on_hand_boxes:
                    ignored_stock.append(
                        CSVImportIgnoredStock(
                            row=row_num,
                            code=code,
                            submitted_stock_boxes=parsed.stock_boxes,
                            current_on_hand_boxes=existing.on_hand_boxes,
                            message=(
                                f"Row {row_num} ({code}): ignored stock_boxes={parsed.stock_boxes}; "
                                f"existing stock remains {existing.on_hand_boxes} on hand (use receipt or adjustment)."
                            ),
                        )
                    )
                updated += 1
        except (ValueError, InvalidOperation, KeyError) as exc:
            errors.append(CSVImportError(row=row_num, code=code or None, error=str(exc)))

    db.commit()
    return CSVImportResponse(created=created, updated=updated, errors=errors, ignored_stock=ignored_stock)


@router.get("/settings", response_model=AdminSettingsSchema)
def admin_get_settings(
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    row = db.scalar(select(AdminSettings).limit(1))
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Settings not configured yet")
    return row


@router.put("/settings", response_model=AdminSettingsSchema)
def admin_upsert_settings(
    payload: AdminSettingsSchema,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    row = db.scalar(select(AdminSettings).limit(1))
    if row is None:
        row = AdminSettings(**payload.model_dump())
        db.add(row)
    else:
        for k, v in payload.model_dump().items():
            setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return row


@router.get("/quotations", response_model=list[QuotationAdminSummaryOut])
def admin_list_quotations(
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    stmt = select(Quotation)
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Quotation.quote_number.ilike(pattern),
                Quotation.customer_name.ilike(pattern),
                Quotation.customer_phone.ilike(pattern),
            )
        )
    rows = db.scalars(stmt.order_by(Quotation.created_at.desc(), Quotation.id.desc()).limit(limit)).all()
    return [
        QuotationAdminSummaryOut(
            id=r.id,
            quote_number=r.quote_number,
            public_token=r.public_token,
            customer_name=r.customer_name,
            customer_phone=r.customer_phone,
            grand_total=Decimal(r.grand_total),
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/quotations/{quote_number}", response_model=QuotationPublicOut)
def admin_get_quotation_by_number(
    quote_number: str,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    quotation = db.scalar(
        select(Quotation)
        .options(selectinload(Quotation.rooms), selectinload(Quotation.surfaces), selectinload(Quotation.lines))
        .where(Quotation.quote_number == quote_number)
    )
    if quotation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quotation not found")
    return serialize_quotation_public(quotation)


@router.get("/quotations/{quote_number}/pdf")
def admin_get_quotation_pdf_by_number(
    quote_number: str,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    quotation = db.scalar(
        select(Quotation)
        .options(selectinload(Quotation.rooms), selectinload(Quotation.surfaces), selectinload(Quotation.lines))
        .where(Quotation.quote_number == quote_number)
    )
    if quotation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quotation not found")
    pdf_bytes = generate_quotation_pdf(quotation)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{quotation.quote_number}.pdf"'},
    )
