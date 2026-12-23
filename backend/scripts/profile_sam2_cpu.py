"""Profile pinned SAM 2.1 Tiny ONNX CPU latency and thread settings.

Measures:
1. Confirmation that `_get_sessions` loads the ONNX encoder/decoder once per process.
2. Stage-by-stage breakdown (verify + load, preprocess, encoder, decoder, postprocess)
   for:
   - Cold start (first request in process)
   - First click on a new photo (warm process, uncached image)
   - Repeat click on a cached photo (warm process, cached .npz embeddings)
3. Thread-count sweep (`intra_op_num_threads`) reporting CPU model, median, p95, and peak RSS
   while keeping the exact same model and weights.
"""

from __future__ import annotations

import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import statistics
import sys
import tempfile
import time
import numpy as np
from PIL import Image
import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import segmentation as seg  # noqa: E402

DEFAULT_MODEL_DIR = Path(__file__).resolve().parents[1] / "models" / "sam2.1-hiera-tiny-ONNX"


def _cpu_model_name() -> str:
    if platform.system() == "Windows":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                val, _ = winreg.QueryValueEx(key, "ProcessorNameString")
                return str(val).strip()
        except Exception:
            pass
    return platform.processor() or "Unknown CPU"


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def _make_sample_room_image(path: Path) -> None:
    arr = np.full((960, 1280, 3), 185, dtype=np.uint8)
    arr[520:, :] = [212, 198, 178]
    Image.fromarray(arr).save(path, format="JPEG", quality=92)


def _peak_rss_mb(proc: psutil.Process) -> float:
    mi = proc.memory_info()
    rss = mi.rss / (1024 * 1024)
    if hasattr(mi, "peak_wset"):
        rss = max(rss, mi.peak_wset / (1024 * 1024))
    return round(rss, 2)


def verify_single_load_per_process(model_dir: Path) -> dict:
    import onnxruntime as ort

    seg._cached_sessions = None
    init_calls: list[str] = []
    orig_init = ort.InferenceSession.__init__

    def _counted_init(self, path_or_bytes, *args, **kwargs):
        init_calls.append(Path(str(path_or_bytes)).name)
        return orig_init(self, path_or_bytes, *args, **kwargs)

    ort.InferenceSession.__init__ = _counted_init
    try:
        with tempfile.TemporaryDirectory() as tmp:
            img1 = Path(tmp) / "p1.jpg"
            img2 = Path(tmp) / "p2.jpg"
            _make_sample_room_image(img1)
            _make_sample_room_image(img2)

            e1, d1, err1 = seg._get_sessions(model_dir)
            e2, d2, err2 = seg._get_sessions(model_dir)
            r1 = seg.segment_image_click_assisted(
                image_path=img1,
                surface_type="floor",
                points=[(0.5, 0.78, 1)],
                model_dir=model_dir,
            )
            r2 = seg.segment_image_click_assisted(
                image_path=img2,
                surface_type="floor",
                points=[(0.5, 0.78, 1)],
                model_dir=model_dir,
            )
    finally:
        ort.InferenceSession.__init__ = orig_init

    return {
        "get_sessions_errors": [err1, err2],
        "session_objects_identical": (e1 is e2) and (d1 is d2),
        "inference_session_init_calls": init_calls,
        "total_ort_session_inits_for_4_operations": len(init_calls),
        "request1_model_used": r1.model_used,
        "request2_model_used": r2.model_used,
    }


