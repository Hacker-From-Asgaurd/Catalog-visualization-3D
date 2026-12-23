"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertTriangle, Box, FileText, Grid2X2, Plus, Printer, Trash2 } from "lucide-react";
import { SurfaceGridPreview } from "@/components/SurfaceGridPreview";

const Room3DPreview = dynamic(
  () => import("@/components/Room3DPreview").then((mod) => mod.Room3DPreview),
  {
    ssr: false,
    loading: () => (
      <div className="h-[340px] rounded-xl border border-stone-200 bg-stone-100 flex items-center justify-center text-xs text-stone-500">
        Loading 3D room viewer...
      </div>
    ),
  }
);
import {
  createQuotation,
  formatMoney,
  getPublicConfig,
  listProducts,
  previewCalculation,
} from "@/lib/api";
import {
  GROUT_SWATCHES,
  LAYOUT_ORIGINS,
  PATTERNS,
  type CalculationPreview,
  type LayoutOriginType,
  type OpeningInput,
  type PatternType,
  type Product,
  type PublicConfig,
  type SurfaceInput,
} from "@/lib/types";

interface SurfaceFormItem {
  id: string;
  product_id: number;
  surface_type: "floor" | "wall";
  label: string;
  length_mm: number;
  width_mm: number;
  joint_mm: number;
  pattern: PatternType;
  orientation: "auto" | "lengthwise" | "rotated";
  layout_origin: LayoutOriginType;
  grout_color: string;
  openings: OpeningInput[];
}

function CalculatorContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialProductIdParam = searchParams.get("productId");
  const noWebGLParam = searchParams.get("noWebGL") === "1";

  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [products, setProducts] = useState<Product[]>([]);
  const [surfaces, setSurfaces] = useState<SurfaceFormItem[]>([]);
  const [viewMode, setViewMode] = useState<"2d" | "3d">("2d");

  const [includeAdhesive, setIncludeAdhesive] = useState(true);
  const [includeGrout, setIncludeGrout] = useState(true);
  const [includeLabour, setIncludeLabour] = useState(true);
  const [includeTransport, setIncludeTransport] = useState(false);

  const [customerName, setCustomerName] = useState("");
  const [customerPhone, setCustomerPhone] = useState("");
  const [notes, setNotes] = useState("");

  const [preview, setPreview] = useState<CalculationPreview | null>(null);
  const [calcError, setCalcError] = useState<string | null>(null);
  const [loadingInit, setLoadingInit] = useState(true);
  const [calculating, setCalculating] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    async function init() {
      try {
        const [cfg, prodRes] = await Promise.all([
          getPublicConfig(),
          listProducts({ page_size: 100, sort: "name" }),
        ]);
        setConfig(cfg);
        setProducts(prodRes.items);

        if (prodRes.items.length > 0) {
          const requestedId = initialProductIdParam ? Number(initialProductIdParam) : NaN;
          const found = prodRes.items.find((p) => p.id === requestedId) || prodRes.items[0];
          setSurfaces([
            {
              id: "surf-1",
              product_id: found.id,
              surface_type: "floor",
              label: "Living Room Floor",
              length_mm: 4000,
              width_mm: 3000,
              joint_mm: cfg.default_joint_mm ?? 2,
              pattern: "straight",
              orientation: "auto",
              layout_origin: "bottom-left",
              grout_color: "#9CA3AF",
              openings: [],
            },
          ]);
        }
      } catch (e) {
        setCalcError(e instanceof Error ? e.message : "Failed to initialize calculator");
      } finally {
        setLoadingInit(false);
      }
    }
    init();
  }, [initialProductIdParam]);

  const runPreview = useCallback(async () => {
    if (surfaces.length === 0) return;
    setCalculating(true);
    setCalcError(null);
    try {
      const payloadSurfaces: SurfaceInput[] = surfaces.map((s) => ({
        product_id: Number(s.product_id),
        surface_type: s.surface_type,
        label: s.label.trim() || "Surface",
        length_mm: Number(s.length_mm),
        width_mm: Number(s.width_mm),
        joint_mm: Number(s.joint_mm),
        pattern: s.pattern,
        orientation: s.orientation,
        layout_origin: s.layout_origin,
        grout_color: s.grout_color,
        openings: s.openings.map((o) => ({
          width_mm: Number(o.width_mm),
          height_mm: Number(o.height_mm),
          offset_left_mm: Number(o.offset_left_mm),
          offset_bottom_mm: Number(o.offset_bottom_mm),
        })),
      }));
      const res = await previewCalculation({
        surfaces: payloadSurfaces,
        include_adhesive: includeAdhesive,
        include_grout: includeGrout,
        include_labour: includeLabour,
        include_transport: includeTransport,
      });
      setPreview(res);
    } catch (e) {
      setPreview(null);
      setCalcError(e instanceof Error ? e.message : "Calculation failed");
    } finally {
      setCalculating(false);
    }
  }, [surfaces, includeAdhesive, includeGrout, includeLabour, includeTransport]);

  useEffect(() => {
    if (!loadingInit && surfaces.length > 0) {
      const timer = setTimeout(() => {
        runPreview();
      }, 250);
      return () => clearTimeout(timer);
    }
  }, [loadingInit, surfaces, runPreview]);

  const addSurface = (type: "floor" | "wall") => {
    if (products.length === 0) return;
    const defaultProduct = surfaces[0]?.product_id || products[0].id;
    const count = surfaces.length + 1;
    setSurfaces((prev) => [
      ...prev,
      {
        id: `surf-${Date.now()}-${count}`,
        product_id: defaultProduct,
        surface_type: type,
        label: type === "floor" ? `Floor ${count}` : `Wall ${count}`,
        length_mm: 3000,
        width_mm: type === "wall" ? 2400 : 3000,
        joint_mm: config?.default_joint_mm ?? 2,
        pattern: "straight",
        orientation: "auto",
        layout_origin: "bottom-left",
        grout_color: "#9CA3AF",
        openings: [],
      },
    ]);
  };

  const updateSurface = (id: string, patch: Partial<SurfaceFormItem>) => {
    setSurfaces((prev) =>
      prev.map((s) => {
        if (s.id !== id) return s;
        const next = { ...s, ...patch };
        const prod = products.find((p) => p.id === next.product_id);
        if (
          prod &&
          prod.length_mm === prod.width_mm &&
          (next.pattern === "brick" || next.pattern === "herringbone" || next.pattern === "chevron")
        ) {
          next.pattern = "straight";
        }
        return next;
      })
    );
  };

  const removeSurface = (id: string) => {
    setSurfaces((prev) => prev.filter((s) => s.id !== id));
  };

  const addOpening = (surfaceId: string) => {
    setSurfaces((prev) =>
      prev.map((s) =>
        s.id === surfaceId
          ? {
              ...s,
              openings: [
                ...s.openings,
                { width_mm: 900, height_mm: 2100, offset_left_mm: 300, offset_bottom_mm: 0 },
              ],
            }
          : s
      )
    );
  };

  const updateOpening = (surfaceId: string, idx: number, patch: Partial<OpeningInput>) => {
    setSurfaces((prev) =>
      prev.map((s) =>
        s.id === surfaceId
          ? {
              ...s,
              openings: s.openings.map((o, i) => (i === idx ? { ...o, ...patch } : o)),
            }
          : s
      )
    );
  };

  const removeOpening = (surfaceId: string, idx: number) => {
    setSurfaces((prev) =>
      prev.map((s) =>
        s.id === surfaceId ? { ...s, openings: s.openings.filter((_, i) => i !== idx) } : s
      )
    );
  };

  const handleSaveQuotation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (surfaces.length === 0) return;
    setSubmitting(true);
    setCalcError(null);
    try {
      const payloadSurfaces: SurfaceInput[] = surfaces.map((s) => ({
        product_id: Number(s.product_id),
        surface_type: s.surface_type,
        label: s.label.trim() || "Surface",
        length_mm: Number(s.length_mm),
        width_mm: Number(s.width_mm),
        joint_mm: Number(s.joint_mm),
        pattern: s.pattern,
        orientation: s.orientation,
        layout_origin: s.layout_origin,
        grout_color: s.grout_color,
        openings: s.openings.map((o) => ({
          width_mm: Number(o.width_mm),
          height_mm: Number(o.height_mm),
          offset_left_mm: Number(o.offset_left_mm),
          offset_bottom_mm: Number(o.offset_bottom_mm),
        })),
      }));
      const created = await createQuotation({
        surfaces: payloadSurfaces,
        include_adhesive: includeAdhesive,
        include_grout: includeGrout,
        include_labour: includeLabour,
        include_transport: includeTransport,
        customer_name: customerName.trim() || undefined,
        customer_phone: customerPhone.trim() || undefined,
        notes: notes.trim() || undefined,
      });
      router.push(`/quotations/${encodeURIComponent(created.public_token)}`);
    } catch (err) {
      setCalcError(err instanceof Error ? err.message : "Failed to create quotation");
    } finally {
      setSubmitting(false);
    }
  };

  const currency = config?.currency_symbol || "₹";
  const hasChevron = surfaces.some((s) => s.pattern === "chevron");

  if (loadingInit) {
    return <div className="py-12 text-center text-sm text-stone-500">Loading calculator...</div>;
  }

  if (config && !config.rates_configured) {
    return (
      <div className="bg-amber-50 border border-amber-300 rounded-2xl p-6 text-sm text-amber-900 space-y-2">
        <p className="font-semibold">Showroom rates are not configured yet.</p>
        <p>Please sign in to Admin &gt; Settings to configure wastage, tax rates, labour, and accessories.</p>
      </div>
    );
  }

  if (products.length === 0) {
    return (
      <div className="bg-white border border-stone-200 rounded-2xl p-6 text-sm text-stone-700">
        No active tiles in the catalogue yet. Add products in Admin first.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 no-print">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-stone-900">Tile Layout &amp; 3D Room Calculator</h1>
          <p className="text-xs sm:text-sm text-stone-500">
            Configure dimensions (mm), pattern, grout colour, and direction. Offcuts are not reused.
          </p>
        </div>
        <button
          type="button"
          onClick={() => window.print()}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-stone-300 bg-white text-xs sm:text-sm font-medium text-stone-700 hover:bg-stone-100"
        >
          <Printer className="h-4 w-4" /> Print 2D Layout
        </button>
      </div>

      {hasChevron && (
        <div className="rounded-xl bg-amber-50 border border-amber-300 px-3.5 py-2.5 text-xs sm:text-sm font-medium text-amber-900">
          Chevron uses mitred pieces; one piece consumes one tile.
        </div>
      )}

      {/* View Mode Switch (2D vs 3D Room) */}
      {preview && (
        <div className="bg-white rounded-2xl border border-stone-200 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 no-print">
            <div className="flex gap-1.5">
              <button
                type="button"
                onClick={() => setViewMode("2d")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold ${
                  viewMode === "2d"
                    ? "bg-stone-900 text-white"
                    : "bg-stone-100 text-stone-700 hover:bg-stone-200"
                }`}
              >
                <Grid2X2 className="h-3.5 w-3.5" /> 2D Layout
              </button>
              <button
                type="button"
                onClick={() => setViewMode("3d")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold ${
                  viewMode === "3d"
                    ? "bg-amber-600 text-white"
                    : "bg-stone-100 text-stone-700 hover:bg-stone-200"
                }`}
              >
                <Box className="h-3.5 w-3.5" /> 3D Room
              </button>
            </div>
            <span className="text-[11px] text-stone-500">
              Visual colour &amp; finish preview is approximate
            </span>
          </div>

          {viewMode === "3d" ? (
            <Room3DPreview surfaces={preview.surfaces} forceFallback={noWebGLParam} />
          ) : (
            <div className="space-y-3">
              {preview.surfaces.map((surf, idx) => (
                <SurfaceGridPreview key={`${surf.product_id}-${idx}`} surface={surf} />
              ))}
            </div>
          )}
        </div>
      )}

      {/* Surfaces Builder */}
      <div className="space-y-4 no-print">
        {surfaces.map((s, sIdx) => {
          const prod = products.find((p) => p.id === s.product_id);
          const isSquare = prod ? prod.length_mm === prod.width_mm : false;
          const calcSurf = preview?.surfaces[sIdx];
          return (
            <div key={s.id} className="bg-white rounded-2xl border border-stone-200 p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-stone-100 text-stone-800 capitalize">
                    {s.surface_type}
                  </span>
                  <input
                    type="text"
                    value={s.label}
                    onChange={(e) => updateSurface(s.id, { label: e.target.value })}
                    className="font-semibold text-stone-900 text-sm border-b border-transparent focus:border-amber-500 focus:outline-none"
                    aria-label="Surface label"
                  />
                </div>
                {surfaces.length > 1 && (
                  <button
                    type="button"
                    onClick={() => removeSurface(s.id)}
                    className="p-1.5 text-stone-400 hover:text-red-600 rounded-lg"
                    title="Remove surface"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                <div className="sm:col-span-2 lg:col-span-1">
                  <label className="block text-xs font-medium text-stone-600 mb-1">Tile Product</label>
                  <select
                    value={s.product_id}
                    onChange={(e) => updateSurface(s.id, { product_id: Number(e.target.value) })}
                    className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
                  >
                    {products.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.code} — {p.name} ({p.length_mm}×{p.width_mm}mm)
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-stone-600 mb-1">Surface Type</label>
                  <select
                    value={s.surface_type}
                    onChange={(e) =>
                      updateSurface(s.id, { surface_type: e.target.value as "floor" | "wall" })
                    }
                    className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
                  >
                    <option value="floor">Floor</option>
                    <option value="wall">Wall</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-stone-600 mb-1">Pattern</label>
                  <select
                    value={s.pattern}
                    onChange={(e) => updateSurface(s.id, { pattern: e.target.value as PatternType })}
                    className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white capitalize"
                  >
                    {PATTERNS.map((pt) => {
                      const disabled =
                        isSquare && (pt === "brick" || pt === "herringbone" || pt === "chevron");
                      return (
                        <option key={pt} value={pt} disabled={disabled}>
                          {pt} {disabled ? "(rectangular tiles only)" : ""}
                        </option>
                      );
                    })}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-stone-600 mb-1">Tile Direction</label>
                  <select
                    value={s.orientation}
                    onChange={(e) =>
                      updateSurface(s.id, {
                        orientation: e.target.value as "auto" | "lengthwise" | "rotated",
                      })
                    }
                    className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
                  >
                    <option value="auto">Auto (fewest tiles)</option>
                    <option value="lengthwise">Lengthwise</option>
                    <option value="rotated">Rotated 90°</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-stone-600 mb-1">Layout Origin</label>
                  <select
                    value={s.layout_origin}
                    onChange={(e) =>
                      updateSurface(s.id, { layout_origin: e.target.value as LayoutOriginType })
                    }
                    className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
                  >
                    {LAYOUT_ORIGINS.map((org) => (
                      <option key={org} value={org}>
                        {org}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-stone-600 mb-1">Grout Joint g (mm)</label>
                  <input
                    type="number"
                    min="0"
                    max="50"
                    value={s.joint_mm}
                    onChange={(e) => updateSurface(s.id, { joint_mm: Number(e.target.value) })}
                    className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-stone-600 mb-1">Length L (mm)</label>
                  <input
                    type="number"
                    min="1"
                    max="25000"
                    value={s.length_mm}
                    onChange={(e) => updateSurface(s.id, { length_mm: Number(e.target.value) })}
                    className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-stone-600 mb-1">
                    {s.surface_type === "wall" ? "Tiled Height W (mm)" : "Width W (mm)"}
                  </label>
                  <input
                    type="number"
                    min="1"
                    max="25000"
                    value={s.width_mm}
                    onChange={(e) => updateSurface(s.id, { width_mm: Number(e.target.value) })}
                    className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-stone-600 mb-1">Grout Colour</label>
                  <div className="flex items-center gap-1.5 pt-1">
                    {GROUT_SWATCHES.map((sw) => (
                      <button
                        key={sw.hex}
                        type="button"
                        title={sw.name}
                        onClick={() => updateSurface(s.id, { grout_color: sw.hex })}
                        className={`w-6 h-6 rounded-full border-2 ${
                          s.grout_color.toLowerCase() === sw.hex.toLowerCase()
                            ? "border-amber-600 scale-110"
                            : "border-stone-300"
                        }`}
                        style={{ backgroundColor: sw.hex }}
                      />
                    ))}
                    <input
                      type="color"
                      value={s.grout_color}
                      onChange={(e) => updateSurface(s.id, { grout_color: e.target.value })}
                      className="w-7 h-7 rounded border border-stone-300 cursor-pointer"
                      aria-label="Custom grout color"
                    />
                  </div>
                </div>
              </div>

              {/* Openings */}
              <div className="pt-2 border-t border-stone-100 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-stone-600">
                    Rectangular Openings ({s.openings.length})
                  </span>
                  <button
                    type="button"
                    onClick={() => addOpening(s.id)}
                    className="inline-flex items-center gap-1 text-xs font-medium text-amber-700 hover:underline"
                  >
                    <Plus className="h-3.5 w-3.5" /> Add Opening
                  </button>
                </div>

                {s.openings.map((op, opIdx) => (
                  <div
                    key={opIdx}
                    className="grid grid-cols-2 sm:grid-cols-5 gap-2 bg-stone-50 p-2.5 rounded-xl border border-stone-200 items-end"
                  >
                    <div>
                      <label className="block text-[11px] text-stone-500">Width (mm)</label>
                      <input
                        type="number"
                        min="1"
                        value={op.width_mm}
                        onChange={(e) =>
                          updateOpening(s.id, opIdx, { width_mm: Number(e.target.value) })
                        }
                        className="w-full rounded border border-stone-300 px-2 py-1 text-xs bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] text-stone-500">Height (mm)</label>
                      <input
                        type="number"
                        min="1"
                        value={op.height_mm}
                        onChange={(e) =>
                          updateOpening(s.id, opIdx, { height_mm: Number(e.target.value) })
                        }
                        className="w-full rounded border border-stone-300 px-2 py-1 text-xs bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] text-stone-500">From Left (mm)</label>
                      <input
                        type="number"
                        min="0"
                        value={op.offset_left_mm}
                        onChange={(e) =>
                          updateOpening(s.id, opIdx, { offset_left_mm: Number(e.target.value) })
                        }
                        className="w-full rounded border border-stone-300 px-2 py-1 text-xs bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] text-stone-500">From Floor (mm)</label>
                      <input
                        type="number"
                        min="0"
                        value={op.offset_bottom_mm}
                        onChange={(e) =>
                          updateOpening(s.id, opIdx, { offset_bottom_mm: Number(e.target.value) })
                        }
                        className="w-full rounded border border-stone-300 px-2 py-1 text-xs bg-white"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => removeOpening(s.id, opIdx)}
                      className="text-xs text-red-600 font-medium py-1.5 px-2 rounded hover:bg-red-50"
                    >
                      Remove
                    </button>
                  </div>
                ))}
              </div>

              {calcSurf && (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs bg-stone-50 rounded-xl p-2.5 border border-stone-200">
                  <div>
                    <span className="text-stone-500 block">Pattern / Direction</span>
                    <span className="font-semibold capitalize">
                      {calcSurf.pattern} ({calcSurf.selected_orientation})
                    </span>
                  </div>
                  <div>
                    <span className="text-stone-500 block">Tiles Needed (N)</span>
                    <span className="font-semibold">
                      {calcSurf.tile_count_n} ({calcSurf.full_tiles} full / {calcSurf.cut_tiles} cut)
                    </span>
                  </div>
                  <div>
                    <span className="text-stone-500 block">Lengthwise vs Rotated</span>
                    <span className="font-semibold">
                      {calcSurf.lengthwise_option.tile_count_n} vs {calcSurf.rotated_option.tile_count_n}
                    </span>
                  </div>
                  <div>
                    <span className="text-stone-500 block">Net Area (Wastage {calcSurf.wastage_pct}%)</span>
                    <span className="font-semibold">{Number(calcSurf.net_area_m2).toFixed(2)} m²</span>
                  </div>
                </div>
              )}
            </div>
          );
        })}

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => addSurface("floor")}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-stone-300 bg-white text-xs sm:text-sm font-medium text-stone-800 hover:bg-stone-100"
          >
            <Plus className="h-4 w-4" /> Add Floor
          </button>
          <button
            type="button"
            onClick={() => addSurface("wall")}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-stone-300 bg-white text-xs sm:text-sm font-medium text-stone-800 hover:bg-stone-100"
          >
            <Plus className="h-4 w-4" /> Add Wall
          </button>
        </div>
      </div>

      {/* Options */}
      <div className="bg-white rounded-2xl border border-stone-200 p-4 space-y-3 no-print">
        <h2 className="font-semibold text-stone-900 text-sm">Materials &amp; Services</h2>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={includeAdhesive}
              onChange={(e) => setIncludeAdhesive(e.target.checked)}
              className="rounded text-amber-600"
            />
            Adhesive
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={includeGrout}
              onChange={(e) => setIncludeGrout(e.target.checked)}
              className="rounded text-amber-600"
            />
            Grout
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={includeLabour}
              onChange={(e) => setIncludeLabour(e.target.checked)}
              className="rounded text-amber-600"
            />
            Laying Labour
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={includeTransport}
              onChange={(e) => setIncludeTransport(e.target.checked)}
              className="rounded text-amber-600"
            />
            Transport
          </label>
        </div>
      </div>

      {calcError && (
        <div className="rounded-xl bg-red-50 border border-red-300 p-3.5 text-sm text-red-800">{calcError}</div>
      )}

      {/* Live Preview Summary */}
      {preview && (
        <form onSubmit={handleSaveQuotation} className="bg-white rounded-2xl border border-stone-200 p-4 sm:p-5 space-y-4 no-print">
          <div className="flex items-center justify-between">
            <h2 className="font-bold text-stone-900 text-base">
              Quotation Preview {calculating ? "(updating...)" : ""}
            </h2>
            <span className="text-xl font-bold text-stone-900">
              {formatMoney(currency, preview.grand_total)}
            </span>
          </div>

          <div className="rounded-xl bg-amber-50 border border-amber-200 px-3 py-2 text-xs font-medium text-amber-900">
            {preview.provisional_notice}
          </div>

          {preview.stock_warnings.length > 0 && (
            <div className="rounded-xl bg-red-50 border border-red-300 p-3 space-y-1">
              <div className="flex items-center gap-1.5 text-xs font-bold text-red-800">
                <AlertTriangle className="h-4 w-4" /> Stock Exceeded Warning
              </div>
              {preview.stock_warnings.map((w) => (
                <p key={w.product_id} className="text-xs text-red-800">
                  {w.message}
                </p>
              ))}
            </div>
          )}

          <div className="space-y-2">
            {preview.product_pools.map((pool) => (
              <div
                key={pool.product_id}
                className="text-xs bg-stone-50 border border-stone-200 rounded-xl p-2.5 flex flex-wrap justify-between gap-2"
              >
                <span>
                  <strong>{pool.product_code}</strong>: {pool.total_n} tiles + {pool.wastage_pct}% wastage ={" "}
                  <strong>{pool.required_tiles} tiles</strong> → <strong>{pool.boxes_required} boxes</strong>{" "}
                  ({Number(pool.billed_area_m2).toFixed(2)} m²)
                </span>
                <span className={pool.exceeds_stock ? "text-red-700 font-semibold" : "text-emerald-700"}>
                  Stock: {pool.stock_boxes} boxes
                </span>
              </div>
            ))}
          </div>

          <div className="divide-y divide-stone-100 text-sm">
            {preview.lines.map((line, i) => (
              <div key={i} className="py-2 flex justify-between gap-3">
                <div>
                  <div className="font-medium text-stone-900">{line.description}</div>
                  <div className="text-xs text-stone-500">
                    {Number(line.quantity)} {line.unit} × {formatMoney(currency, line.unit_price)} (Tax{" "}
                    {Number(line.tax_pct)}%)
                  </div>
                </div>
                <div className="font-semibold shrink-0">{formatMoney(currency, line.line_total)}</div>
              </div>
            ))}
          </div>

          <div className="border-t border-stone-200 pt-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Customer Name (optional)</label>
              <input
                type="text"
                value={customerName}
                onChange={(e) => setCustomerName(e.target.value)}
                placeholder="e.g. Asha Patel"
                className="w-full rounded-lg border border-stone-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Phone (optional)</label>
              <input
                type="tel"
                value={customerPhone}
                onChange={(e) => setCustomerPhone(e.target.value)}
                placeholder="e.g. 9876543210"
                className="w-full rounded-lg border border-stone-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="block text-xs font-medium text-stone-600 mb-1">Project Notes (optional)</label>
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="e.g. Ground floor master bedroom"
                className="w-full rounded-lg border border-stone-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting || calculating}
            className="w-full py-3.5 px-4 rounded-xl bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white font-semibold flex items-center justify-center gap-2 transition"
          >
            <FileText className="h-5 w-5" />
            {submitting ? "Generating Quotation..." : "Save Provisional Quotation & Get PDF"}
          </button>
        </form>
      )}
    </div>
  );
}

export default function CalculatorPage() {
  return (
    <Suspense fallback={<div className="py-12 text-center text-sm text-stone-500">Loading calculator...</div>}>
      <CalculatorContent />
    </Suspense>
  );
}
