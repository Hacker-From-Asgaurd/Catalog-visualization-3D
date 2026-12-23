"""Private room photo upload, EXIF stripping, retention purge, and quad/scale validation."""

from __future__ import annotations

from datetime import timedelta
from io import BytesIO
import math
from pathlib import Path
import secrets
import shutil
from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError
from shapely.geometry import Polygon
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AdminSettings, Product, RoomPhoto, utcnow
from app.services.segmentation import (
    MODEL_ID,
    MODEL_VERSION,
    ONNX_EXPORT_LICENSE,
    ORIGINAL_LICENSE,
    SegmentationResult,
    segment_image_click_assisted,
)

ALLOWED_PHOTO_CONTENT_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
ALLOWED_PHOTO_FORMATS = {"JPEG": (".jpg", "image/jpeg"), "PNG": (".png", "image/png"), "WEBP": (".webp", "image/webp")}


class QuadValidationError(ValueError):
    pass


def validate_perspective_quad(corners: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Validate 4 corners forming a non-crossed, non-degenerate convex quad (outside-photo coords allowed)."""
    if len(corners) != 4:
        raise QuadValidationError("Exactly 4 corners are required.")

    cleaned: list[tuple[float, float]] = []
    for x, y in corners:
        fx, fy = float(x), float(y)
        if not (math.isfinite(fx) and math.isfinite(fy)):
            raise QuadValidationError("Quad corner coordinates must be finite numbers.")
        if abs(fx) > 10.0 or abs(fy) > 10.0:
            raise QuadValidationError("Quad corner coordinates exceed allowed range [-10, 10].")
        cleaned.append((fx, fy))

    # Reject duplicate or near-coincident vertices
    for i in range(4):
        for j in range(i + 1, 4):
            if math.hypot(cleaned[i][0] - cleaned[j][0], cleaned[i][1] - cleaned[j][1]) < 1e-4:
                raise QuadValidationError("Degenerate quad: two corners are identical or too close.")

    # Cross products of consecutive edge pairs must all be nonzero and strictly share sign (convex, non-crossed)
    signs: list[int] = []
    for i in range(4):
        p0 = cleaned[i]
        p1 = cleaned[(i + 1) % 4]
        p2 = cleaned[(i + 2) % 4]
        dx1, dy1 = p1[0] - p0[0], p1[1] - p0[1]
        dx2, dy2 = p2[0] - p1[0], p2[1] - p1[1]
        cross = dx1 * dy2 - dy1 * dx2
        if abs(cross) <= 1e-6:
            raise QuadValidationError("Degenerate quad: corners are collinear or form zero-area edges.")
        signs.append(1 if cross > 0 else -1)

    if len(set(signs)) != 1:
        raise QuadValidationError("Crossed or non-convex quad is not allowed.")

    poly = Polygon(cleaned)
    if not poly.is_valid or not poly.is_simple or poly.area <= 1e-4:
        raise QuadValidationError("Crossed or zero-area quad is not allowed.")

    return cleaned


def _photo_artifact_dir(photo_token: str) -> Path:
    cfg = get_settings()
    return Path(cfg.private_room_upload_dir) / photo_token


def delete_photo_artifacts_and_row(db: Session, photo: RoomPhoto) -> None:
    """Remove room photo file, cached embeddings, generated masks, directory, and DB row."""
    for p_str in (photo.file_path, photo.embedding_path, photo.mask_path):
        if p_str:
            Path(p_str).unlink(missing_ok=True)
    artifact_dir = _photo_artifact_dir(photo.photo_token)
    if artifact_dir.exists():
        shutil.rmtree(artifact_dir, ignore_errors=True)
    db.delete(photo)


def purge_expired_photos(db: Session) -> int:
    now = utcnow()
    expired = db.scalars(select(RoomPhoto).where(RoomPhoto.expires_at <= now)).all()
    count = len(expired)
    if count == 0:
        return 0
    for photo in expired:
        delete_photo_artifacts_and_row(db, photo)
    db.commit()
    return count


def get_active_photo_or_404(db: Session, photo_token: str) -> RoomPhoto:
    photo = db.scalar(select(RoomPhoto).where(RoomPhoto.photo_token == photo_token))
    if photo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room photo not found")
    expires_at = photo.expires_at
    if expires_at.tzinfo is None:
        from datetime import timezone
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= utcnow():
        delete_photo_artifacts_and_row(db, photo)
        db.commit()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room photo has expired")
    if not Path(photo.file_path).is_file():
        delete_photo_artifacts_and_row(db, photo)
        db.commit()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room photo file unavailable")
    return photo


async def save_private_room_photo(
    db: Session,
    *,
    file: UploadFile,
    consent_accepted: bool,
) -> tuple[RoomPhoto, int]:
    if not consent_accepted:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Explicit user consent is required before uploading a room photo.",
        )

    admin_settings = db.scalar(select(AdminSettings).limit(1))
    if admin_settings is None or admin_settings.photo_retention_hours is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Room photo retention period is not configured in Admin Settings.",
        )
    retention_hours = int(admin_settings.photo_retention_hours)

    # Prune expired photos on upload
    purge_expired_photos(db)

    cfg = get_settings()
    if file.content_type and file.content_type.lower() not in ALLOWED_PHOTO_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only JPEG, PNG, and WebP room photos are allowed.",
        )

    data = await file.read(cfg.max_photo_upload_bytes + 1)
    if len(data) > cfg.max_photo_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Room photo exceeds maximum size of {cfg.max_photo_upload_bytes // (1024 * 1024)} MB.",
        )
    if len(data) == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded photo is empty.")

    prev_max = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = cfg.max_photo_pixels
    try:
        with Image.open(BytesIO(data)) as raw_img:
            img_format = raw_img.format
            if img_format not in ALLOWED_PHOTO_FORMATS:
                raise HTTPException(
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                    detail="Only JPEG, PNG, and WebP images are supported.",
                )
            w_raw, h_raw = raw_img.size
            if (
                w_raw <= 0
                or h_raw <= 0
                or w_raw > cfg.max_photo_dimension_px
                or h_raw > cfg.max_photo_dimension_px
                or (w_raw * h_raw) > cfg.max_photo_pixels
            ):
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail=(
                        f"Decoded photo dimensions ({w_raw}x{h_raw}) exceed limits "
                        f"({cfg.max_photo_dimension_px}px max side, {cfg.max_photo_pixels} max pixels)."
                    ),
                )

            oriented = ImageOps.exif_transpose(raw_img)
            rgb = oriented.convert("RGB")
            w_final, h_final = rgb.size
            # Rebuild clean pixel image with zero EXIF/XMP/IPTC/ICC metadata
            stripped = Image.frombytes("RGB", (w_final, h_final), rgb.tobytes())
    except HTTPException:
        raise
    except (Image.DecompressionBombError, UnidentifiedImageError, Exception) as exc:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Invalid or oversized image file: {exc}",
        )
    finally:
        Image.MAX_IMAGE_PIXELS = prev_max

    ext, mime_type = ALLOWED_PHOTO_FORMATS[img_format]
    save_buf = BytesIO()
    if img_format == "PNG":
        stripped.save(save_buf, format="PNG")
    elif img_format == "WEBP":
        stripped.save(save_buf, format="WEBP", quality=92)
    else:
        stripped.save(save_buf, format="JPEG", quality=92)
    clean_bytes = save_buf.getvalue()

    photo_token = secrets.token_urlsafe(32)
    photo_dir = _photo_artifact_dir(photo_token)
    photo_dir.mkdir(parents=True, exist_ok=True)
    dest_file = photo_dir / f"room{ext}"
    dest_file.write_bytes(clean_bytes)

    now = utcnow()
    row = RoomPhoto(
        photo_token=photo_token,
        file_path=str(dest_file),
        embedding_path=None,
        mask_path=None,
        mime_type=mime_type,
        width_px=w_final,
        height_px=h_final,
        consent_accepted_at=now,
        expires_at=now + timedelta(hours=retention_hours),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, retention_hours


def run_photo_segmentation(
    db: Session,
    *,
    photo_token: str,
    surface_type: str,
    points: list[tuple[float, float, int]],
) -> dict:
    photo = get_active_photo_or_404(db, photo_token)
    cfg = get_settings()
    photo_dir = _photo_artifact_dir(photo_token)
    emb_path = photo_dir / "embedding.npz"
    mask_path = photo_dir / "mask.png"

    res: SegmentationResult = segment_image_click_assisted(
        image_path=Path(photo.file_path),
        surface_type=surface_type,
        points=points,
        model_dir=Path(cfg.segmentation_model_dir),
        segmentation_enabled=cfg.segmentation_enabled,
        embedding_cache_path=emb_path,
        mask_output_path=mask_path,
    )
    changed = False
    if emb_path.is_file() and photo.embedding_path != str(emb_path):
        photo.embedding_path = str(emb_path)
        changed = True
    if res.model_used and mask_path.is_file() and photo.mask_path != str(mask_path):
        photo.mask_path = str(mask_path)
        changed = True
    if changed:
        db.commit()

    return {
        "photo_token": photo.photo_token,
        "surface_type": surface_type,
        "model_used": res.model_used,
        "model_id": MODEL_ID,
        "model_version": MODEL_VERSION,
        "original_license": ORIGINAL_LICENSE,
        "onnx_export_license": ONNX_EXPORT_LICENSE,
        "fallback_reason": res.fallback_reason,
        "latency_ms": res.latency_ms,
        "mask_png_base64": res.mask_png_base64,
        "suggested_corners": res.suggested_corners,
    }


def validate_overlay_scaling(
    db: Session,
    *,
    photo_token: str,
    product_id: int,
    surface_type: str,
    approximate_width_mm: float,
    approximate_length_mm: float,
    corners: list[tuple[float, float]],
    tile_orientation: str,
) -> dict:
    get_active_photo_or_404(db, photo_token)
    prod = db.scalar(select(Product).where(Product.id == product_id, Product.is_active.is_(True)))
    if prod is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found or inactive")

    try:
        cleaned_corners = validate_perspective_quad(corners)
    except QuadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))

    tile_x_mm = float(prod.length_mm if tile_orientation == "lengthwise" else prod.width_mm)
    tile_y_mm = float(prod.width_mm if tile_orientation == "lengthwise" else prod.length_mm)
    repeats_x = round(float(approximate_width_mm) / tile_x_mm, 4)
    repeats_y = round(float(approximate_length_mm) / tile_y_mm, 4)

    return {
        "valid": True,
        "repeats_x": repeats_x,
        "repeats_y": repeats_y,
        "corners": cleaned_corners,
        "approximate_notice": "Approximate visualization",
        "scaling_note": f"Preview scale only ({surface_type}) — never used for measurements or quotations.",
    }
