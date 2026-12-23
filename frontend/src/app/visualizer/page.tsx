"use client";

import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  Brush,
  Camera,
  Download,
  Eraser,
  Layers,
  Loader2,
  MousePointerClick,
  Move,
  RotateCcw,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import {
  deleteRoomPhoto,
  formatMoney,
  getPublicConfig,
  listProducts,
  mediaUrl,
  roomPhotoUrl,
  segmentRoomPhoto,
  uploadRoomPhoto,
  validateVisualizerOverlay,
} from "@/lib/api";
import {
  renderPerspectiveTileComposite,
  validatePerspectiveQuad,
  type Point2D,
} from "@/lib/perspective";
import {
  GROUT_SWATCHES,
  type ClickPointInput,
  type Product,
  type PublicConfig,
  type RoomPhotoUploadOut,
  type SegmentSurfaceOut,
} from "@/lib/types";

type ToolMode = "click-add" | "click-exclude" | "brush-add" | "brush-erase" | "corners";

const DEFAULT_FLOOR_CORNERS: Point2D[] = [
  [0.18, 0.56],
  [0.82, 0.56],
  [0.98, 0.96],
  [0.02, 0.96],
];

const DEFAULT_WALL_CORNERS: Point2D[] = [
  [0.15, 0.12],
  [0.85, 0.12],
  [0.85, 0.62],
  [0.15, 0.62],
];

