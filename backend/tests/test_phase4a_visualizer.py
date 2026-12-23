from datetime import timedelta
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from PIL import Image
import pytest

from app.config import get_settings
from app.models import RoomPhoto, utcnow
from app.rate_limit import photo_upload_limiter, segmentation_limiter
from app.services.segmentation import (
    MODEL_VERSION,
    ONNX_EXPORT_LICENSE,
    ORIGINAL_LICENSE,
    verify_pinned_weights,
)
from app.services.visualizer import QuadValidationError, purge_expired_photos, validate_perspective_quad
from tests.conftest import make_product


def _make_jpeg_with_exif_and_gps(width: int = 800, height: int = 600) -> bytes:
    img = Image.new("RGB", (width, height), (210, 195, 175))
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation = Rotate 90 CW
    exif[0x010F] = "SampleCameraMaker"
    exif[0x8825] = {1: "N", 2: (Fraction(19, 1), Fraction(4, 1), Fraction(0, 1))}  # GPS IFD
    buf = BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def test_consent_exif_stripping_privacy_and_pixel_limits(client, db_session, seeded_settings, monkeypatch):
    seeded_settings.photo_retention_hours = 24
    db_session.commit()

    raw_jpg = _make_jpeg_with_exif_and_gps(800, 600)

    # 1. Missing or false consent is rejected (422)
    no_consent = client.post(
        "/api/visualizer/photos",
        files={"file": ("room.jpg", raw_jpg, "image/jpeg")},
        data={"consent_accepted": "false"},
    )
    assert no_consent.status_code == 422

    # 2. Valid upload succeeds -> EXIF stripped, orientation transposed (600x800), stored privately
    ok = client.post(
        "/api/visualizer/photos",
        files={"file": ("room.jpg", raw_jpg, "image/jpeg")},
        data={"consent_accepted": "true"},
    )
    assert ok.status_code == 201
    meta = ok.json()
    token = meta["photo_token"]
    assert meta["width_px"] == 600 and meta["height_px"] == 800  # EXIF orientation 6 rotated 800x600 -> 600x800
    assert meta["approximate_notice"] == "Approximate visualization"

    # Saved private image has zero EXIF metadata and is NOT on public /uploads
    photo_row = db_session.query(RoomPhoto).filter_by(photo_token=token).one()
    saved_path = Path(photo_row.file_path)
    assert saved_path.is_file()
    assert str(get_settings().private_room_upload_dir) in str(saved_path)
    assert str(get_settings().upload_dir) not in str(saved_path)
    with Image.open(saved_path) as clean_img:
        assert len(clean_img.getexif()) == 0

    # Token-gated GET works with Cache-Control: no-store
    get_res = client.get(f"/api/visualizer/photos/{token}")
    assert get_res.status_code == 200
    assert "no-store" in get_res.headers.get("cache-control", "")

    # 3. Decoded pixel dimension limit rejects oversized images
    monkeypatch.setenv("MAX_PHOTO_DIMENSION_PX", "500")
    monkeypatch.setenv("MAX_PHOTO_PIXELS", "250000")
    get_settings.cache_clear()
    too_big = _make_jpeg_with_exif_and_gps(700, 700)
    big_res = client.post(
        "/api/visualizer/photos",
        files={"file": ("big.jpg", too_big, "image/jpeg")},
        data={"consent_accepted": "true"},
    )
    assert big_res.status_code == 413
    monkeypatch.delenv("MAX_PHOTO_DIMENSION_PX", raising=False)
    monkeypatch.delenv("MAX_PHOTO_PIXELS", raising=False)
    get_settings.cache_clear()


