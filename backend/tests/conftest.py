from collections.abc import Generator
from decimal import Decimal
import os
from pathlib import Path
import tempfile

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Configure isolated test environment before importing app modules
_TMP_DIR = tempfile.mkdtemp(prefix="tiles_test_")
_TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
os.environ["DATABASE_URL"] = _TEST_DB_URL or "sqlite://"
os.environ["UPLOAD_DIR"] = str(Path(_TMP_DIR) / "uploads")
os.environ["PRIVATE_ROOM_UPLOAD_DIR"] = str(Path(_TMP_DIR) / "private_uploads")
os.environ["SEED_DEMO"] = "false"
os.environ["WHATSAPP_BUSINESS_NUMBER"] = "919876543210"
os.environ["PUBLIC_APP_URL"] = "https://showroom.example.com"
os.environ["ADMIN_EMAIL"] = "admin@test.local"
os.environ["ADMIN_PASSWORD"] = "testpass123"
os.environ["MAX_UPLOAD_BYTES"] = "102400"  # 100 KB for fast upload limit testing

from app.config import get_settings
get_settings.cache_clear()

from app.auth import hash_password
from app.database import get_db
from app.main import create_app
from app.models import AdminSettings, AdminUser, Base, Product
from app.rate_limit import (
    admin_login_limiter,
    calculator_preview_limiter,
    photo_upload_limiter,
    quotation_create_limiter,
    segmentation_limiter,
)


_BACKEND_DIR = Path(__file__).resolve().parents[1]


def run_alembic_upgrade(target_url: str, revision: str = "head") -> None:
    prev_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = target_url
    get_settings.cache_clear()
    try:
        cfg = AlembicConfig(str(_BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
        cfg.set_main_option("path_separator", "os")
        cfg.set_main_option("sqlalchemy.url", target_url)
        alembic_command.upgrade(cfg, revision)
    finally:
        if prev_url is not None:
            os.environ["DATABASE_URL"] = prev_url
        get_settings.cache_clear()


@pytest.fixture()
def db_engine():
    if _TEST_DB_URL:
        if not _TEST_DB_URL.startswith("postgresql"):
            raise RuntimeError(f"TEST_DATABASE_URL must be PostgreSQL, got {_TEST_DB_URL}")
        engine = create_engine(_TEST_DB_URL, pool_pre_ping=True)
        assert engine.dialect.name == "postgresql"
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
        run_alembic_upgrade(_TEST_DB_URL, "head")
        yield engine
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
        engine.dispose()
    else:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        yield engine
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def db_session(db_engine) -> Generator[Session, None, None]:
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    with TestingSessionLocal() as db:
        yield db


@pytest.fixture()
def client(db_engine, db_session, monkeypatch) -> Generator[TestClient, None, None]:
    import app.main as main_module

    admin_login_limiter.reset()
    quotation_create_limiter.reset()
    calculator_preview_limiter.reset()
    photo_upload_limiter.reset()
    segmentation_limiter.reset()
    admin_login_limiter.configure(10, 60)
    quotation_create_limiter.configure(20, 60)
    calculator_preview_limiter.configure(60, 60)
    photo_upload_limiter.configure(20, 60)
    segmentation_limiter.configure(30, 60)

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    monkeypatch.setattr(main_module, "SessionLocal", TestingSessionLocal)

    app = create_app()

    def override_get_db():
        with TestingSessionLocal() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def seeded_settings(db_session: Session) -> AdminSettings:
    s = AdminSettings(
        showroom_name="Sample Test Showroom",
        currency_symbol="₹",
        quote_prefix="QT",
        wastage_pct=Decimal("5.00"),
        default_joint_mm=2,
        adhesive_kg_per_m2=Decimal("4.500"),
        adhesive_pack_kg=Decimal("20.00"),
        adhesive_price_per_pack=Decimal("400.00"),
        grout_depth_mm=8,
        grout_density_kg_dm3=Decimal("1.600"),
        grout_pack_kg=Decimal("1.00"),
        grout_price_per_pack=Decimal("100.00"),
        labour_rate_per_m2=Decimal("300.00"),
        transport_flat_rate=Decimal("1000.00"),
        tile_tax_pct=Decimal("18.00"),
        adhesive_tax_pct=Decimal("18.00"),
        grout_tax_pct=Decimal("18.00"),
        labour_tax_pct=Decimal("18.00"),
        transport_tax_pct=Decimal("18.00"),
    )
    db_session.add(s)
    db_session.commit()
    db_session.refresh(s)
    return s


def make_product(
    db: Session,
    *,
    code: str = "SMP-1206",
    name: str = "Sample Test Tile",
    brand: str = "Sample Brand",
    tile_type: str = "vitrified",
    length_mm: int = 1200,
    width_mm: int = 600,
    thickness_mm: Decimal = Decimal("9.5"),
    finish: str = "Glossy",
    tiles_per_box: int = 2,
    price_per_m2: Decimal = Decimal("800.00"),
    stock_boxes: int = 50,
    low_stock_threshold_boxes: int | None = None,
    is_active: bool = True,
    record_ledger: bool = True,
) -> Product:
    from app.services.orders import record_opening_balance_if_positive

    p = Product(
        code=code,
        name=name,
        brand=brand,
        tile_type=tile_type,
        length_mm=length_mm,
        width_mm=width_mm,
        thickness_mm=thickness_mm,
        finish=finish,
        tiles_per_box=tiles_per_box,
        price_per_m2=price_per_m2,
        stock_boxes=stock_boxes,
        low_stock_threshold_boxes=low_stock_threshold_boxes,
        is_active=is_active,
    )
    db.add(p)
    db.flush()
    if record_ledger:
        record_opening_balance_if_positive(db, p)
    db.commit()
    db.refresh(p)
    return p
