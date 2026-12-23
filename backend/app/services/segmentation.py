"""Click-assisted room surface segmentation using pinned SAM 2.1 Tiny ONNX (Apache-2.0) with fallback."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
from io import BytesIO
import logging
from pathlib import Path
import threading
import time
import numpy as np
from PIL import Image
from shapely.geometry import MultiPoint

logger = logging.getLogger(__name__)

MODEL_ID = "sam2.1-hiera-tiny-ONNX"
MODEL_VERSION = "b9034919d2d898944252ac8984061e0efa48ed21"
ORIGINAL_MODEL = "facebook/sam2.1-hiera-tiny"
ORIGINAL_LICENSE = "Apache-2.0"
ONNX_EXPORT_REPO = "onnx-community/sam2.1-hiera-tiny-ONNX"
ONNX_EXPORT_LICENSE = "Apache-2.0"

PINNED_MODEL_FILES: dict[str, tuple[str, int]] = {
    "onnx/vision_encoder.onnx": (
        "4f30aacd3aaefbca81a0b7fe4c1fc96345570ea0a6f80ced599493d1b3be2e8c",
        354238,
    ),
    "onnx/vision_encoder.onnx_data": (
        "e83df9866a5afe68ea7f0f721f18f65137fc3acbf0da1c74e946d363e09c69cc",
        134084864,
    ),
    "onnx/prompt_encoder_mask_decoder.onnx": (
        "874414704c5d686db7d206a35f6e15d26563d50c8c4468fccc6739bd7e491dcf",
        213114,
    ),
    "onnx/prompt_encoder_mask_decoder.onnx_data": (
        "e9874d900dd4134ed60eab1e97910327c2419e0b2954485d8fd6e7f1a1470f47",
        20958208,
    ),
}

_IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 3, 1, 1)
_IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 3, 1, 1)
_MODEL_SIZE = 1024

_session_lock = threading.Lock()
_cached_sessions: tuple[str, object, object] | None = None  # (model_dir_str, encoder_sess, decoder_sess)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_pinned_weights(model_dir: Path) -> tuple[bool, str | None]:
    for rel, (expected_sha, expected_size) in PINNED_MODEL_FILES.items():
        fp = model_dir / rel
        if not fp.is_file():
            return False, f"Missing model file: {rel}"
        if fp.stat().st_size != expected_size:
            return False, f"Size mismatch for {rel}"
        if _sha256_file(fp) != expected_sha:
            return False, f"SHA-256 verification failed for {rel}"
    return True, None


def _get_sessions(model_dir: Path) -> tuple[object | None, object | None, str | None]:
    global _cached_sessions
    model_key = str(model_dir.resolve())
    with _session_lock:
        if _cached_sessions is not None and _cached_sessions[0] == model_key:
            return _cached_sessions[1], _cached_sessions[2], None

        ok, err = verify_pinned_weights(model_dir)
        if not ok:
            return None, None, err

        try:
            import onnxruntime as ort
        except ImportError:
            return None, None, "onnxruntime package is not installed"

        try:
            opts = ort.SessionOptions()
            enc = ort.InferenceSession(
                str(model_dir / "onnx" / "vision_encoder.onnx"),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            dec = ort.InferenceSession(
                str(model_dir / "onnx" / "prompt_encoder_mask_decoder.onnx"),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
        except Exception as exc:
            logger.warning("Failed to load SAM 2 ONNX sessions: %s", exc)
            return None, None, f"Failed to initialize ONNX runtime: {exc}"

        _cached_sessions = (model_key, enc, dec)
        return enc, dec, None


def default_quad_for_surface(surface_type: str) -> list[tuple[float, float]]:
    if surface_type == "wall":
        return [(0.15, 0.12), (0.85, 0.12), (0.85, 0.62), (0.15, 0.62)]
    return [(0.2, 0.56), (0.8, 0.56), (0.95, 0.94), (0.05, 0.94)]


def _order_quad_tl_tr_br_bl(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    s = sorted(pts, key=lambda p: (p[1], p[0]))
    top = sorted(s[:2], key=lambda p: p[0])
    bot = sorted(s[2:], key=lambda p: p[0], reverse=True)
    return [top[0], top[1], bot[0], bot[1]]


def _estimate_quad_from_mask(mask_bool: np.ndarray, surface_type: str) -> list[tuple[float, float]]:
    h, w = mask_bool.shape
    if h == 0 or w == 0 or int(mask_bool.sum()) < 64:
        return default_quad_for_surface(surface_type)

    # Subsample foreground pixel coords cleanly for fast convex hull / rotated box estimation
    ys, xs = np.nonzero(mask_bool)
    step = max(1, len(xs) // 1500)
    pts_norm = [(round(float(x) / w, 4), round(float(y) / h, 4)) for x, y in zip(xs[::step], ys[::step])]
    if len(pts_norm) < 4:
        return default_quad_for_surface(surface_type)

    rect = MultiPoint(pts_norm).minimum_rotated_rectangle
    coords = list(getattr(rect, "exterior", None).coords)[:-1] if getattr(rect, "exterior", None) else []
    if len(coords) != 4:
        return default_quad_for_surface(surface_type)

    ordered = _order_quad_tl_tr_br_bl([(round(float(x), 4), round(float(y), 4)) for x, y in coords])
    # Ensure strictly non-degenerate
    xs_u = {round(p[0], 4) for p in ordered}
    ys_u = {round(p[1], 4) for p in ordered}
    if len(xs_u) < 2 or len(ys_u) < 2:
        return default_quad_for_surface(surface_type)
    return ordered


def _preprocess_image_to_tensor(image: Image.Image) -> np.ndarray:
    resized = image.convert("RGB").resize((_MODEL_SIZE, _MODEL_SIZE), Image.Resampling.BILINEAR)
    arr = np.asarray(resized, dtype=np.float32) / 255.0
    chw = np.transpose(arr, (2, 0, 1))[None, :, :, :]
    return (chw - _IMAGENET_MEAN) / _IMAGENET_STD


@dataclass
class SegmentationResult:
    model_used: bool
    mask_binary: np.ndarray | None
    mask_png_bytes: bytes | None
    mask_png_base64: str | None
    suggested_corners: list[tuple[float, float]]
    latency_ms: float
    fallback_reason: str | None = None


def segment_image_click_assisted(
    *,
    image_path: Path,
    surface_type: str,
    points: list[tuple[float, float, int]],
    model_dir: Path,
    segmentation_enabled: bool = True,
    embedding_cache_path: Path | None = None,
    mask_output_path: Path | None = None,
) -> SegmentationResult:
    """Run click-assisted segmentation via pinned SAM 2.1 Tiny ONNX with clean fallback on unavailability/failure."""
    t0 = time.perf_counter()

    if not segmentation_enabled:
        return SegmentationResult(
            model_used=False,
            mask_binary=None,
            mask_png_bytes=None,
            mask_png_base64=None,
            suggested_corners=default_quad_for_surface(surface_type),
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            fallback_reason="Automatic segmentation is disabled; using manual selection fallback.",
        )

    enc, dec, err = _get_sessions(model_dir)
    if enc is None or dec is None:
        return SegmentationResult(
            model_used=False,
            mask_binary=None,
            mask_png_bytes=None,
            mask_png_base64=None,
            suggested_corners=default_quad_for_surface(surface_type),
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            fallback_reason=err or "Segmentation weights unavailable; using manual selection fallback.",
        )

    try:
        with Image.open(image_path) as raw_img:
            orig_w, orig_h = raw_img.size
            if embedding_cache_path is not None and embedding_cache_path.is_file():
                cached = np.load(embedding_cache_path)
                emb0, emb1, emb2 = cached["emb0"], cached["emb1"], cached["emb2"]
            else:
                pixel_values = _preprocess_image_to_tensor(raw_img)
                emb0, emb1, emb2 = enc.run(None, {"pixel_values": pixel_values})
                if embedding_cache_path is not None:
                    embedding_cache_path.parent.mkdir(parents=True, exist_ok=True)
                    np.savez(embedding_cache_path, emb0=emb0, emb1=emb1, emb2=emb2)

        pts_arr = np.array(
            [[[[float(px) * _MODEL_SIZE, float(py) * _MODEL_SIZE] for px, py, _ in points]]],
            dtype=np.float32,
        )
        lbl_arr = np.array([[[int(lbl) for _, _, lbl in points]]], dtype=np.int64)
        empty_boxes = np.zeros((1, 0, 4), dtype=np.float32)

        iou_scores, pred_masks, _ = dec.run(
            None,
            {
                "input_points": pts_arr,
                "input_labels": lbl_arr,
                "input_boxes": empty_boxes,
                "image_embeddings.0": emb0,
                "image_embeddings.1": emb1,
                "image_embeddings.2": emb2,
            },
        )
        best_idx = int(np.argmax(iou_scores[0, 0]))
        logits_256 = pred_masks[0, 0, best_idx]  # (256, 256) float32 logits

        logits_img = Image.fromarray(logits_256, mode="F").resize(
            (orig_w, orig_h), Image.Resampling.BILINEAR
        )
        mask_bool = np.asarray(logits_img, dtype=np.float32) > 0.0
        mask_uint8 = (mask_bool.astype(np.uint8) * 255)

        mask_pil = Image.fromarray(mask_uint8, mode="L")
        buf = BytesIO()
        mask_pil.save(buf, format="PNG")
        mask_png_bytes = buf.getvalue()
        if mask_output_path is not None:
            mask_output_path.parent.mkdir(parents=True, exist_ok=True)
            mask_output_path.write_bytes(mask_png_bytes)

        suggested = _estimate_quad_from_mask(mask_bool, surface_type)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return SegmentationResult(
            model_used=True,
            mask_binary=mask_bool,
            mask_png_bytes=mask_png_bytes,
            mask_png_base64=base64.b64encode(mask_png_bytes).decode("ascii"),
            suggested_corners=suggested,
            latency_ms=elapsed_ms,
            fallback_reason=None,
        )
    except Exception as exc:
        logger.warning("Segmentation inference failed cleanly to fallback: %s", exc)
        return SegmentationResult(
            model_used=False,
            mask_binary=None,
            mask_png_bytes=None,
            mask_png_base64=None,
            suggested_corners=default_quad_for_surface(surface_type),
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            fallback_reason=f"Segmentation error ({exc}); using manual selection fallback.",
        )
