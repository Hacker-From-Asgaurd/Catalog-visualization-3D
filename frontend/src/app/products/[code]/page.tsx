"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Calculator, Camera, PackageCheck, PackageX } from "lucide-react";
import { formatMoney, getProduct, getPublicConfig, mediaUrl } from "@/lib/api";
import type { Product, PublicConfig } from "@/lib/types";

export default function ProductDetailPage() {
  const params = useParams<{ code: string }>();
  const code = decodeURIComponent(params.code);

  const [product, setProduct] = useState<Product | null>(null);
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [activeImageIdx, setActiveImageIdx] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getPublicConfig().then(setConfig).catch(() => null);
    setLoading(true);
    getProduct(code)
      .then((p) => {
        setProduct(p);
        setActiveImageIdx(0);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Product not found"))
      .finally(() => setLoading(false));
  }, [code]);

  const currency = config?.currency_symbol || "₹";

  if (loading) {
    return <div className="py-12 text-center text-sm text-stone-500">Loading product...</div>;
  }

  if (error || !product) {
    return (
      <div className="bg-white rounded-2xl border border-stone-200 p-6 text-center space-y-3">
        <p className="text-red-700 font-medium">{error || "Product not found"}</p>
        <Link href="/" className="inline-flex items-center gap-1.5 text-sm text-amber-700 font-medium">
          <ArrowLeft className="h-4 w-4" /> Back to catalogue
        </Link>
      </div>
    );
  }

  const activeImg = product.images[activeImageIdx] || product.images[0];
  const boxAreaM2 = ((product.length_mm * product.width_mm * product.tiles_per_box) / 1_000_000).toFixed(2);

  return (
    <div className="space-y-4">
      <Link href="/" className="inline-flex items-center gap-1.5 text-sm text-stone-600 hover:text-stone-900">
        <ArrowLeft className="h-4 w-4" /> Back to Catalogue
      </Link>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6 bg-white rounded-2xl border border-stone-200 p-4 sm:p-6">
        {/* Image gallery */}
        <div className="space-y-3">
          <div className="aspect-[4/3] rounded-xl bg-stone-100 overflow-hidden border border-stone-200">
            {activeImg ? (
              <img
                src={mediaUrl(activeImg.url)}
                alt={activeImg.alt_text || product.name}
                className="w-full h-full object-cover"
              />
            ) : (
              <div className="w-full h-full flex items-center justify-center text-stone-400 text-sm">
                No product image
              </div>
            )}
          </div>
          {product.images.length > 1 && (
            <div className="flex gap-2 overflow-x-auto pb-1">
              {product.images.map((img, idx) => (
                <button
                  key={img.id}
                  type="button"
                  onClick={() => setActiveImageIdx(idx)}
                  className={`w-16 h-16 rounded-lg overflow-hidden border-2 shrink-0 ${
                    idx === activeImageIdx ? "border-amber-600" : "border-stone-200"
                  }`}
                >
                  <img src={mediaUrl(img.url)} alt="" className="w-full h-full object-cover" />
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Details & CTA */}
        <div className="flex flex-col justify-between gap-5">
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-50 text-amber-800 capitalize">
                {product.tile_type}
              </span>
              {product.suitable_parking && (
                <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-stone-100 text-stone-800">
                  Parking Suitable
                </span>
              )}
              {product.suitable_exterior && (
                <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-stone-100 text-stone-800">
                  Exterior Elevation Suitable
                </span>
              )}
              <span className="font-mono text-xs text-stone-500">{product.code}</span>
            </div>

            <div>
              <p className="text-sm text-stone-500">{product.brand}</p>
              <h1 className="text-2xl font-bold text-stone-900">{product.name}</h1>
            </div>

            <div className="flex items-baseline gap-3">
              <span className="text-3xl font-bold text-stone-900">
                {formatMoney(currency, product.price_per_m2)}
              </span>
              <span className="text-sm text-stone-500">per m² (excl. tax)</span>
            </div>

            <div
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium ${
                product.stock_boxes > 0
                  ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                  : "bg-red-50 text-red-700 border border-red-200"
              }`}
            >
              {product.stock_boxes > 0 ? (
                <>
                  <PackageCheck className="h-4 w-4" /> In stock: {product.stock_boxes} boxes available
                </>
              ) : (
                <>
                  <PackageX className="h-4 w-4" /> Currently out of stock (provisional quote allowed)
                </>
              )}
            </div>

            {product.description && <p className="text-sm text-stone-600 leading-relaxed">{product.description}</p>}

            <div className="border-t border-stone-200 pt-3">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-stone-500 mb-2">
                Specifications
              </h2>
              <dl className="grid grid-cols-2 gap-y-2 gap-x-4 text-sm">
                <dt className="text-stone-500">Product Code</dt>
                <dd className="font-mono font-medium text-stone-900">{product.code}</dd>

                <dt className="text-stone-500">Actual Dimensions</dt>
                <dd className="font-medium text-stone-900">
                  {product.length_mm} × {product.width_mm} mm
                </dd>

                <dt className="text-stone-500">Thickness</dt>
                <dd className="font-medium text-stone-900">{product.thickness_mm} mm</dd>

                <dt className="text-stone-500">Finish</dt>
                <dd className="font-medium text-stone-900">{product.finish}</dd>

                <dt className="text-stone-500">Tiles per Box</dt>
                <dd className="font-medium text-stone-900">
                  {product.tiles_per_box} tiles ({boxAreaM2} m²/box)
                </dd>

                <dt className="text-stone-500">Stock</dt>
                <dd className="font-medium text-stone-900">{product.stock_boxes} boxes</dd>
              </dl>
            </div>
          </div>

          <div className="space-y-2">
            <Link
              href={`/calculator?productId=${product.id}`}
              className="w-full py-3.5 px-4 rounded-xl bg-amber-600 hover:bg-amber-700 text-white font-semibold text-center flex items-center justify-center gap-2 shadow-xs transition"
            >
              <Calculator className="h-5 w-5" />
              Calculate &amp; Quote This Tile
            </Link>
            <Link
              href={`/visualizer?productId=${product.id}`}
              className="w-full py-3 px-4 rounded-xl border border-stone-300 bg-white hover:bg-stone-50 text-stone-800 font-semibold text-sm text-center flex items-center justify-center gap-2 transition"
            >
              <Camera className="h-4 w-4" />
              Visualize in Room Photo
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