def _profile_one_call(
    model_dir: Path,
    image_path: Path,
    cache_path: Path | None,
    cold_process: bool,
    intra_threads: int = 0,
    inter_threads: int = 0,
    custom_sessions: tuple[object, object] | None = None,
) -> dict:
    import onnxruntime as ort

    points = [(0.5, 0.78, 1)]

    t_verify_ms = 0.0
    t_load_ms = 0.0

    if custom_sessions is not None:
        enc, dec = custom_sessions
    elif cold_process:
        seg._cached_sessions = None
        t0 = time.perf_counter()
        ok, err = seg.verify_pinned_weights(model_dir)
        t1 = time.perf_counter()
        if not ok:
            raise RuntimeError(err or "Model verification failed")
        t_verify_ms = (t1 - t0) * 1000.0

        t2 = time.perf_counter()
        opts = ort.SessionOptions()
        if intra_threads > 0:
            opts.intra_op_num_threads = intra_threads
        if inter_threads > 0:
            opts.inter_op_num_threads = inter_threads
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
        t3 = time.perf_counter()
        t_load_ms = (t3 - t2) * 1000.0
        seg._cached_sessions = (str(model_dir.resolve()), enc, dec)
    else:
        t0 = time.perf_counter()
        enc, dec, err = seg._get_sessions(model_dir)
        t1 = time.perf_counter()
        if enc is None or dec is None:
            raise RuntimeError(err or "Session unavailable")
        t_load_ms = (t1 - t0) * 1000.0

    t_pre_ms = 0.0
    t_enc_ms = 0.0
    t_cache_io_ms = 0.0

    with Image.open(image_path) as raw_img:
        orig_w, orig_h = raw_img.size
        if cache_path is not None and cache_path.is_file():
            tc0 = time.perf_counter()
            cached = np.load(cache_path)
            emb0, emb1, emb2 = cached["emb0"], cached["emb1"], cached["emb2"]
            tc1 = time.perf_counter()
            t_cache_io_ms = (tc1 - tc0) * 1000.0
        else:
            tp0 = time.perf_counter()
            pixel_values = seg._preprocess_image_to_tensor(raw_img)
            tp1 = time.perf_counter()
            t_pre_ms = (tp1 - tp0) * 1000.0

            te0 = time.perf_counter()
            emb0, emb1, emb2 = enc.run(None, {"pixel_values": pixel_values})
            te1 = time.perf_counter()
            t_enc_ms = (te1 - te0) * 1000.0

            if cache_path is not None:
                tc0 = time.perf_counter()
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                np.savez(cache_path, emb0=emb0, emb1=emb1, emb2=emb2)
                tc1 = time.perf_counter()
                t_cache_io_ms = (tc1 - tc0) * 1000.0

    td0 = time.perf_counter()
    pts_arr = np.array(
        [[[[float(px) * seg._MODEL_SIZE, float(py) * seg._MODEL_SIZE] for px, py, _ in points]]],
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
    td1 = time.perf_counter()
    t_dec_ms = (td1 - td0) * 1000.0

    post0 = time.perf_counter()
    best_idx = int(np.argmax(iou_scores[0, 0]))
    logits_256 = pred_masks[0, 0, best_idx]
    logits_img = Image.fromarray(logits_256, mode="F").resize(
        (orig_w, orig_h), Image.Resampling.BILINEAR
    )
    mask_bool = np.asarray(logits_img, dtype=np.float32) > 0.0
    mask_uint8 = mask_bool.astype(np.uint8) * 255
    buf = BytesIO()
    Image.fromarray(mask_uint8, mode="L").save(buf, format="PNG")
    _ = seg._estimate_quad_from_mask(mask_bool, "floor")
    post1 = time.perf_counter()
    t_post_ms = (post1 - post0) * 1000.0

    total_ms = t_verify_ms + t_load_ms + t_pre_ms + t_enc_ms + t_cache_io_ms + t_dec_ms + t_post_ms
    return {
        "model_verify_sha256_ms": round(t_verify_ms, 2),
        "model_load_ort_ms": round(t_load_ms, 2),
        "preprocess_ms": round(t_pre_ms, 2),
        "image_encoder_ms": round(t_enc_ms, 2),
        "embedding_cache_io_ms": round(t_cache_io_ms, 2),
        "decoder_ms": round(t_dec_ms, 2),
        "postprocess_ms": round(t_post_ms, 2),
        "total_ms": round(total_ms, 2),
    }


def _summarize_runs(runs: list[dict]) -> dict:
    keys = list(runs[0].keys())
    summary = {}
    for k in keys:
        vals = [r[k] for r in runs]
        summary[k] = {
            "median_ms": round(statistics.median(vals), 2),
            "p95_ms": round(_percentile(vals, 95.0), 2),
            "min_ms": round(min(vals), 2),
            "max_ms": round(max(vals), 2),
        }
    return summary


def benchmark_threads(model_dir: Path, thread_counts: list[int], runs_per_setting: int) -> list[dict]:
    import onnxruntime as ort

    proc = psutil.Process()
    results: list[dict] = []

    with tempfile.TemporaryDirectory() as tmp:
        img_path = Path(tmp) / "bench.jpg"
        _make_sample_room_image(img_path)

        for threads in thread_counts:
            opts = ort.SessionOptions()
            if threads > 0:
                opts.intra_op_num_threads = threads
                opts.inter_op_num_threads = 1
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

            enc_times: list[float] = []
            dec_times: list[float] = []
            tot_times: list[float] = []

            for _ in range(runs_per_setting):
                r = _profile_one_call(
                    model_dir=model_dir,
                    image_path=img_path,
                    cache_path=None,
                    cold_process=False,
                    custom_sessions=(enc, dec),
                )
                enc_times.append(r["image_encoder_ms"])
                dec_times.append(r["decoder_ms"])
                tot_times.append(r["total_ms"])

            results.append(
                {
                    "intra_op_num_threads": "ORT default (0)" if threads == 0 else threads,
                    "inter_op_num_threads": "ORT default (0)" if threads == 0 else 1,
                    "runs": runs_per_setting,
                    "total_median_ms": round(statistics.median(tot_times), 2),
                    "total_p95_ms": round(_percentile(tot_times, 95.0), 2),
                    "encoder_median_ms": round(statistics.median(enc_times), 2),
                    "decoder_median_ms": round(statistics.median(dec_times), 2),
                    "peak_rss_mb": _peak_rss_mb(proc),
                }
            )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Profile SAM 2.1 Tiny ONNX CPU latency & threads")
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL_DIR)
    parser.add_argument("--runs", type=int, default=5, help="Runs for new/cached photo and thread sweep")
    args = parser.parse_args()

    ok, err = seg.verify_pinned_weights(args.model_dir)
    if not ok:
        print(json.dumps({"status": "NOT RUN", "reason": err}, indent=2))
        return 0

    proc = psutil.Process()
    single_load_check = verify_single_load_per_process(args.model_dir)

    with tempfile.TemporaryDirectory() as tmp:
        img_path = Path(tmp) / "room_profile.jpg"
        cache_path = Path(tmp) / "room_profile_emb.npz"
        _make_sample_room_image(img_path)

        # 1. Cold start (fresh uncached sessions + SHA-256 verification + first encode & decode)
        cold_start = _profile_one_call(
            model_dir=args.model_dir,
            image_path=img_path,
            cache_path=cache_path,
            cold_process=True,
        )

        # 2. First click on a new photo (sessions already loaded in memory, no embedding cache)
        new_photo_runs = [
            _profile_one_call(
                model_dir=args.model_dir,
                image_path=img_path,
                cache_path=None,
                cold_process=False,
            )
            for _ in range(args.runs)
        ]

        # 3. Repeat click on a cached photo (sessions loaded + .npz cache present)
        cached_photo_runs = [
            _profile_one_call(
                model_dir=args.model_dir,
                image_path=img_path,
                cache_path=cache_path,
                cold_process=False,
            )
            for _ in range(max(args.runs, 10))
        ]

    # 4. Thread settings benchmark (keeping exact same model & weights)
    thread_results = benchmark_threads(
        model_dir=args.model_dir,
        thread_counts=[0, 1, 2, 4, 6, 8, 12],
        runs_per_setting=args.runs,
    )

    report = {
        "cpu_info": {
            "cpu_model": _cpu_model_name(),
            "logical_cores": os.cpu_count(),
            "machine": platform.machine(),
            "platform": platform.platform(),
        },
        "model": {
            "model_id": seg.MODEL_ID,
            "model_version": seg.MODEL_VERSION,
        },
        "single_load_per_process_check": single_load_check,
        "latency_breakdown": {
            "cold_start_first_request": cold_start,
            "first_click_new_photo": _summarize_runs(new_photo_runs),
            "repeat_click_cached_photo": _summarize_runs(cached_photo_runs),
        },
        "thread_benchmark": thread_results,
        "peak_rss_mb": _peak_rss_mb(proc),
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