def test_immediate_expiry_404_hourly_purge_and_full_deletion(client, db_session, seeded_settings):
    seeded_settings.photo_retention_hours = 12
    db_session.commit()

    jpg = _make_jpeg_with_exif_and_gps(640, 480)
    up = client.post(
        "/api/visualizer/photos",
        files={"file": ("room.jpg", jpg, "image/jpeg")},
        data={"consent_accepted": "true"},
    ).json()
    token = up["photo_token"]

    # Simulate saved embedding & mask files tracked on RoomPhoto
    row = db_session.query(RoomPhoto).filter_by(photo_token=token).one()
    saved_file = Path(row.file_path)
    photo_dir = saved_file.parent
    emb_path = photo_dir / "embedding.npz"
    mask_path = photo_dir / "mask.png"
    emb_path.write_bytes(b"fake-emb")
    mask_path.write_bytes(b"fake-mask")
    row.embedding_path = str(emb_path)
    row.mask_path = str(mask_path)
    db_session.commit()

    # Delete removes photo file, mask, cached embedding, and DB row
    del_res = client.delete(f"/api/visualizer/photos/{token}")
    assert del_res.status_code == 200
    assert not saved_file.exists()
    assert not emb_path.exists()
    assert not mask_path.exists()
    assert not photo_dir.exists()
    assert client.get(f"/api/visualizer/photos/{token}").status_code == 404

    # Upload another photo and expire it -> GET must immediately return 404 and delete artifacts
    up2 = client.post(
        "/api/visualizer/photos",
        files={"file": ("exp.jpg", jpg, "image/jpeg")},
        data={"consent_accepted": "true"},
    ).json()
    row2 = db_session.query(RoomPhoto).filter_by(photo_token=up2["photo_token"]).one()
    exp_file = Path(row2.file_path)
    row2.expires_at = utcnow() - timedelta(minutes=5)
    db_session.commit()

    assert client.get(f"/api/visualizer/photos/{up2['photo_token']}").status_code == 404
    assert not exp_file.exists()

    # Scheduled / admin purge deletes expired entries
    up3 = client.post(
        "/api/visualizer/photos",
        files={"file": ("exp2.jpg", jpg, "image/jpeg")},
        data={"consent_accepted": "true"},
    ).json()
    row3 = db_session.query(RoomPhoto).filter_by(photo_token=up3["photo_token"]).one()
    row3.expires_at = utcnow() - timedelta(seconds=1)
    db_session.commit()

    assert purge_expired_photos(db_session) == 1
    assert get_settings().photo_purge_interval_seconds <= 3600


