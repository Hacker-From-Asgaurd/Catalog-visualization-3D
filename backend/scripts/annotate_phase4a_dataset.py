"""Local ground-truth annotation tool for Phase 4A room surface evaluation.

Allows a user to step through room photos, choose `floor` or `wall`, place click prompts
(+ include / - exclude), and draw a ground-truth polygon mask, writing binary PNG masks
(`masks/<id>.png`) and `manifest.json` formatted for `eval_phase4a_segmentation.py`.

IMPORTANT: Strictly manual ground-truth collection only. Never imports, runs, or displays
any segmentation model or model output.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
from PIL import Image, ImageDraw

DEFAULT_EVAL_DIR = Path(__file__).resolve().parents[1] / "eval_data" / "phase4a_rooms"
DEFAULT_IMAGES_DIR = DEFAULT_EVAL_DIR / "images"
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def discover_images(images_dir: Path) -> list[Path]:
    if not images_dir.is_dir():
        return []
    return sorted(
        [p for p in images_dir.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS],
        key=lambda p: p.name.lower(),
    )


def _sanitized_case_id(image_path: Path) -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch in ("-", "_")) else "_" for ch in image_path.stem)
    return cleaned.strip("_") or "image"


def rasterize_polygon_mask(
    width: int,
    height: int,
    polygon_norm: list[tuple[float, float]],
) -> Image.Image:
    """Render a normalized ground-truth polygon into a binary white-on-black mode 'L' image."""
    if width <= 0 or height <= 0:
        raise ValueError("Image width and height must be positive")
    if len(polygon_norm) < 3:
        raise ValueError("Ground-truth polygon requires at least 3 vertices")

    mask = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    pts_px = [
        (
            max(0.0, min(float(width - 1), float(nx) * width)),
            max(0.0, min(float(height - 1), float(ny) * height)),
        )
        for nx, ny in polygon_norm
    ]
    draw.polygon(pts_px, fill=255, outline=255)
    return mask


def load_manifest(eval_dir: Path) -> dict:
    manifest_path = eval_dir / "manifest.json"
    if not manifest_path.is_file():
        return {"cases": []}
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        return {"cases": []}
    return data


def save_annotation_case(
    *,
    eval_dir: Path,
    image_path: Path,
    surface_type: str,
    points: list[dict],
    polygon_norm: list[tuple[float, float]],
    case_id: str | None = None,
) -> dict:
    """Save binary mask PNG and upsert case entry in `<eval_dir>/manifest.json`."""
    if surface_type not in ("floor", "wall"):
        raise ValueError("surface_type must be 'floor' or 'wall'")
    if not points:
        raise ValueError("At least one click prompt (+ or -) is required")
    for pt in points:
        if int(pt.get("label", -1)) not in (0, 1):
            raise ValueError("Each click point label must be 0 or 1")
    if len(polygon_norm) < 3:
        raise ValueError("Ground-truth polygon requires at least 3 vertices")
    if not image_path.is_file():
        raise FileNotFoundError(f"Image file not found: {image_path}")

    eval_dir = eval_dir.resolve()
    images_out_dir = eval_dir / "images"
    masks_dir = eval_dir / "masks"
    images_out_dir.mkdir(parents=True, exist_ok=True)
    masks_dir.mkdir(parents=True, exist_ok=True)

    resolved_img = image_path.resolve()
    try:
        rel_img = resolved_img.relative_to(eval_dir).as_posix()
    except ValueError:
        dest_img = images_out_dir / resolved_img.name
        if dest_img.resolve() != resolved_img:
            shutil.copy2(resolved_img, dest_img)
        rel_img = dest_img.relative_to(eval_dir).as_posix()

    cid = case_id or _sanitized_case_id(resolved_img)

    with Image.open(resolved_img) as img:
        orig_w, orig_h = img.size

    mask_img = rasterize_polygon_mask(orig_w, orig_h, polygon_norm)
    mask_path = masks_dir / f"{cid}.png"
    mask_img.save(mask_path, format="PNG")
    rel_mask = mask_path.relative_to(eval_dir).as_posix()

    entry = {
        "id": cid,
        "image": rel_img,
        "ground_truth_mask": rel_mask,
        "surface_type": surface_type,
        "points": [
            {
                "x": round(max(0.0, min(1.0, float(p["x"]))), 4),
                "y": round(max(0.0, min(1.0, float(p["y"]))), 4),
                "label": int(p["label"]),
            }
            for p in points
        ],
    }

    manifest = load_manifest(eval_dir)
    cases: list[dict] = manifest["cases"]
    replaced = False
    for idx, existing in enumerate(cases):
        if existing.get("id") == cid or existing.get("image") == rel_img:
            cases[idx] = entry
            replaced = True
            break
    if not replaced:
        cases.append(entry)

    manifest_path = eval_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return entry


def launch_gui(images_dir: Path, eval_dir: Path) -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox
    from PIL import ImageTk

    root = tk.Tk()
    root.title("Phase 4A Room Surface Ground-Truth Annotator (Manual Only)")
    root.geometry("1180x820")

    state: dict = {
        "images_dir": images_dir,
        "eval_dir": eval_dir,
        "images": discover_images(images_dir),
        "index": 0,
        "points": [],  # list of {"x": float, "y": float, "label": 0|1}
        "polygon": [],  # list of (float, float)
        "img_size": (1, 1),
        "disp_rect": (0, 0, 1, 1),  # x0, y0, disp_w, disp_h
        "tk_img": None,
        "pil_img": None,
    }

    surface_var = tk.StringVar(value="floor")
    tool_var = tk.StringVar(value="click_pos")
    status_var = tk.StringVar(value="")

    top_frame = tk.Frame(root, padx=8, pady=6)
    top_frame.pack(fill=tk.X)

    controls_frame = tk.Frame(root, padx=8, pady=4)
    controls_frame.pack(fill=tk.X)

    canvas = tk.Canvas(root, bg="#1c1917", cursor="crosshair")
    canvas.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)

    bottom_frame = tk.Frame(root, padx=8, pady=6)
    bottom_frame.pack(fill=tk.X)

    def _current_image() -> Path | None:
        imgs = state["images"]
        if not imgs:
            return None
        idx = max(0, min(len(imgs) - 1, state["index"]))
        state["index"] = idx
        return imgs[idx]

    def _draw_overlay() -> None:
        canvas.delete("all")
        pil_img = state["pil_img"]
        if pil_img is None:
            canvas.create_text(
                max(200, canvas.winfo_width() // 2),
                max(150, canvas.winfo_height() // 2),
                text="No images found. Click 'Select Images Folder...' to load room photos.",
                fill="#fafaf9",
                font=("Segoe UI", 12),
            )
            return

        cw = max(100, canvas.winfo_width())
        ch = max(100, canvas.winfo_height())
        ow, oh = pil_img.size
        scale = min((cw - 20) / ow, (ch - 20) / oh)
        dw = max(1, int(ow * scale))
        dh = max(1, int(oh * scale))
        x0 = (cw - dw) // 2
        y0 = (ch - dh) // 2
        state["disp_rect"] = (x0, y0, dw, dh)

        resized = pil_img.resize((dw, dh), Image.Resampling.BILINEAR)
        tk_img = ImageTk.PhotoImage(resized)
        state["tk_img"] = tk_img
        canvas.create_image(x0, y0, anchor=tk.NW, image=tk_img)

        poly = state["polygon"]
        if len(poly) >= 2:
            flat = []
            for nx, ny in poly:
                flat.extend([x0 + nx * dw, y0 + ny * dh])
            if len(poly) >= 3:
                canvas.create_polygon(
                    *flat,
                    outline="#f59e0b",
                    width=2,
                    fill="#f59e0b",
                    stipple="gray25",
                )
            else:
                canvas.create_line(*flat, fill="#f59e0b", width=2)
        for idx, (nx, ny) in enumerate(poly):
            px, py = x0 + nx * dw, y0 + ny * dh
            canvas.create_oval(px - 4, py - 4, px + 4, py + 4, fill="#f59e0b", outline="#ffffff")
            canvas.create_text(px + 8, py - 8, text=str(idx + 1), fill="#fde68a", font=("Segoe UI", 8, "bold"))

        for pt in state["points"]:
            px, py = x0 + pt["x"] * dw, y0 + pt["y"] * dh
            is_pos = int(pt["label"]) == 1
            color = "#16a34a" if is_pos else "#dc2626"
            symbol = "+" if is_pos else "-"
            canvas.create_oval(px - 7, py - 7, px + 7, py + 7, fill=color, outline="#ffffff", width=2)
            canvas.create_text(px, py, text=symbol, fill="#ffffff", font=("Segoe UI", 9, "bold"))

    def _load_current_photo() -> None:
        img_path = _current_image()
        if img_path is None:
            state["pil_img"] = None
            status_var.set(f"Folder: {state['images_dir']} (0 images)")
            _draw_overlay()
            return

        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            state["pil_img"] = rgb
            state["img_size"] = rgb.size

        manifest = load_manifest(state["eval_dir"])
        cid = _sanitized_case_id(img_path)
        saved_entry = next((c for c in manifest.get("cases", []) if c.get("id") == cid), None)

        state["points"] = list(saved_entry.get("points", [])) if saved_entry else []
        state["polygon"] = []
        if saved_entry and saved_entry.get("surface_type") in ("floor", "wall"):
            surface_var.set(saved_entry["surface_type"])

        saved_tag = " [SAVED in manifest.json]" if saved_entry else " [Not saved yet]"
        status_var.set(
            f"Photo {state['index'] + 1}/{len(state['images'])}: {img_path.name} ({state['img_size'][0]}x{state['img_size'][1]}){saved_tag}"
        )
        _draw_overlay()

    def _canvas_to_norm(cx: float, cy: float) -> tuple[float, float] | None:
        x0, y0, dw, dh = state["disp_rect"]
        if dw <= 0 or dh <= 0:
            return None
        if cx < x0 or cx > x0 + dw or cy < y0 or cy > y0 + dh:
            return None
        return (
            round(max(0.0, min(1.0, (cx - x0) / dw)), 4),
            round(max(0.0, min(1.0, (cy - y0) / dh)), 4),
        )

    def _on_canvas_click(event) -> None:
        norm = _canvas_to_norm(event.x, event.y)
        if norm is None:
            return
        nx, ny = norm
        mode = tool_var.get()
        if mode == "click_pos":
            state["points"].append({"x": nx, "y": ny, "label": 1})
        elif mode == "click_neg":
            state["points"].append({"x": nx, "y": ny, "label": 0})
        elif mode == "polygon":
            state["polygon"].append((nx, ny))
        _draw_overlay()

    def _select_folder() -> None:
        chosen = filedialog.askdirectory(initialdir=str(state["images_dir"]))
        if not chosen:
            return
        state["images_dir"] = Path(chosen)
        state["images"] = discover_images(state["images_dir"])
        state["index"] = 0
        _load_current_photo()

    def _save_current() -> bool:
        img_path = _current_image()
        if img_path is None:
            return False
        try:
            entry = save_annotation_case(
                eval_dir=state["eval_dir"],
                image_path=img_path,
                surface_type=surface_var.get(),
                points=state["points"],
                polygon_norm=state["polygon"],
            )
        except Exception as exc:
            messagebox.showerror("Cannot Save Annotation", str(exc))
            return False
        status_var.set(f"Saved {entry['id']} -> {entry['ground_truth_mask']} & manifest.json")
        return True

    def _prev_photo() -> None:
        if state["index"] > 0:
            state["index"] -= 1
            _load_current_photo()

    def _next_photo() -> None:
        if state["index"] + 1 < len(state["images"]):
            state["index"] += 1
            _load_current_photo()

    tk.Button(top_frame, text="Select Images Folder...", command=_select_folder).pack(side=tk.LEFT, padx=4)
    tk.Button(top_frame, text="Prev", command=_prev_photo).pack(side=tk.LEFT, padx=4)
    tk.Button(top_frame, text="Next", command=_next_photo).pack(side=tk.LEFT, padx=4)
    tk.Label(top_frame, textvariable=status_var, font=("Segoe UI", 10, "bold")).pack(side=tk.LEFT, padx=12)

    tk.Label(controls_frame, text="Surface:").pack(side=tk.LEFT, padx=(4, 2))
    tk.Radiobutton(controls_frame, text="Floor", variable=surface_var, value="floor").pack(side=tk.LEFT)
    tk.Radiobutton(controls_frame, text="Wall", variable=surface_var, value="wall").pack(side=tk.LEFT, padx=(0, 12))

    tk.Label(controls_frame, text="Tool:").pack(side=tk.LEFT, padx=(4, 2))
    tk.Radiobutton(controls_frame, text="Click + (Include)", variable=tool_var, value="click_pos").pack(side=tk.LEFT)
    tk.Radiobutton(controls_frame, text="Click - (Exclude)", variable=tool_var, value="click_neg").pack(side=tk.LEFT)
    tk.Radiobutton(controls_frame, text="Draw GT Polygon", variable=tool_var, value="polygon").pack(side=tk.LEFT, padx=(0, 12))

    tk.Button(
        controls_frame,
        text="Undo Click",
        command=lambda: (state["points"].pop() if state["points"] else None, _draw_overlay()),
    ).pack(side=tk.LEFT, padx=2)
    tk.Button(
        controls_frame,
        text="Undo Vertex",
        command=lambda: (state["polygon"].pop() if state["polygon"] else None, _draw_overlay()),
    ).pack(side=tk.LEFT, padx=2)
    tk.Button(
        controls_frame,
        text="Clear Clicks",
        command=lambda: (state["points"].clear(), _draw_overlay()),
    ).pack(side=tk.LEFT, padx=2)
    tk.Button(
        controls_frame,
        text="Clear Polygon",
        command=lambda: (state["polygon"].clear(), _draw_overlay()),
    ).pack(side=tk.LEFT, padx=2)

    tk.Button(
        bottom_frame,
        text="Save Mask & Update manifest.json (Ctrl+S)",
        bg="#d97706",
        fg="#ffffff",
        font=("Segoe UI", 10, "bold"),
        command=_save_current,
    ).pack(side=tk.RIGHT, padx=4)
    tk.Label(
        bottom_frame,
        text=f"Output: {eval_dir}/masks/*.png and {eval_dir}/manifest.json (No model output shown)",
        fg="#57534e",
    ).pack(side=tk.LEFT)

    canvas.bind("<Button-1>", _on_canvas_click)
    canvas.bind("<Configure>", lambda _e: _draw_overlay())
    root.bind("<Control-s>", lambda _e: _save_current())
    root.bind("<Left>", lambda _e: _prev_photo())
    root.bind("<Right>", lambda _e: _next_photo())

    _load_current_photo()
    root.mainloop()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Local ground-truth annotation tool for Phase 4A dataset")
    parser.add_argument("--images-dir", type=Path, default=DEFAULT_IMAGES_DIR)
    parser.add_argument("--eval-dir", type=Path, default=DEFAULT_EVAL_DIR)
    args = parser.parse_args()
    return launch_gui(args.images_dir, args.eval_dir)


if __name__ == "__main__":
    raise SystemExit(main())
