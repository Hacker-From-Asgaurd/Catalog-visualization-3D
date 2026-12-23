"""Download and SHA-256-verify pinned SAM 2.1 Tiny ONNX weights (Apache-2.0)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import urllib.request

MODEL_MANIFEST = {
    "model_id": "sam2.1-hiera-tiny-ONNX",
    "version": "b9034919d2d898944252ac8984061e0efa48ed21",
    "original_model": "facebook/sam2.1-hiera-tiny",
    "original_license": "Apache-2.0",
    "onnx_export_repo": "onnx-community/sam2.1-hiera-tiny-ONNX",
    "onnx_export_license": "Apache-2.0",
    "files": {
        "onnx/vision_encoder.onnx": {
            "sha256": "4f30aacd3aaefbca81a0b7fe4c1fc96345570ea0a6f80ced599493d1b3be2e8c",
            "size": 354238,
        },
        "onnx/vision_encoder.onnx_data": {
            "sha256": "e83df9866a5afe68ea7f0f721f18f65137fc3acbf0da1c74e946d363e09c69cc",
            "size": 134084864,
        },
        "onnx/prompt_encoder_mask_decoder.onnx": {
            "sha256": "874414704c5d686db7d206a35f6e15d26563d50c8c4468fccc6739bd7e491dcf",
            "size": 213114,
        },
        "onnx/prompt_encoder_mask_decoder.onnx_data": {
            "sha256": "e9874d900dd4134ed60eab1e97910327c2419e0b2954485d8fd6e7f1a1470f47",
            "size": 20958208,
        },
    },
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_model_dir(model_dir: Path) -> bool:
    for rel_path, spec in MODEL_MANIFEST["files"].items():
        fp = model_dir / rel_path
        if not fp.is_file():
            return False
        if fp.stat().st_size != spec["size"]:
            return False
        if sha256_file(fp) != spec["sha256"]:
            return False
    return True


def download_and_verify(target_dir: Path) -> Path:
    repo = MODEL_MANIFEST["onnx_export_repo"]
    rev = MODEL_MANIFEST["version"]
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "manifest.json").write_text(json.dumps(MODEL_MANIFEST, indent=2), encoding="utf-8")

    for rel_path, spec in MODEL_MANIFEST["files"].items():
        dest = target_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_file() and dest.stat().st_size == spec["size"] and sha256_file(dest) == spec["sha256"]:
            print(f"[OK cached] {rel_path} ({spec['sha256'][:12]}...)")
            continue

        url = f"https://huggingface.co/{repo}/resolve/{rev}/{rel_path}"
        print(f"Downloading {url} -> {dest} ...")
        tmp = dest.with_suffix(dest.suffix + ".part")
        with urllib.request.urlopen(url, timeout=120) as resp, tmp.open("wb") as out:
            while True:
                buf = resp.read(1024 * 1024)
                if not buf:
                    break
                out.write(buf)
        actual_sha = sha256_file(tmp)
        if actual_sha != spec["sha256"]:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(
                f"SHA-256 mismatch for {rel_path}: expected {spec['sha256']}, got {actual_sha}"
            )
        tmp.replace(dest)
        print(f"[VERIFIED] {rel_path} sha256={actual_sha}")

    return target_dir


if __name__ == "__main__":
    default_dir = Path(__file__).resolve().parents[1] / "models" / "sam2.1-hiera-tiny-ONNX"
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else default_dir
    download_and_verify(out_dir)