function VisualizerContent() {
  const searchParams = useSearchParams();
  const initialProductIdParam = searchParams.get("productId");

  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [products, setProducts] = useState<Product[]>([]);
  const [selectedProductId, setSelectedProductId] = useState<number>(0);
  const [tileOrientation, setTileOrientation] = useState<"lengthwise" | "rotated">("lengthwise");
  const [groutColor, setGroutColor] = useState<string>("#9CA3AF");

  const [consentAccepted, setConsentAccepted] = useState(false);
  const [photo, setPhoto] = useState<RoomPhotoUploadOut | null>(null);
  const [uploading, setUploading] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [surfaceType, setSurfaceType] = useState<"floor" | "wall">("floor");
  const [approxWidthMm, setApproxWidthMm] = useState<number>(3500);
  const [approxLengthMm, setApproxLengthMm] = useState<number>(4000);

  const [toolMode, setToolMode] = useState<ToolMode>("click-add");
  const [brushSize, setBrushSize] = useState<number>(28);
  const [points, setPoints] = useState<ClickPointInput[]>([]);
  const [segInfo, setSegInfo] = useState<SegmentSurfaceOut | null>(null);
  const [segmenting, setSegmenting] = useState(false);
  const [segElapsedSec, setSegElapsedSec] = useState<number>(0);

  const [corners, setCorners] = useState<Point2D[]>(DEFAULT_FLOOR_CORNERS);
  const [quadError, setQuadError] = useState<string | null>(null);
  const [scaleRepeats, setScaleRepeats] = useState<{ rx: number; ry: number } | null>(null);

  const [splitPct, setSplitPct] = useState<number>(65);
  const [holdBefore, setHoldBefore] = useState<boolean>(false);

  const stageRef = useRef<HTMLDivElement | null>(null);
  const baseImageRef = useRef<HTMLImageElement | null>(null);
  const maskCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const compositeCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const [imageVersion, setImageVersion] = useState(0);
  const [tileTexData, setTileTexData] = useState<ImageData | null>(null);
  const draggingCornerIdx = useRef<number | null>(null);
  const paintingActive = useRef<boolean>(false);
  const segAbortRef = useRef<AbortController | null>(null);
  const segReqIdRef = useRef<number>(0);

  useEffect(() => {
    if (!segmenting) {
      setSegElapsedSec(0);
      return;
    }
    const startedAt = Date.now();
    setSegElapsedSec(0);
    const id = window.setInterval(() => {
      setSegElapsedSec(Math.floor((Date.now() - startedAt) / 1000));
    }, 250);
    return () => window.clearInterval(id);
  }, [segmenting]);

  useEffect(() => {
    return () => {
      segAbortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    Promise.all([getPublicConfig(), listProducts({ page_size: 100, sort: "name" })])
      .then(([cfg, res]) => {
        setConfig(cfg);
        setProducts(res.items);
        if (res.items.length > 0) {
          const reqId = initialProductIdParam ? Number(initialProductIdParam) : NaN;
          const found = res.items.find((p) => p.id === reqId) || res.items[0];
          setSelectedProductId(found.id);
        }
      })
      .catch((e) => setErrorMsg(e instanceof Error ? e.message : "Failed to initialize visualizer"));
  }, [initialProductIdParam]);

  const selectedProduct = products.find((p) => p.id === selectedProductId) || null;

  // Load selected product swatch texture (if available) into memory
  useEffect(() => {
    setTileTexData(null);
    if (!selectedProduct?.images?.[0]) return;
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      const c = document.createElement("canvas");
      const s = 128;
      c.width = s;
      c.height = s;
      const ctx = c.getContext("2d");
      if (!ctx) return;
      ctx.drawImage(img, 0, 0, s, s);
      setTileTexData(ctx.getImageData(0, 0, s, s));
    };
    img.src = mediaUrl(selectedProduct.images[0].url);
  }, [selectedProduct]);

  const redrawComposite = useCallback(() => {
    const img = baseImageRef.current;
    const maskC = maskCanvasRef.current;
    const outC = compositeCanvasRef.current;
    if (!img || !maskC || !outC || !selectedProduct) return;

    const val = validatePerspectiveQuad(corners);
    if (!val.valid) {
      setQuadError(val.reason || "Invalid perspective quad");
      return;
    }
    setQuadError(null);

    const tileX = tileOrientation === "lengthwise" ? selectedProduct.length_mm : selectedProduct.width_mm;
    const tileY = tileOrientation === "lengthwise" ? selectedProduct.width_mm : selectedProduct.length_mm;
    const rx = scaleRepeats ? scaleRepeats.rx : Math.max(0.2, approxWidthMm / tileX);
    const ry = scaleRepeats ? scaleRepeats.ry : Math.max(0.2, approxLengthMm / tileY);

    renderPerspectiveTileComposite({
      baseImage: img,
      maskCanvas: maskC,
      outputCanvas: outC,
      corners,
      repeatsX: rx,
      repeatsY: ry,
      tileColourHex: selectedProduct.colour_hex || "#EAE6DF",
      tileImageData: tileTexData,
      groutColourHex: groutColor,
      jointRatioX: 2.5 / tileX,
      jointRatioY: 2.5 / tileY,
    });
  }, [corners, selectedProduct, tileOrientation, tileTexData, groutColor, approxWidthMm, approxLengthMm, scaleRepeats]);

  useEffect(() => {
    redrawComposite();
  }, [redrawComposite, imageVersion]);

  // Server quad & scale validation (non-blocking live guard)
  useEffect(() => {
    if (!photo || !selectedProductId) return;
    const timer = setTimeout(() => {
      validateVisualizerOverlay(photo.photo_token, {
        product_id: selectedProductId,
        surface_type: surfaceType,
        approximate_width_mm: Number(approxWidthMm) || 3500,
        approximate_length_mm: Number(approxLengthMm) || 4000,
        corners,
        tile_orientation: tileOrientation,
      })
        .then((res) => {
          setQuadError(null);
          setScaleRepeats({ rx: res.repeats_x, ry: res.repeats_y });
        })
        .catch((e) => {
          setQuadError(e instanceof Error ? e.message : "Invalid perspective quad");
        });
    }, 200);
    return () => clearTimeout(timer);
  }, [photo, selectedProductId, surfaceType, approxWidthMm, approxLengthMm, corners, tileOrientation]);

  const handleUpload = async (file: File | undefined) => {
    if (!file) return;
    setErrorMsg(null);
    setUploading(true);
    try {
      const uploaded = await uploadRoomPhoto(file, consentAccepted);
      setPhoto(uploaded);
      setPoints([]);
      setSegInfo(null);
      const initCorners = surfaceType === "wall" ? DEFAULT_WALL_CORNERS : DEFAULT_FLOOR_CORNERS;
      setCorners(initCorners);

      const img = new Image();
      img.crossOrigin = "anonymous";
      img.onload = () => {
        baseImageRef.current = img;
        const maxSide = 960;
        const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
        const cw = Math.max(1, Math.round(img.width * scale));
        const ch = Math.max(1, Math.round(img.height * scale));

        const mc = document.createElement("canvas");
        mc.width = cw;
        mc.height = ch;
        const mCtx = mc.getContext("2d");
        if (mCtx) {
          mCtx.fillStyle = "#FFFFFF";
          mCtx.fillRect(0, 0, cw, ch);
        }
        maskCanvasRef.current = mc;

        if (compositeCanvasRef.current) {
          compositeCanvasRef.current.width = cw;
          compositeCanvasRef.current.height = ch;
        }
        setImageVersion((v) => v + 1);
      };
      img.src = roomPhotoUrl(uploaded.photo_token);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Photo upload failed");
    } finally {
      setUploading(false);
    }
  };

  const handleDelete = async () => {
    if (!photo) return;
    setDeleting(true);
    setErrorMsg(null);
    try {
      await deleteRoomPhoto(photo.photo_token);
      setPhoto(null);
      setPoints([]);
      setSegInfo(null);
      baseImageRef.current = null;
      maskCanvasRef.current = null;
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Delete failed");
    } finally {
      setDeleting(false);
    }
  };

  const applyMaskFromBase64 = (b64: string) => {
    const mc = maskCanvasRef.current;
    if (!mc) return;
    const mImg = new Image();
    mImg.onload = () => {
      const ctx = mc.getContext("2d");
      if (!ctx) return;
      ctx.clearRect(0, 0, mc.width, mc.height);
      ctx.drawImage(mImg, 0, 0, mc.width, mc.height);
      setImageVersion((v) => v + 1);
    };
    mImg.src = `data:image/png;base64,${b64}`;
  };

  const cancelSegmentation = useCallback((switchToMode?: ToolMode) => {
    segReqIdRef.current += 1;
    if (segAbortRef.current) {
      segAbortRef.current.abort();
      segAbortRef.current = null;
    }
    setSegmenting(false);
    if (switchToMode) {
      setToolMode(switchToMode);
    }
  }, []);

  const runSegmentation = async (nextPts: ClickPointInput[]) => {
    if (!photo || nextPts.length === 0) return;
    segAbortRef.current?.abort();
    const ctrl = new AbortController();
    segAbortRef.current = ctrl;
    const reqId = ++segReqIdRef.current;

    setSegmenting(true);
    setErrorMsg(null);
    try {
      const res = await segmentRoomPhoto(
        photo.photo_token,
        {
          surface_type: surfaceType,
          points: nextPts,
        },
        ctrl.signal
      );
      if (ctrl.signal.aborted || reqId !== segReqIdRef.current) return;
      setSegInfo(res);
      if (res.model_used && res.mask_png_base64) {
        applyMaskFromBase64(res.mask_png_base64);
        const val = validatePerspectiveQuad(res.suggested_corners);
        if (val.valid) setCorners(res.suggested_corners);
      } else {
        setToolMode("brush-add");
      }
    } catch (e) {
      if (
        (e instanceof DOMException && e.name === "AbortError") ||
        ctrl.signal.aborted ||
        reqId !== segReqIdRef.current
      ) {
        return;
      }
      setErrorMsg(e instanceof Error ? e.message : "Segmentation failed; switch to manual brush/corners.");
      setToolMode("brush-add");
    } finally {
      if (reqId === segReqIdRef.current) {
        setSegmenting(false);
        segAbortRef.current = null;
      }
    }
  };

  // Convert client pointer event into normalized photo coords (outside [0, 1] allowed for corner dragging)
  const pointerToNormalized = (clientX: number, clientY: number): Point2D | null => {
    const el = stageRef.current;
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return null;
    return [(clientX - rect.left) / rect.width, (clientY - rect.top) / rect.height];
  };

  const paintAt = (nx: number, ny: number, addMode: boolean) => {
    const mc = maskCanvasRef.current;
    if (!mc) return;
    const ctx = mc.getContext("2d");
    if (!ctx) return;
    const px = nx * mc.width;
    const py = ny * mc.height;
    ctx.beginPath();
    ctx.arc(px, py, brushSize * (mc.width / 600), 0, Math.PI * 2);
    if (addMode) {
      ctx.globalCompositeOperation = "source-over";
      ctx.fillStyle = "#FFFFFF";
      ctx.fill();
    } else {
      ctx.globalCompositeOperation = "destination-out";
      ctx.fill();
    }
    redrawComposite();
  };

  const handlePointerDown = (e: React.PointerEvent) => {
    if (!photo) return;
    const pt = pointerToNormalized(e.clientX, e.clientY);
    if (!pt) return;
    const [nx, ny] = pt;

    if (toolMode === "click-add" || toolMode === "click-exclude") {
      if (nx < 0 || nx > 1 || ny < 0 || ny > 1) return;
      const newPt: ClickPointInput = {
        x: Number(nx.toFixed(4)),
        y: Number(ny.toFixed(4)),
        label: toolMode === "click-add" ? 1 : 0,
      };
      const updated = [...points, newPt];
      setPoints(updated);
      runSegmentation(updated);
      return;
    }

    if (toolMode === "brush-add" || toolMode === "brush-erase") {
      paintingActive.current = true;
      (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
      paintAt(nx, ny, toolMode === "brush-add");
    }
  };

  const handlePointerMove = (e: React.PointerEvent) => {
    const pt = pointerToNormalized(e.clientX, e.clientY);
    if (!pt) return;
    const [nx, ny] = pt;

    if (draggingCornerIdx.current !== null) {
      const idx = draggingCornerIdx.current;
      const clampedX = Math.max(-2.5, Math.min(3.5, nx));
      const clampedY = Math.max(-2.5, Math.min(3.5, ny));
      setCorners((prev) =>
        prev.map((c, i) => (i === idx ? [Number(clampedX.toFixed(4)), Number(clampedY.toFixed(4))] : c))
      );
      return;
    }

    if (paintingActive.current && (toolMode === "brush-add" || toolMode === "brush-erase")) {
      paintAt(nx, ny, toolMode === "brush-add");
    }
  };

  const handlePointerUp = () => {
    draggingCornerIdx.current = null;
    paintingActive.current = false;
  };

  const handleDownload = () => {
    const img = baseImageRef.current;
    const maskC = maskCanvasRef.current;
    if (!img || !maskC || !selectedProduct) return;

    const dlCanvas = document.createElement("canvas");
    dlCanvas.width = img.width;
    dlCanvas.height = img.height;
    const tileX = tileOrientation === "lengthwise" ? selectedProduct.length_mm : selectedProduct.width_mm;
    const tileY = tileOrientation === "lengthwise" ? selectedProduct.width_mm : selectedProduct.length_mm;
    const rx = scaleRepeats ? scaleRepeats.rx : Math.max(0.2, approxWidthMm / tileX);
    const ry = scaleRepeats ? scaleRepeats.ry : Math.max(0.2, approxLengthMm / tileY);

    const ok = renderPerspectiveTileComposite({
      baseImage: img,
      maskCanvas: maskC,
      outputCanvas: dlCanvas,
      corners,
      repeatsX: rx,
      repeatsY: ry,
      tileColourHex: selectedProduct.colour_hex || "#EAE6DF",
      tileImageData: tileTexData,
      groutColourHex: groutColor,
      jointRatioX: 2.5 / tileX,
      jointRatioY: 2.5 / tileY,
      stampLabel: "Approximate visualization",
    });
    if (!ok) return;

    const url = dlCanvas.toDataURL("image/png");
    const a = document.createElement("a");
    a.href = url;
    a.download = `visual_preview_${selectedProduct.code}.png`;
    a.click();
  };

  const resetFullQuadMask = (fill: boolean) => {
    const mc = maskCanvasRef.current;
    if (!mc) return;
    const ctx = mc.getContext("2d");
    if (!ctx) return;
    ctx.globalCompositeOperation = "source-over";
    ctx.clearRect(0, 0, mc.width, mc.height);
    if (fill) {
      ctx.fillStyle = "#FFFFFF";
      ctx.fillRect(0, 0, mc.width, mc.height);
    }
    setImageVersion((v) => v + 1);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-stone-900">Room Photo Visualizer</h1>
          <p className="text-xs sm:text-sm text-stone-500">
            Upload a room photo, use click-assisted segmentation + manual refinement, and preview tile perspective.
          </p>
        </div>
        <span
          data-testid="approximate-banner"
          className="px-3 py-1 rounded-full bg-amber-100 border border-amber-300 text-amber-900 text-xs font-semibold"
        >
          Approximate visualization
        </span>
      </div>

      {errorMsg && (
        <div className="rounded-xl bg-red-50 border border-red-300 p-3 text-xs sm:text-sm text-red-800">
          {errorMsg}
        </div>
      )}

      {/* Upload & Consent Card */}
      <div className="bg-white rounded-2xl border border-stone-200 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-semibold text-sm text-stone-900 flex items-center gap-1.5">
            <Camera className="h-4 w-4" /> Room Photo Upload (Private &amp; EXIF-Stripped)
          </h2>
          {photo && (
            <button
              type="button"
              disabled={deleting}
              onClick={handleDelete}
              data-testid="delete-room-photo-btn"
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-red-300 text-red-700 text-xs font-semibold hover:bg-red-50"
            >
              <Trash2 className="h-3.5 w-3.5" /> Delete Photo
            </button>
          )}
        </div>

        <label className="flex items-start gap-2 text-xs sm:text-sm text-stone-700 cursor-pointer">
          <input
            type="checkbox"
            checked={consentAccepted}
            onChange={(e) => setConsentAccepted(e.target.checked)}
            data-testid="visualizer-consent-checkbox"
            className="mt-0.5 rounded text-amber-600"
          />
          <span>
            I consent to private temporary processing of this room photo. EXIF/GPS metadata is stripped before saving
            {config?.photo_retention_hours
              ? ` and photos auto-expire after ${config.photo_retention_hours} hour(s).`
              : " (requires retention setting in Admin Settings)."}
          </span>
        </label>

        <div className="flex flex-wrap items-center gap-3">
          <label
            className={`inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl text-xs sm:text-sm font-semibold transition ${
              consentAccepted && !uploading
                ? "bg-stone-900 text-white cursor-pointer hover:bg-stone-800"
                : "bg-stone-200 text-stone-500 cursor-not-allowed"
            }`}
          >
            <Upload className="h-4 w-4" />
            {uploading ? "Uploading..." : photo ? "Upload Another Photo" : "Choose Room Photo"}
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              disabled={!consentAccepted || uploading}
              data-testid="visualizer-file-input"
              className="hidden"
              onChange={(e) => handleUpload(e.target.files?.[0])}
            />
          </label>
          {photo && (
            <span className="text-xs text-stone-500">
              {photo.width_px}×{photo.height_px}px • Expires {new Date(photo.expires_at).toLocaleString()}
            </span>
          )}
        </div>
      </div>

      {/* Surface Config, Scale & Tile Picker */}
      <div className="bg-white rounded-2xl border border-stone-200 p-4 space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm">
          <div>
            <label className="block text-xs font-medium text-stone-600 mb-1">Surface Area</label>
            <select
              value={surfaceType}
              onChange={(e) => {
                const next = e.target.value as "floor" | "wall";
                setSurfaceType(next);
                setCorners(next === "wall" ? DEFAULT_WALL_CORNERS : DEFAULT_FLOOR_CORNERS);
              }}
              data-testid="visualizer-surface-type"
              className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
            >
              <option value="floor">Floor</option>
              <option value="wall">Wall</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-stone-600 mb-1">
              Approx. Surface Width (mm)
            </label>
            <input
              type="number"
              min="100"
              max="100000"
              value={approxWidthMm}
              onChange={(e) => setApproxWidthMm(Number(e.target.value))}
              className="w-full rounded-lg border border-stone-300 px-2.5 py-2"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-stone-600 mb-1">
              Approx. {surfaceType === "wall" ? "Wall Height (mm)" : "Floor Length (mm)"}
            </label>
            <input
              type="number"
              min="100"
              max="100000"
              value={approxLengthMm}
              onChange={(e) => setApproxLengthMm(Number(e.target.value))}
              className="w-full rounded-lg border border-stone-300 px-2.5 py-2"
            />
          </div>
        </div>
        <p className="text-[11px] text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1.5">
          Approximate dimensions are used only to scale this visual preview, never for measurements or quotations.
        </p>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm pt-1">
          <div className="sm:col-span-2">
            <label className="block text-xs font-medium text-stone-600 mb-1">Catalogue Tile</label>
            <select
              value={selectedProductId}
              onChange={(e) => setSelectedProductId(Number(e.target.value))}
              className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
            >
              {products.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.length_mm}×{p.width_mm}mm, {p.finish}) —{" "}
                  {formatMoney(config?.currency_symbol || "₹", p.price_per_m2)}/m²
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-stone-600 mb-1">Tile Orientation</label>
            <select
              value={tileOrientation}
              onChange={(e) => setTileOrientation(e.target.value as "lengthwise" | "rotated")}
              className="w-full rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
            >
              <option value="lengthwise">Lengthwise</option>
              <option value="rotated">Rotated</option>
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-1">
          <span className="text-xs font-medium text-stone-600">Grout:</span>
          {GROUT_SWATCHES.map((sw) => (
            <button
              key={sw.hex}
              type="button"
              title={sw.name}
              onClick={() => setGroutColor(sw.hex)}
              className={`w-6 h-6 rounded-full border-2 ${
                groutColor.toLowerCase() === sw.hex.toLowerCase()
                  ? "border-amber-600 scale-110"
                  : "border-stone-300"
              }`}
              style={{ backgroundColor: sw.hex }}
            />
          ))}
        </div>
      </div>

      {/* Interactive Workspace */}
      {photo && (
        <div className="bg-white rounded-2xl border border-stone-200 p-3 sm:p-4 space-y-3" data-testid="visualizer-workspace">
          {/* Toolbar */}
          <div className="flex flex-wrap gap-1.5">
            {(
              [
                ["click-add", "Click Segment (+)", MousePointerClick],
                ["click-exclude", "Click Exclude (-)", Layers],
                ["brush-add", "Paint Mask", Brush],
                ["brush-erase", "Erase Mask", Eraser],
                ["corners", "Move 4 Corners", Move],
              ] as const
            ).map(([m, lbl, Icon]) => (
              <button
                key={m}
                type="button"
                data-testid={`tool-${m}`}
                onClick={() => {
                  if (segmenting && (m === "brush-add" || m === "brush-erase" || m === "corners")) {
                    cancelSegmentation(m);
                  } else {
                    setToolMode(m);
                  }
                }}
                className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold ${
                  toolMode === m
                    ? "bg-amber-600 text-white"
                    : "bg-stone-100 text-stone-700 hover:bg-stone-200"
                }`}
              >
                <Icon className="h-3.5 w-3.5" /> {lbl}
              </button>
            ))}
            <button
              type="button"
              onClick={() => {
                if (segmenting) cancelSegmentation();
                setPoints([]);
                resetFullQuadMask(true);
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium border border-stone-300 text-stone-700 hover:bg-stone-50"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Reset Mask
            </button>
          </div>

          {segmenting && (
            <div
              data-testid="segmentation-progress"
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg px-3 py-2 bg-amber-50 border border-amber-200 text-amber-900 text-xs"
            >
              <div className="flex items-center gap-2">
                <Loader2 className="h-4 w-4 animate-spin text-amber-700 shrink-0" />
                <span>
                  Segmenting {surfaceType} on CPU ({segElapsedSec}s)… You can cancel or switch to Paint/Erase/4 Corners anytime.
                </span>
              </div>
              <button
                type="button"
                onClick={() => cancelSegmentation("brush-add")}
                data-testid="cancel-segmentation-btn"
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-white border border-amber-300 text-amber-900 font-semibold hover:bg-amber-100"
              >
                <X className="h-3.5 w-3.5" /> Cancel & Use Manual
              </button>
            </div>
          )}

          {(toolMode === "brush-add" || toolMode === "brush-erase") && (
            <div className="flex items-center gap-3 text-xs text-stone-600">
              <span>Brush Size: {brushSize}px</span>
              <input
                type="range"
                min="6"
                max="80"
                value={brushSize}
                onChange={(e) => setBrushSize(Number(e.target.value))}
                className="flex-1 max-w-48"
              />
            </div>
          )}

          {segInfo && (
            <div className="text-[11px] rounded-lg px-2.5 py-1.5 bg-stone-50 border border-stone-200 text-stone-600">
              {segInfo.model_used
                ? `Click-assisted segmentation (${segInfo.model_id}, ${segInfo.onnx_export_license}) completed in ${segInfo.latency_ms} ms. Refine manually with Brush or 4 Corners.`
                : segInfo.fallback_reason}
            </div>
          )}

          {quadError && (
            <div className="text-xs rounded-lg px-3 py-2 bg-red-50 border border-red-300 text-red-800">
              {quadError}
            </div>
          )}

          {/* Stage with generous outer padding so corners can be dragged OUTSIDE the photo */}
          <div className="bg-stone-900 rounded-xl p-6 sm:p-10 overflow-hidden select-none touch-none">
            <div
              ref={stageRef}
              onPointerDown={handlePointerDown}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerUp}
              className="relative w-full mx-auto"
              style={{ aspectRatio: `${photo.width_px} / ${photo.height_px}` }}
            >
              {/* Original photo ("Before") */}
              <img
                src={roomPhotoUrl(photo.photo_token)}
                alt="Uploaded room"
                className="absolute inset-0 w-full h-full object-fill pointer-events-none"
              />

              {/* Perspective tile composite ("After"), clipped by Before/After slider */}
              <canvas
                ref={compositeCanvasRef}
                className="absolute inset-0 w-full h-full pointer-events-none"
                style={{
                  clipPath: holdBefore ? "inset(0 0 0 100%)" : `inset(0 0 0 ${100 - splitPct}%)`,
                }}
              />

              {/* Prompt click markers & draggable 4 perspective corners */}
              <svg
                viewBox="0 0 1 1"
                className="absolute inset-0 w-full h-full overflow-visible pointer-events-none"
                preserveAspectRatio="none"
              >
                <polygon
                  points={corners.map(([x, y]) => `${x},${y}`).join(" ")}
                  fill="none"
                  stroke={quadError ? "#EF4444" : "#F59E0B"}
                  strokeWidth="0.005"
                  strokeDasharray="0.015"
                />
                {points.map((pt, idx) => (
                  <circle
                    key={idx}
                    cx={pt.x}
                    cy={pt.y}
                    r="0.014"
                    fill={pt.label === 1 ? "#10B981" : "#EF4444"}
                    stroke="#FFFFFF"
                    strokeWidth="0.004"
                  />
                ))}
              </svg>

              {/* Draggable HTML corner handles (accessible even outside [0, 1]) */}
              {corners.map(([cx, cy], idx) => (
                <button
                  key={idx}
                  type="button"
                  aria-label={`Corner ${idx + 1}`}
                  onPointerDown={(e) => {
                    e.stopPropagation();
                    draggingCornerIdx.current = idx;
                    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
                  }}
                  onPointerMove={handlePointerMove}
                  onPointerUp={handlePointerUp}
                  className="absolute -translate-x-1/2 -translate-y-1/2 w-6 h-6 rounded-full bg-amber-500 border-2 border-white shadow-md text-[10px] font-bold text-white flex items-center justify-center cursor-move touch-none"
                  style={{ left: `${cx * 100}%`, top: `${cy * 100}%` }}
                >
                  {idx + 1}
                </button>
              ))}

              <div className="absolute bottom-2 right-2 px-2 py-0.5 rounded bg-stone-900/80 text-amber-100 text-[10px] font-semibold pointer-events-none">
                Approximate visualization
              </div>
            </div>
          </div>

          {/* Before / After Slider + Hold Toggle + Download */}
          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <div className="flex items-center gap-2 flex-1 min-w-[200px] text-xs text-stone-600">
              <span>Before</span>
              <input
                type="range"
                min="0"
                max="100"
                value={splitPct}
                onChange={(e) => setSplitPct(Number(e.target.value))}
                className="flex-1"
              />
              <span>After ({splitPct}%)</span>
            </div>

            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onMouseDown={() => setHoldBefore(true)}
                onMouseUp={() => setHoldBefore(false)}
                onMouseLeave={() => setHoldBefore(false)}
                onTouchStart={() => setHoldBefore(true)}
                onTouchEnd={() => setHoldBefore(false)}
                onClick={() => setHoldBefore((v) => !v)}
                className="px-3 py-2 rounded-xl border border-stone-300 text-xs font-semibold text-stone-700 hover:bg-stone-50"
              >
                {holdBefore ? "Showing Original" : "Toggle Original"}
              </button>
              <button
                type="button"
                disabled={Boolean(quadError) || segmenting}
                onClick={handleDownload}
                data-testid="download-visualizer-btn"
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-amber-600 text-white text-xs sm:text-sm font-semibold hover:bg-amber-700 disabled:opacity-50"
              >
                <Download className="h-4 w-4" /> Download Image
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function VisualizerPage() {
  return (
    <Suspense fallback={<div className="py-12 text-center text-sm text-stone-500">Loading visualizer...</div>}>
      <VisualizerContent />
    </Suspense>
  );
}