def test_quad_validation_outside_bounds_and_scaling_preview_only(client, db_session, seeded_settings):
    seeded_settings.photo_retention_hours = 24
    db_session.commit()

    tile = make_product(db_session, code="SMP-VIS", length_mm=1200, width_mm=600)
    up = client.post(
        "/api/visualizer/photos",
        files={"file": ("r.jpg", _make_jpeg_with_exif_and_gps(640, 480), "image/jpeg")},
        data={"consent_accepted": "true"},
    ).json()
    token = up["photo_token"]

    # Corners extending outside the photo [0, 1] are allowed
    ok = client.post(
        f"/api/visualizer/photos/{token}/validate-overlay",
        json={
            "product_id": tile.id,
            "surface_type": "floor",
            "approximate_width_mm": 3600,
            "approximate_length_mm": 4800,
            "corners": [[-0.2, 0.55], [1.2, 0.55], [1.4, 1.3], [-0.4, 1.3]],
            "tile_orientation": "lengthwise",
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["valid"] is True
    assert body["repeats_x"] == 3.0  # 3600 / 1200
    assert body["repeats_y"] == 8.0  # 4800 / 600
    assert body["approximate_notice"] == "Approximate visualization"

    # Crossed (bowtie) quad rejected (422)
    crossed = client.post(
        f"/api/visualizer/photos/{token}/validate-overlay",
        json={
            "product_id": tile.id,
            "surface_type": "floor",
            "approximate_width_mm": 3600,
            "approximate_length_mm": 4800,
            "corners": [[0.1, 0.2], [0.9, 0.2], [0.1, 0.9], [0.9, 0.9]],
        },
    )
    assert crossed.status_code == 422

    # Degenerate (collinear / zero-area) quad rejected (422)
    for bad_quad in (
        [[0.1, 0.5], [0.5, 0.5], [0.9, 0.5], [0.2, 0.8]],  # 3 collinear points
        [[0.2, 0.2], [0.2, 0.2], [0.8, 0.8], [0.2, 0.8]],  # duplicate corner
    ):
        with pytest.raises(QuadValidationError):
            validate_perspective_quad(bad_quad)


def test_segmentation_fallback_rate_limit_and_pinned_weights_license(client, db_session, seeded_settings, monkeypatch):
    seeded_settings.photo_retention_hours = 24
    db_session.commit()

    up = client.post(
        "/api/visualizer/photos",
        files={"file": ("r.jpg", _make_jpeg_with_exif_and_gps(640, 480), "image/jpeg")},
        data={"consent_accepted": "true"},
    ).json()
    token = up["photo_token"]

    # When disabled/missing weights, gracefully falls back to manual selection without erroring
    monkeypatch.setenv("SEGMENTATION_ENABLED", "false")
    get_settings.cache_clear()
    fb = client.post(
        f"/api/visualizer/photos/{token}/segment",
        json={"surface_type": "floor", "points": [{"x": 0.5, "y": 0.75, "label": 1}]},
    )
    assert fb.status_code == 200
    fb_data = fb.json()
    assert fb_data["model_used"] is False
    assert fb_data["original_license"] == ORIGINAL_LICENSE == "Apache-2.0"
    assert fb_data["onnx_export_license"] == ONNX_EXPORT_LICENSE == "Apache-2.0"
    assert fb_data["model_version"] == MODEL_VERSION
    assert len(fb_data["suggested_corners"]) == 4
    monkeypatch.delenv("SEGMENTATION_ENABLED", raising=False)
    get_settings.cache_clear()

    # If real local weights exist, test real SAM 2.1 Tiny ONNX click-assisted segmentation + embedding cache + cleanup
    model_dir = Path(get_settings().segmentation_model_dir)
    if verify_pinned_weights(model_dir)[0]:
        real_seg = client.post(
            f"/api/visualizer/photos/{token}/segment",
            json={"surface_type": "floor", "points": [{"x": 0.5, "y": 0.75, "label": 1}]},
        )
        assert real_seg.status_code == 200
        seg_body = real_seg.json()
        assert seg_body["model_used"] is True
        assert seg_body["mask_png_base64"] is not None
        row = db_session.query(RoomPhoto).filter_by(photo_token=token).one()
        saved_emb = Path(row.embedding_path)
        saved_mask = Path(row.mask_path)
        assert row.embedding_path and saved_emb.is_file()
        assert row.mask_path and saved_mask.is_file()

        # Deleting removes generated mask and cached embedding too
        client.delete(f"/api/visualizer/photos/{token}")
        assert not saved_emb.exists()
        assert not saved_mask.exists()

    # Segmentation & photo upload rate limiters work
    segmentation_limiter.reset()
    segmentation_limiter.configure(2, 60)
    up2 = client.post(
        "/api/visualizer/photos",
        files={"file": ("r2.jpg", _make_jpeg_with_exif_and_gps(320, 240), "image/jpeg")},
        data={"consent_accepted": "true"},
    ).json()
    monkeypatch.setenv("SEGMENTATION_ENABLED", "false")
    get_settings.cache_clear()
    assert client.post(f"/api/visualizer/photos/{up2['photo_token']}/segment", json={"surface_type": "wall", "points": [{"x": 0.5, "y": 0.3, "label": 1}]}).status_code == 200
    assert client.post(f"/api/visualizer/photos/{up2['photo_token']}/segment", json={"surface_type": "wall", "points": [{"x": 0.5, "y": 0.3, "label": 1}]}).status_code == 200
    assert client.post(f"/api/visualizer/photos/{up2['photo_token']}/segment", json={"surface_type": "wall", "points": [{"x": 0.5, "y": 0.3, "label": 1}]}).status_code == 429
    monkeypatch.delenv("SEGMENTATION_ENABLED", raising=False)
    get_settings.cache_clear()
    photo_upload_limiter.reset()


def test_annotation_script_writes_masks_and_manifest_without_model_output(tmp_path):
    import ast
    import json
    import numpy as np
    from scripts.annotate_phase4a_dataset import (
        DEFAULT_EVAL_DIR,
        load_manifest,
        rasterize_polygon_mask,
        save_annotation_case,
    )
    from scripts.eval_phase4a_segmentation import compute_iou

    # Verify annotation script contains zero references to segmentation model / onnxruntime
    src_path = Path(__file__).resolve().parents[1] / "scripts" / "annotate_phase4a_dataset.py"
    tree = ast.parse(src_path.read_text(encoding="utf-8"))
    imported_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported_names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_names.add(node.module)
    for forbidden in ("onnxruntime", "app.services.segmentation", "segmentation"):
        assert not any(forbidden in mod for mod in imported_names)

    # Create sample photos and write annotations
    eval_dir = tmp_path / "eval_phase4a"
    img_dir = eval_dir / "images"
    img_dir.mkdir(parents=True)
    p1 = img_dir / "living_floor.jpg"
    p2 = img_dir / "bath_wall.png"
    Image.new("RGB", (400, 300), (200, 190, 180)).save(p1, format="JPEG")
    Image.new("RGB", (300, 400), (180, 190, 200)).save(p2, format="PNG")

    e1 = save_annotation_case(
        eval_dir=eval_dir,
        image_path=p1,
        surface_type="floor",
        points=[{"x": 0.5, "y": 0.75, "label": 1}, {"x": 0.1, "y": 0.1, "label": 0}],
        polygon_norm=[(0.1, 0.5), (0.9, 0.5), (0.9, 0.9), (0.1, 0.9)],
    )
    e2 = save_annotation_case(
        eval_dir=eval_dir,
        image_path=p2,
        surface_type="wall",
        points=[{"x": 0.45, "y": 0.35, "label": 1}],
        polygon_norm=[(0.2, 0.1), (0.8, 0.1), (0.8, 0.7), (0.2, 0.7)],
    )

    manifest = load_manifest(eval_dir)
    assert len(manifest["cases"]) == 2
    assert e1["ground_truth_mask"] == "masks/living_floor.png"
    assert e2["surface_type"] == "wall"

    with Image.open(eval_dir / e1["ground_truth_mask"]) as m_img:
        assert m_img.mode == "L"
        assert m_img.size == (400, 300)
        arr = np.asarray(m_img, dtype=np.uint8)
        assert set(np.unique(arr)).issubset({0, 255})
        assert arr[210, 200] == 255  # inside polygon
        assert arr[20, 20] == 0  # outside polygon

        expected = np.asarray(
            rasterize_polygon_mask(400, 300, [(0.1, 0.5), (0.9, 0.5), (0.9, 0.9), (0.1, 0.9)]),
            dtype=np.uint8,
        )
        assert compute_iou(arr > 127, expected > 127) == 1.0

    # Upserting same photo updates manifest without duplicating the entry
    save_annotation_case(
        eval_dir=eval_dir,
        image_path=p1,
        surface_type="wall",
        points=[{"x": 0.5, "y": 0.3, "label": 1}],
        polygon_norm=[(0.1, 0.1), (0.9, 0.1), (0.9, 0.5), (0.1, 0.5)],
    )
    updated_manifest = json.loads((eval_dir / "manifest.json").read_text(encoding="utf-8"))
    assert len(updated_manifest["cases"]) == 2
    assert updated_manifest["cases"][0]["surface_type"] == "wall"
    assert DEFAULT_EVAL_DIR.name == "phase4a_rooms"
