from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import SessionLocal
from app.rate_limit import admin_login_limiter, calculator_preview_limiter, quotation_create_limiter
from app.routers import admin, admin_orders, public
from app.services.seed import ensure_admin_user, seed_demo_data


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    admin_login_limiter.configure(settings.admin_login_rate_limit, settings.admin_login_rate_window_seconds)
    quotation_create_limiter.configure(
        settings.quotation_create_rate_limit, settings.quotation_create_rate_window_seconds
    )
    calculator_preview_limiter.configure(
        settings.calculator_preview_rate_limit, settings.calculator_preview_rate_window_seconds
    )

    with SessionLocal() as db:
        ensure_admin_user(db)
        seed_demo_data(db)

    yield


def create_app() -> FastAPI:
    settings = get_settings()
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)

    app = FastAPI(title="Tile Showroom API", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.mount("/uploads", StaticFiles(directory=settings.upload_dir), name="uploads")
    app.include_router(public.router)
    app.include_router(admin.router)
    app.include_router(admin_orders.router)
    return app


app = create_app()
