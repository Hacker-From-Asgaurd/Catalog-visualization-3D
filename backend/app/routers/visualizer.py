from pathlib import Path
from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.auth import get_current_admin
from app.database import get_db
from app.models import AdminUser
from app.rate_limit import limit_photo_upload, limit_segmentation
from app.schemas import (
    PurgePhotosResponse,
    RoomPhotoUploadOut,
    SegmentSurfaceRequest,
    SegmentSurfaceResponse,
    ValidateOverlayRequest,
    ValidateOverlayResponse,
)
from app.services.visualizer import (
    delete_photo_artifacts_and_row,
    get_active_photo_or_404,
    purge_expired_photos,
    run_photo_segmentation,
    save_private_room_photo,
    validate_overlay_scaling,
)

router = APIRouter(tags=["visualizer"])


@router.post(
    "/api/visualizer/photos",
    response_model=RoomPhotoUploadOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_photo_upload)],
)
async def upload_room_photo(
    file: UploadFile = File(...),
    consent_accepted: bool = Form(False),
    db: Session = Depends(get_db),
):
    photo, retention_hours = await save_private_room_photo(
        db,
        file=file,
        consent_accepted=consent_accepted,
    )
    return RoomPhotoUploadOut(
        photo_token=photo.photo_token,
        width_px=photo.width_px,
        height_px=photo.height_px,
        mime_type=photo.mime_type,
        expires_at=photo.expires_at,
        retention_hours=retention_hours,
    )


@router.get("/api/visualizer/photos/{photo_token}")
def get_room_photo(photo_token: str, db: Session = Depends(get_db)):
    photo = get_active_photo_or_404(db, photo_token)
    content = Path(photo.file_path).read_bytes()
    return Response(
        content=content,
        media_type=photo.mime_type,
        headers={
            "Cache-Control": "no-store, private",
            "X-Robots-Tag": "noindex, nofollow",
        },
    )


@router.delete("/api/visualizer/photos/{photo_token}")
def delete_room_photo(photo_token: str, db: Session = Depends(get_db)):
    photo = get_active_photo_or_404(db, photo_token)
    delete_photo_artifacts_and_row(db, photo)
    db.commit()
    return {"deleted": True}


@router.post(
    "/api/visualizer/photos/{photo_token}/segment",
    response_model=SegmentSurfaceResponse,
    dependencies=[Depends(limit_segmentation)],
)
def segment_room_photo(
    photo_token: str,
    payload: SegmentSurfaceRequest,
    db: Session = Depends(get_db),
):
    pts = [(p.x, p.y, p.label) for p in payload.points]
    res = run_photo_segmentation(
        db,
        photo_token=photo_token,
        surface_type=payload.surface_type,
        points=pts,
    )
    return SegmentSurfaceResponse(**res)


@router.post(
    "/api/visualizer/photos/{photo_token}/validate-overlay",
    response_model=ValidateOverlayResponse,
)
def validate_visualizer_overlay(
    photo_token: str,
    payload: ValidateOverlayRequest,
    db: Session = Depends(get_db),
):
    res = validate_overlay_scaling(
        db,
        photo_token=photo_token,
        product_id=payload.product_id,
        surface_type=payload.surface_type,
        approximate_width_mm=payload.approximate_width_mm,
        approximate_length_mm=payload.approximate_length_mm,
        corners=payload.corners,
        tile_orientation=payload.tile_orientation,
    )
    return ValidateOverlayResponse(**res)


@router.post("/api/admin/visualizer/purge-expired", response_model=PurgePhotosResponse)
def admin_purge_expired_photos(
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    count = purge_expired_photos(db)
    return PurgePhotosResponse(purged_count=count)
