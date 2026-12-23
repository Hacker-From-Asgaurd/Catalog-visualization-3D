"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Filter, GitCompare, PackageCheck, PackageX, Search, SlidersHorizontal, X } from "lucide-react";
import { formatMoney, getFilterFacets, getPublicConfig, listProducts, mediaUrl } from "@/lib/api";
import { TILE_TYPES, type FilterFacets, type Product, type PublicConfig } from "@/lib/types";

export default function CataloguePage() {
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [facets, setFacets] = useState<FilterFacets | null>(null);
  const [products, setProducts] = useState<Product[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [q, setQ] = useState("");
  const [tileType, setTileType] = useState("");
  const [size, setSize] = useState("");
  const [finish, setFinish] = useState("");
  const [brand, setBrand] = useState("");
  const [minPrice, setMinPrice] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [inStockOnly, setInStockOnly] = useState(false);
  const [suitableParking, setSuitableParking] = useState(false);
  const [suitableExterior, setSuitableExterior] = useState(false);
  const [sort, setSort] = useState("newest");
  const [filtersOpen, setFiltersOpen] = useState(false);

  const [compareCodes, setCompareCodes] = useState<string[]>([]);

  const currency = config?.currency_symbol || "₹";

  const loadProducts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listProducts({
        q,
        tile_type: tileType,
        size,
        finish,
        brand,
        min_price: minPrice,
        max_price: maxPrice,
        in_stock: inStockOnly ? true : undefined,
        suitable_parking: suitableParking ? true : undefined,
        suitable_exterior: suitableExterior ? true : undefined,
        sort,
        page_size: 48,
      });
      setProducts(data.items);
      setTotal(data.total);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load products");
    } finally {
      setLoading(false);
    }
  }, [q, tileType, size, finish, brand, minPrice, maxPrice, inStockOnly, suitableParking, suitableExterior, sort]);

  useEffect(() => {
    getPublicConfig().then(setConfig).catch(() => null);
    getFilterFacets().then(setFacets).catch(() => null);
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadProducts();
    }, 200);
    return () => clearTimeout(timer);
  }, [loadProducts]);

  const toggleCompare = (code: string) => {
    setCompareCodes((prev) => {
      if (prev.includes(code)) return prev.filter((c) => c !== code);
      if (prev.length >= 4) return prev;
      return [...prev, code];
    });
  };

  const clearFilters = () => {
    setQ("");
    setTileType("");
    setSize("");
    setFinish("");
    setBrand("");
    setMinPrice("");
    setMaxPrice("");
    setInStockOnly(false);
    setSuitableParking(false);
    setSuitableExterior(false);
    setSort("newest");
  };

  const activeFilterCount = [
    tileType,
    size,
    finish,
    brand,
    minPrice,
    maxPrice,
    inStockOnly ? "1" : "",
    suitableParking ? "1" : "",
    suitableExterior ? "1" : "",
  ].filter(Boolean).length;

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h1 className="text-xl sm:text-2xl font-bold text-stone-900">
              {config?.showroom_name || "Tile Catalogue"}
            </h1>
            <p className="text-xs sm:text-sm text-stone-500">
              Search, filter, compare up to 4 tiles, and preview 2D/3D room layouts
            </p>
          </div>
          <Link
            href="/calculator"
            className="shrink-0 px-3 py-2 rounded-xl bg-amber-600 text-white text-xs sm:text-sm font-semibold hover:bg-amber-700 transition"
          >
            Open Calculator
          </Link>
        </div>

        <div className="flex gap-2">
          <div className="relative flex-1">
            <Search className="h-4 w-4 text-stone-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Search code, name, brand, finish..."
              className="w-full pl-9 pr-3 py-2.5 rounded-xl border border-stone-300 bg-white text-sm focus:outline-none focus:ring-2 focus:ring-amber-500"
            />
          </div>
          <button
            type="button"
            onClick={() => setFiltersOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2.5 rounded-xl border border-stone-300 bg-white text-sm font-medium text-stone-700 hover:bg-stone-100"
          >
            <SlidersHorizontal className="h-4 w-4" />
            <span>Filters</span>
            {activeFilterCount > 0 && (
              <span className="ml-0.5 px-1.5 py-0.5 text-xs rounded-full bg-amber-600 text-white">
                {activeFilterCount}
              </span>
            )}
          </button>
        </div>

        <div className="flex items-center gap-2 overflow-x-auto pb-1 no-scrollbar">
          <button
            type="button"
            onClick={() => setTileType("")}
            className={`shrink-0 px-3 py-1.5 rounded-full text-xs font-medium border transition ${
              tileType === ""
                ? "bg-stone-900 text-white border-stone-900"
                : "bg-white text-stone-700 border-stone-300 hover:bg-stone-100"
            }`}
          >
            All Types
          </button>
          {TILE_TYPES.map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => setTileType(tileType === t ? "" : t)}
              className={`shrink-0 px-3 py-1.5 rounded-full text-xs font-medium border capitalize transition ${
                tileType === t
                  ? "bg-amber-600 text-white border-amber-600"
                  : "bg-white text-stone-700 border-stone-300 hover:bg-stone-100"
              }`}
            >
              {t}
            </button>
          ))}
        </div>
      </div>

      {filtersOpen && (
        <div className="bg-white rounded-2xl border border-stone-200 p-4 space-y-3 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-sm font-semibold text-stone-800 flex items-center gap-1.5">
              <Filter className="h-4 w-4" /> Refine Catalogue
            </span>
            <button
              type="button"
              onClick={clearFilters}
              className="text-xs text-amber-700 font-medium hover:underline flex items-center gap-1"
            >
              <X className="h-3.5 w-3.5" /> Reset all
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Size (mm)</label>
              <select
                value={size}
                onChange={(e) => setSize(e.target.value)}
                className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
              >
                <option value="">All sizes</option>
                {facets?.sizes.map((s) => (
                  <option key={s} value={s}>
                    {s} mm
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Finish</label>
              <select
                value={finish}
                onChange={(e) => setFinish(e.target.value)}
                className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
              >
                <option value="">All finishes</option>
                {facets?.finishes.map((f) => (
                  <option key={f} value={f}>
                    {f}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Brand</label>
              <select
                value={brand}
                onChange={(e) => setBrand(e.target.value)}
                className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
              >
                <option value="">All brands</option>
                {facets?.brands.map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Min Price ({currency}/m²)</label>
              <input
                type="number"
                min="0"
                value={minPrice}
                onChange={(e) => setMinPrice(e.target.value)}
                placeholder="e.g. 400"
                className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Max Price ({currency}/m²)</label>
              <input
                type="number"
                min="0"
                value={maxPrice}
                onChange={(e) => setMaxPrice(e.target.value)}
                placeholder="e.g. 1500"
                className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Sort By</label>
              <select
                value={sort}
                onChange={(e) => setSort(e.target.value)}
                className="w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm bg-white"
              >
                <option value="newest">Newest</option>
                <option value="price_asc">Price: Low to High</option>
                <option value="price_desc">Price: High to Low</option>
                <option value="name">Name (A-Z)</option>
              </select>
            </div>
          </div>

          <div className="flex flex-wrap gap-4 pt-1">
            <label className="inline-flex items-center gap-2 text-sm text-stone-700 cursor-pointer">
              <input
                type="checkbox"
                checked={inStockOnly}
                onChange={(e) => setInStockOnly(e.target.checked)}
                className="rounded border-stone-300 text-amber-600 focus:ring-amber-500"
              />
              In stock only
            </label>
            <label className="inline-flex items-center gap-2 text-sm text-stone-700 cursor-pointer">
              <input
                type="checkbox"
                checked={suitableParking}
                onChange={(e) => setSuitableParking(e.target.checked)}
                className="rounded border-stone-300 text-amber-600 focus:ring-amber-500"
              />
              Suitable for Parking
            </label>
            <label className="inline-flex items-center gap-2 text-sm text-stone-700 cursor-pointer">
              <input
                type="checkbox"
                checked={suitableExterior}
                onChange={(e) => setSuitableExterior(e.target.checked)}
                className="rounded border-stone-300 text-amber-600 focus:ring-amber-500"
              />
              Suitable for Exterior Elevation
            </label>
          </div>
        </div>
      )}

      {/* Compare Bar */}
      {compareCodes.length > 0 && (
        <div className="bg-stone-900 text-white rounded-2xl p-3 flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs sm:text-sm">
            <span className="font-semibold">{compareCodes.length}/4 selected to compare:</span>{" "}
            <span className="text-stone-300">{compareCodes.join(", ")}</span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setCompareCodes([])}
              className="text-xs text-stone-300 hover:text-white px-2 py-1"
            >
              Clear
            </button>
            {compareCodes.length >= 2 ? (
              <Link
                href={`/compare?codes=${encodeURIComponent(compareCodes.join(","))}`}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-amber-500 text-stone-950 text-xs font-bold hover:bg-amber-400"
              >
                <GitCompare className="h-3.5 w-3.5" /> Compare ({compareCodes.length})
              </Link>
            ) : (
              <span className="text-[11px] text-amber-300">Select at least 2 products</span>
            )}
          </div>
        </div>
      )}

      <div className="flex items-center justify-between text-xs text-stone-500">
        <span>{loading ? "Loading tiles..." : `${total} tile${total === 1 ? "" : "s"} found`}</span>
      </div>

      {error && (
        <div className="rounded-xl bg-red-50 border border-red-200 p-3 text-sm text-red-700">{error}</div>
      )}

      {!loading && products.length === 0 ? (
        <div className="bg-white rounded-2xl border border-stone-200 p-8 text-center space-y-2">
          <p className="text-stone-700 font-medium">No tiles match your filters.</p>
          <p className="text-xs text-stone-500">
            Try clearing filters, or sign in to Admin to add products.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {products.map((product) => {
            const primaryImg = product.images.find((i) => i.is_primary) || product.images[0];
            const isSelected = compareCodes.includes(product.code);
            return (
              <div
                key={product.id}
                className="group bg-white rounded-2xl border border-stone-200 overflow-hidden hover:border-amber-400 hover:shadow-sm transition flex flex-col"
              >
                <Link href={`/products/${encodeURIComponent(product.code)}`} className="block">
                  <div className="aspect-[4/3] bg-stone-100 relative overflow-hidden">
                    {primaryImg ? (
                      <img
                        src={mediaUrl(primaryImg.url)}
                        alt={primaryImg.alt_text || product.name}
                        className="w-full h-full object-cover group-hover:scale-105 transition duration-300"
                      />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center text-stone-400 text-xs">
                        No image
                      </div>
                    )}
                    <span className="absolute top-2.5 left-2.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-white/90 text-stone-800 capitalize shadow-xs">
                      {product.tile_type}
                    </span>
                    <span
                      className={`absolute top-2.5 right-2.5 inline-flex items-center gap-1 px-2 py-1 rounded-full text-[11px] font-medium ${
                        product.stock_boxes > 0
                          ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                          : "bg-red-50 text-red-700 border border-red-200"
                      }`}
                    >
                      {product.stock_boxes > 0 ? (
                        <>
                          <PackageCheck className="h-3 w-3" /> {product.stock_boxes} boxes
                        </>
                      ) : (
                        <>
                          <PackageX className="h-3 w-3" /> Out of stock
                        </>
                      )}
                    </span>
                  </div>
                </Link>

                <div className="p-4 flex-1 flex flex-col justify-between gap-2">
                  <Link href={`/products/${encodeURIComponent(product.code)}`} className="block">
                    <div className="flex items-center justify-between gap-2 text-xs text-stone-500">
                      <span className="font-mono">{product.code}</span>
                      <span>{product.brand}</span>
                    </div>
                    <h2 className="font-semibold text-stone-900 mt-0.5 line-clamp-1">{product.name}</h2>
                    <p className="text-xs text-stone-600 mt-1">
                      {product.length_mm} × {product.width_mm} mm • {product.finish} • {product.thickness_mm} mm thick
                    </p>
                  </Link>

                  <div className="pt-2 border-t border-stone-100 flex items-center justify-between gap-2">
                    <div>
                      <span className="text-lg font-bold text-stone-900">
                        {formatMoney(currency, product.price_per_m2)}
                        <span className="text-xs font-normal text-stone-500"> /m²</span>
                      </span>
                      <div className="text-[11px] text-amber-700 font-medium">
                        {product.tiles_per_box} tiles/box
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => toggleCompare(product.code)}
                      disabled={!isSelected && compareCodes.length >= 4}
                      className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition ${
                        isSelected
                          ? "bg-amber-600 text-white border-amber-600"
                          : "bg-white text-stone-700 border-stone-300 hover:bg-stone-50 disabled:opacity-40"
                      }`}
                    >
                      <GitCompare className="h-3.5 w-3.5" />
                      {isSelected ? "Comparing" : "Compare"}
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
