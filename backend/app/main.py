import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import SessionLocal
from app.rate_limit import (
    admin_login_limiter,
    calculator_preview_limiter,
    photo_upload_limiter,
    quotation_create_limiter,
    segmentation_limiter,
)
from app.routers import admin, admin_orders, public, visualizer
from app.services.seed import ensure_admin_user, seed_demo_data
from app.services.visualizer import purge_expired_photos


async def _photo_purge_loop(interval_seconds: int) -> None:
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            with SessionLocal() as db:
                purge_expired_photos(db)
        except Exception:
            pass


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    Path(settings.private_room_upload_dir).mkdir(parents=True, exist_ok=True)
    admin_login_limiter.configure(settings.admin_login_rate_limit, settings.admin_login_rate_window_seconds)
    quotation_create_limiter.configure(
        settings.quotation_create_rate_limit, settings.quotation_create_rate_window_seconds
    )
    calculator_preview_limiter.configure(
        settings.calculator_preview_rate_limit, settings.calculator_preview_rate_window_seconds
    )
    photo_upload_limiter.configure(settings.photo_upload_rate_limit, settings.photo_upload_rate_window_seconds)
    segmentation_limiter.configure(settings.segmentation_rate_limit, settings.segmentation_rate_window_seconds)

    with SessionLocal() as db:
        ensure_admin_user(db)
        seed_demo_data(db)
        purge_expired_photos(db)

    # Scheduled purge runs at least hourly (<= 3600 seconds)
    interval_seconds = min(3600, max(10, int(settings.photo_purge_interval_seconds)))
    purge_task = asyncio.create_task(_photo_purge_loop(interval_seconds))
    try:
        yield
    finally:
        purge_task.cancel()
        with suppress(asyncio.CancelledError):
            await purge_task


def create_app() -> FastAPI:
    settings = get_settings()
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    Path(settings.private_room_upload_dir).mkdir(parents=True, exist_ok=True)

    app = FastAPI(title="Tile Showroom API", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Public product images ONLY; private room photos are never mounted here.
    app.mount("/uploads", StaticFiles(directory=settings.upload_dir), name="uploads")
    app.include_router(public.router)
    app.include_router(admin.router)
    app.include_router(admin_orders.router)
    app.include_router(visualizer.router)
    return app


app = create_app()
