"""Phase 4A segmentation evaluation harness & CPU latency/memory benchmark.

Evaluates the pinned SAM 2.1 Tiny ONNX model BEFORE any manual correction against
>= 20 user-provided real room photos with hand-drawn ground-truth masks and saved click prompts.
Pass thresholds: mean IoU >= 0.85 and every individual image IoU >= 0.75.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import statistics
import sys
import tempfile
import numpy as np
from PIL import Image
import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.segmentation import (
    MODEL_ID,
    MODEL_VERSION,
    ONNX_EXPORT_LICENSE,
    ORIGINAL_LICENSE,
    segment_image_click_assisted,
    verify_pinned_weights,
)

DEFAULT_MODEL_DIR = Path(__file__).resolve().parents[1] / "models" / "sam2.1-hiera-tiny-ONNX"
DEFAULT_EVAL_DIR = Path(__file__).resolve().parents[1] / "eval_data" / "phase4a_rooms"

MIN_IMAGES = 20
PASS_MEAN_IOU = 0.85
PASS_MIN_IOU = 0.75


def compute_iou(pred: np.ndarray, gt: np.ndarray) -> float:
    pred_b = pred.astype(bool)
    gt_b = gt.astype(bool)
    union = int(np.logical_or(pred_b, gt_b).sum())
    if union == 0:
        return 1.0 if int(pred_b.sum()) == 0 else 0.0
    inter = int(np.logical_and(pred_b, gt_b).sum())
    return inter / union


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def run_benchmark_cpu(model_dir: Path, runs: int = 10) -> dict:
    ok, err = verify_pinned_weights(model_dir)
    if not ok:
        return {"status": "NOT RUN", "reason": err or "Model weights missing or unverified"}

    proc = psutil.Process()
    latencies: list[float] = []
    peak_rss_mb = proc.memory_info().rss / (1024 * 1024)

    with tempfile.TemporaryDirectory() as tmp:
        img_path = Path(tmp) / "bench_room.jpg"
        # Realistic 1280x960 test image
        arr = np.full((960, 1280, 3), 180, dtype=np.uint8)
        arr[520:, :] = [210, 195, 175]
        Image.fromarray(arr).save(img_path, format="JPEG")

        for i in range(runs):
            # Measure full cold per-photo encode+decode latency (no cached embedding)
            res = segment_image_click_assisted(
                image_path=img_path,
                surface_type="floor",
                points=[(0.5, 0.78, 1)],
                model_dir=model_dir,
                segmentation_enabled=True,
                embedding_cache_path=None,
                mask_output_path=None,
            )
            if not res.model_used:
                return {"status": "FAIL", "reason": res.fallback_reason}
            latencies.append(res.latency_ms)
            rss_mb = proc.memory_info().rss / (1024 * 1024)
            if hasattr(proc.memory_info(), "peak_wset"):
                rss_mb = max(rss_mb, proc.memory_info().peak_wset / (1024 * 1024))
            peak_rss_mb = max(peak_rss_mb, rss_mb)

    return {
        "status": "PASS",
        "runs": runs,
        "median_ms": round(statistics.median(latencies), 2),
        "p95_ms": round(percentile(latencies, 95.0), 2),
        "min_ms": round(min(latencies), 2),
        "max_ms": round(max(latencies), 2),
        "peak_rss_mb": round(peak_rss_mb, 2),
    }


def run_accuracy_eval(model_dir: Path, eval_dir: Path) -> dict:
    ok, err = verify_pinned_weights(model_dir)
    if not ok:
        return {"status": "NOT RUN", "reason": err or "Model weights missing or unverified"}

    manifest_path = eval_dir / "manifest.json"
    if not manifest_path.is_file():
        return {
            "status": "NOT RUN",
            "reason": f"Evaluation manifest missing at {manifest_path} (awaiting {MIN_IMAGES}+ user photos with ground-truth masks).",
        }

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cases = manifest.get("cases", [])
    if len(cases) < MIN_IMAGES:
        return {
            "status": "NOT RUN",
            "reason": f"Found {len(cases)} evaluation photos in manifest; at least {MIN_IMAGES} required.",
        }

    proc = psutil.Process()
    peak_rss_mb = proc.memory_info().rss / (1024 * 1024)
    per_image: list[dict] = []
    latencies: list[float] = []

    for case in cases:
        img_path = eval_dir / case["image"]
        gt_path = eval_dir / case["ground_truth_mask"]
        if not img_path.is_file() or not gt_path.is_file():
            return {"status": "NOT RUN", "reason": f"Missing photo or ground truth for {case.get('id')}"}

        pts = [(float(p["x"]), float(p["y"]), int(p.get("label", 1))) for p in case["points"]]
        res = segment_image_click_assisted(
            image_path=img_path,
            surface_type=case["surface_type"],
            points=pts,
            model_dir=model_dir,
            segmentation_enabled=True,
            embedding_cache_path=None,
            mask_output_path=None,
        )
        if not res.model_used or res.mask_binary is None:
            return {"status": "FAIL", "reason": f"Model failed on {case.get('id')}: {res.fallback_reason}"}

        with Image.open(gt_path) as gt_img:
            gt_mask = np.asarray(gt_img.convert("L"), dtype=np.uint8) > 127

        iou = compute_iou(res.mask_binary, gt_mask)
        latencies.append(res.latency_ms)
        rss_mb = proc.memory_info().rss / (1024 * 1024)
        if hasattr(proc.memory_info(), "peak_wset"):
            rss_mb = max(rss_mb, proc.memory_info().peak_wset / (1024 * 1024))
        peak_rss_mb = max(peak_rss_mb, rss_mb)

        per_image.append(
            {
                "id": case["id"],
                "surface_type": case["surface_type"],
                "iou": round(iou, 4),
                "latency_ms": res.latency_ms,
                "passed": iou >= PASS_MIN_IOU,
            }
        )

    ious = [x["iou"] for x in per_image]
    mean_iou = sum(ious) / len(ious)
    min_iou = min(ious)
    passed = mean_iou >= PASS_MEAN_IOU and min_iou >= PASS_MIN_IOU

    return {
        "status": "PASS" if passed else "FAIL",
        "model_id": MODEL_ID,
        "model_version": MODEL_VERSION,
        "original_license": ORIGINAL_LICENSE,
        "onnx_export_license": ONNX_EXPORT_LICENSE,
        "image_count": len(per_image),
        "mean_iou": round(mean_iou, 4),
        "min_iou": round(min_iou, 4),
        "median_ms": round(statistics.median(latencies), 2),
        "p95_ms": round(percentile(latencies, 95.0), 2),
        "peak_rss_mb": round(peak_rss_mb, 2),
        "per_image": per_image,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL_DIR)
    parser.add_argument("--eval-dir", type=Path, default=DEFAULT_EVAL_DIR)
    parser.add_argument("--benchmark-runs", type=int, default=10)
    args = parser.parse_args()

    acc = run_accuracy_eval(args.model_dir, args.eval_dir)
    bench = run_benchmark_cpu(args.model_dir, runs=args.benchmark_runs)
    print(json.dumps({"accuracy_evaluation": acc, "cpu_benchmark": bench}, indent=2))


if __name__ == "__main__":
    main()
