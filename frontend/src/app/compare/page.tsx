"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { GitCompare } from "lucide-react";
import { SurfaceGridPreview } from "@/components/SurfaceGridPreview";
import { formatMoney, getPublicConfig, listProducts, previewCalculation } from "@/lib/api";
import {
  GROUT_SWATCHES,
  PATTERNS,
  type PatternType,
  type Product,
  type PublicConfig,
  type SurfaceCalculation,
} from "@/lib/types";

function CompareContent() {
  const searchParams = useSearchParams();
  const initialCodesParam = searchParams.get("codes") || "";

  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [allProducts, setAllProducts] = useState<Product[]>([]);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [roomLengthMm, setRoomLengthMm] = useState(4000);
  const [roomWidthMm, setRoomWidthMm] = useState(3000);
  const [pattern, setPattern] = useState<PatternType>("straight");
  const [groutColor, setGroutColor] = useState("#9CA3AF");
  const [previewsByProductId, setPreviewsByProductId] = useState<Record<number, SurfaceCalculation>>({});
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function init() {
      try {
        const [cfg, prods] = await Promise.all([
          getPublicConfig(),
          listProducts({ page_size: 100, sort: "name" }),
        ]);
        setConfig(cfg);
        setAllProducts(prods.items);

        const requestedCodes = initialCodesParam
          .split(",")
          .map((c) => c.trim())
          .filter(Boolean);
        let initial = prods.items
          .filter((p) => requestedCodes.includes(p.code))
          .slice(0, 4)
          .map((p) => p.id);

        if (initial.length < 2 && prods.items.length >= 2) {
          initial = prods.items.slice(0, Math.min(3, prods.items.length)).map((p) => p.id);
        }
        setSelectedIds(initial);
      } finally {
        setLoading(false);
      }
    }
    init();
  }, [initialCodesParam]);

  const loadAppearances = useCallback(async () => {
    if (selectedIds.length < 2 || !config?.rates_configured) return;
    setPreviewError(null);
    const map: Record<number, SurfaceCalculation> = {};
    for (const pid of selectedIds) {
      const prod = allProducts.find((p) => p.id === pid);
      if (!prod) continue;
      const isSquare = prod.length_mm === prod.width_mm;
      const effectivePattern: PatternType =
        isSquare && (pattern === "brick" || pattern === "herringbone" || pattern === "chevron")
          ? "straight"
          : pattern;
      try {
        const res = await previewCalculation({
          surfaces: [
            {
              product_id: pid,
              surface_type: "floor",
              label: `${prod.code} Room`,
              length_mm: roomLengthMm,
              width_mm: roomWidthMm,
              joint_mm: config.default_joint_mm ?? 2,
              pattern: effectivePattern,
              orientation: "auto",
              layout_origin: "bottom-left",
              grout_color: groutColor,
              openings: [],
            },
          ],
          include_adhesive: false,
          include_grout: false,
          include_labour: false,
          include_transport: false,
        });
        if (res.surfaces[0]) map[pid] = res.surfaces[0];
      } catch (e) {
        setPreviewError(e instanceof Error ? e.message : "Failed to render preview");
      }
    }
    setPreviewsByProductId(map);
  }, [selectedIds, allProducts, config, roomLengthMm, roomWidthMm, pattern, groutColor]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadAppearances();
    }, 250);
    return () => clearTimeout(timer);
  }, [loadAppearances]);

  const currency = config?.currency_symbol || "₹";
  const selectedProducts = selectedIds
    .map((id) => allProducts.find((p) => p.id === id))
    .filter((p): p is Product => Boolean(p));

  const toggleProduct = (id: number) => {
    setSelectedIds((prev) => {
      if (prev.includes(id)) {
        if (prev.length <= 2) return prev;
        return prev.filter((x) => x !== id);
      }
      if (prev.length >= 4) return prev;
      return [...prev, id];
    });
  };

  if (loading) {
    return <div className="py-12 text-center text-sm text-stone-500">Loading comparison...</div>;
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-stone-900 flex items-center gap-2">
            <GitCompare className="h-5 w-5 text-amber-600" /> Compare Products (2–4)
          </h1>
          <p className="text-xs sm:text-sm text-stone-500">
            Compare price, size, thickness, finish, specifications, and room appearance side-by-side
          </p>
        </div>
      </div>

      {/* Selector & Room Controls */}
      <div className="bg-white rounded-2xl border border-stone-200 p-4 space-y-3">
        <div>
          <div className="text-xs font-semibold text-stone-700 mb-1.5">
            Select 2–4 Products ({selectedIds.length} selected)
          </div>
          <div className="flex flex-wrap gap-1.5">
            {allProducts.map((p) => {
              const active = selectedIds.includes(p.id);
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => toggleProduct(p.id)}
                  className={`px-2.5 py-1 rounded-full text-xs font-medium border transition ${
                    active
                      ? "bg-amber-600 text-white border-amber-600"
                      : "bg-stone-50 text-stone-700 border-stone-300 hover:bg-stone-100"
                  }`}
                >
                  {p.code} ({p.length_mm}×{p.width_mm})
                </button>
              );
            })}
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-2 border-t border-stone-100 text-xs">
          <div>
            <label className="block text-stone-600 font-medium mb-1">Room Length (mm)</label>
            <input
              type="number"
              min="500"
              max="25000"
              value={roomLengthMm}
              onChange={(e) => setRoomLengthMm(Number(e.target.value))}
              className="w-full rounded-lg border border-stone-300 px-2.5 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-stone-600 font-medium mb-1">Room Width (mm)</label>
            <input
              type="number"
              min="500"
              max="25000"
              value={roomWidthMm}
              onChange={(e) => setRoomWidthMm(Number(e.target.value))}
              className="w-full rounded-lg border border-stone-300 px-2.5 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-stone-600 font-medium mb-1">Pattern</label>
            <select
              value={pattern}
              onChange={(e) => setPattern(e.target.value as PatternType)}
              className="w-full rounded-lg border border-stone-300 px-2.5 py-1.5 text-sm bg-white capitalize"
            >
              {PATTERNS.map((pt) => (
                <option key={pt} value={pt}>
                  {pt}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-stone-600 font-medium mb-1">Grout Colour</label>
            <div className="flex items-center gap-1.5 pt-1">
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
        </div>
      </div>

      {previewError && (
        <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 text-xs text-amber-900">
          {previewError}
        </div>
      )}

      {/* Side-by-side comparison cards (responsive on 375px & desktop) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {selectedProducts.map((p) => {
          const boxArea = ((p.length_mm * p.width_mm * p.tiles_per_box) / 1_000_000).toFixed(2);
          const surfPreview = previewsByProductId[p.id];
          return (
            <div key={p.id} className="bg-white rounded-2xl border border-stone-200 p-4 space-y-3 flex flex-col justify-between">
              <div className="space-y-3">
                <div>
                  <span className="font-mono text-xs text-stone-500">{p.code}</span>
                  <h2 className="font-bold text-stone-900">{p.name}</h2>
                  <p className="text-lg font-bold text-amber-700 mt-1">
                    {formatMoney(currency, p.price_per_m2)}
                    <span className="text-xs font-normal text-stone-500"> /m²</span>
                  </p>
                </div>

                <dl className="text-xs space-y-1.5 border-t border-stone-100 pt-2">
                  <div className="flex justify-between gap-2">
                    <dt className="text-stone-500">Brand</dt>
                    <dd className="font-medium text-right">{p.brand}</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-stone-500">Type</dt>
                    <dd className="font-medium capitalize text-right">{p.tile_type}</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-stone-500">Size</dt>
                    <dd className="font-medium text-right">
                      {p.length_mm} × {p.width_mm} mm
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-stone-500">Thickness</dt>
                    <dd className="font-medium text-right">{p.thickness_mm} mm</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-stone-500">Finish</dt>
                    <dd className="font-medium text-right">{p.finish}</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-stone-500">Box Coverage</dt>
                    <dd className="font-medium text-right">
                      {p.tiles_per_box} tiles ({boxArea} m²)
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-stone-500">Stock</dt>
                    <dd className="font-medium text-right">{p.stock_boxes} boxes</dd>
                  </div>
                </dl>

                {p.description && <p className="text-xs text-stone-600">{p.description}</p>}

                {/* Room Appearance Preview */}
                {surfPreview && (
                  <div className="space-y-1">
                    <div className="text-[11px] font-semibold text-stone-700">
                      Room Appearance ({surfPreview.tile_count_n} tiles: {surfPreview.full_tiles} full /{" "}
                      {surfPreview.cut_tiles} cut)
                    </div>
                    <SurfaceGridPreview surface={surfPreview} compact />
                  </div>
                )}
              </div>

              <Link
                href={`/calculator?productId=${p.id}`}
                className="block w-full text-center py-2 rounded-xl bg-stone-900 text-white text-xs font-semibold hover:bg-stone-800"
              >
                Quote This Tile
              </Link>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default function ComparePage() {
  return (
    <Suspense fallback={<div className="py-12 text-center text-sm text-stone-500">Loading comparison...</div>}>
      <CompareContent />
    </Suspense>
  );
}
