from functools import lru_cache
from pathlib import Path
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine.url import make_url

INSECURE_JWT_SECRETS = {
    "",
    "change-this-secret-in-production-min-32-chars",
    "replace-with-random-secret-at-least-32-chars",
    "secret",
    "dev-secret",
}
INSECURE_ADMIN_PASSWORDS = {
    "",
    "admin12345",
    "replace-with-strong-admin-password",
    "admin",
    "password",
    "changeme",
}
INSECURE_DB_PASSWORDS = {
    "",
    "tiles",
    "replace-with-strong-db-password",
    "postgres",
    "password",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"

    database_url: str = "postgresql+psycopg://tiles:tiles@localhost:5432/tiles"
    jwt_secret: str = "change-this-secret-in-production-min-32-chars"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    admin_email: str = "admin@showroom.local"
    admin_password: str = "admin12345"

    whatsapp_business_number: str = "919999999999"
    public_app_url: str = "http://localhost:3000"

    seed_demo: bool = False

    upload_dir: str = str(Path(__file__).resolve().parent.parent / "uploads")
    private_room_upload_dir: str = str(Path(__file__).resolve().parent.parent / "private_uploads")
    max_upload_bytes: int = 5 * 1024 * 1024  # 5 MB
    max_photo_upload_bytes: int = 10 * 1024 * 1024  # 10 MB
    max_photo_dimension_px: int = 6000
    max_photo_pixels: int = 25_000_000
    photo_purge_interval_seconds: int = 1800

    segmentation_enabled: bool = True
    segmentation_model_dir: str = str(
        Path(__file__).resolve().parent.parent / "models" / "sam2.1-hiera-tiny-ONNX"
    )

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    admin_login_rate_limit: int = 10
    admin_login_rate_window_seconds: int = 60
    quotation_create_rate_limit: int = 20
    quotation_create_rate_window_seconds: int = 60
    calculator_preview_rate_limit: int = 60
    calculator_preview_rate_window_seconds: int = 60
    photo_upload_rate_limit: int = 20
    photo_upload_rate_window_seconds: int = 60
    segmentation_rate_limit: int = 30
    segmentation_rate_window_seconds: int = 60

    max_surface_dimension_mm: int = 25000
    max_tiles_per_surface: int = 2500
    max_total_tiles_per_request: int = 6000

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.app_env.strip().lower() not in {"prod", "production"}:
            return self

        jwt_val = (self.jwt_secret or "").strip()
        if jwt_val in INSECURE_JWT_SECRETS or len(jwt_val) < 32:
            raise ValueError("Refusing to start in production with a default or weak JWT_SECRET (min 32 chars).")

        admin_pw = (self.admin_password or "").strip()
        if admin_pw in INSECURE_ADMIN_PASSWORDS or len(admin_pw) < 10:
            raise ValueError("Refusing to start in production with a default or weak ADMIN_PASSWORD.")

        parsed_url = make_url(self.database_url)
        if parsed_url.drivername.startswith("postgresql"):
            db_pw = (parsed_url.password or "").strip()
            if db_pw in INSECURE_DB_PASSWORDS:
                raise ValueError("Refusing to start in production with a default or empty database password.")

        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
