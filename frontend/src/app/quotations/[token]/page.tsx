"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { AlertTriangle, CheckCircle2, Download, MessageCircle } from "lucide-react";
import { formatMoney, getQuotationByToken, quotationPdfUrl } from "@/lib/api";
import type { QuotationPublic } from "@/lib/types";

export default function PublicQuotationPage() {
  const params = useParams<{ token: string }>();
  const token = decodeURIComponent(params.token);

  const [quote, setQuote] = useState<QuotationPublic | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    getQuotationByToken(token)
      .then(setQuote)
      .catch((e) => setError(e instanceof Error ? e.message : "Quotation not found"))
      .finally(() => setLoading(false));
  }, [token]);

  if (loading) {
    return <div className="py-12 text-center text-sm text-stone-500">Loading quotation...</div>;
  }

  if (error || !quote) {
    return (
      <div className="bg-white rounded-2xl border border-stone-200 p-6 text-center space-y-3">
        <p className="text-red-700 font-medium">{error || "Quotation not found"}</p>
        <Link href="/" className="text-sm text-amber-700 font-medium hover:underline">
          Return to Catalogue
        </Link>
      </div>
    );
  }

  const c = quote.currency_symbol;

  return (
    <div className="max-w-3xl mx-auto space-y-4">
      {/* Action Header */}
      <div className="bg-white rounded-2xl border border-stone-200 p-4 sm:p-6 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div>
            <div className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-700 bg-emerald-50 px-2.5 py-1 rounded-full mb-1">
              <CheckCircle2 className="h-3.5 w-3.5" /> Quotation Saved
            </div>
            <h1 className="text-xl sm:text-2xl font-bold text-stone-900">{quote.quote_number}</h1>
            <p className="text-xs text-stone-500">
              {quote.showroom_name} • {new Date(quote.created_at).toLocaleString()}
            </p>
          </div>
          <div className="text-left sm:text-right">
            <div className="text-xs text-stone-500">Grand Total</div>
            <div className="text-2xl font-bold text-stone-900">{formatMoney(c, quote.grand_total)}</div>
          </div>
        </div>

        {/* Provisional Disclaimer */}
        <div className="rounded-xl bg-amber-50 border border-amber-300 px-3.5 py-2.5 text-xs sm:text-sm font-medium text-amber-900">
          {quote.provisional_notice}
        </div>

        {/* Stock Warnings */}
        {quote.stock_warnings.length > 0 && (
          <div className="rounded-xl bg-red-50 border border-red-300 p-3.5 space-y-1">
            <div className="flex items-center gap-1.5 text-xs font-bold text-red-800 uppercase">
              <AlertTriangle className="h-4 w-4" /> Stock Warning
            </div>
            {quote.stock_warnings.map((w) => (
              <p key={w.product_id} className="text-xs sm:text-sm text-red-800">
                {w.message}
              </p>
            ))}
          </div>
        )}

        {/* Primary Mobile-Friendly Actions */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
          <a
            href={quotationPdfUrl(quote.public_token)}
            target="_blank"
            rel="noopener noreferrer"
            download={`${quote.quote_number}.pdf`}
            className="py-3 px-4 rounded-xl bg-stone-900 hover:bg-stone-800 text-white font-semibold text-sm flex items-center justify-center gap-2 transition"
          >
            <Download className="h-4 w-4" />
            Download PDF Quotation
          </a>
          <a
            href={quote.whatsapp_url}
            target="_blank"
            rel="noopener noreferrer"
            className="py-3 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-sm flex items-center justify-center gap-2 transition"
          >
            <MessageCircle className="h-4 w-4" />
            Send on WhatsApp
          </a>
        </div>
      </div>

      {/* Customer Info */}
      {(quote.customer_name || quote.customer_phone || quote.notes) && (
        <div className="bg-white rounded-2xl border border-stone-200 p-4 text-sm space-y-1">
          {quote.customer_name && (
            <div>
              <span className="text-stone-500">Customer:</span>{" "}
              <span className="font-medium">{quote.customer_name}</span>
            </div>
          )}
          {quote.customer_phone && (
            <div>
              <span className="text-stone-500">Phone:</span>{" "}
              <span className="font-medium">{quote.customer_phone}</span>
            </div>
          )}
          {quote.notes && (
            <div>
              <span className="text-stone-500">Notes:</span> <span>{quote.notes}</span>
            </div>
          )}
        </div>
      )}

      {/* Room Subtotals */}
      {quote.rooms && quote.rooms.length > 0 && (
        <div className="bg-white rounded-2xl border border-stone-200 p-4 sm:p-5 space-y-3">
          <h2 className="font-semibold text-stone-900 text-sm sm:text-base">Room Subtotals</h2>
          <div className="divide-y divide-stone-100">
            {quote.rooms.map((rm) => (
              <div key={rm.id} className="py-2.5 flex items-center justify-between gap-2 text-xs sm:text-sm">
                <div>
                  <span className="font-medium text-stone-900">{rm.name}</span>{" "}
                  <span className="text-stone-500 capitalize">({rm.room_type.replace("_", " ")})</span>
                  {rm.tile_share_total != null && rm.labour_total != null && (
                    <div className="text-xs text-stone-500">
                      Tiles share: {formatMoney(c, rm.tile_share_total)} • Labour:{" "}
                      {formatMoney(c, rm.labour_total)}
                    </div>
                  )}
                </div>
                <span className="font-bold text-stone-900">{formatMoney(c, rm.subtotal_amount)}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Surfaces Breakdown */}
      <div className="bg-white rounded-2xl border border-stone-200 p-4 sm:p-5 space-y-3">
        <h2 className="font-semibold text-stone-900 text-sm sm:text-base">Surfaces Breakdown</h2>
        <div className="divide-y divide-stone-100">
          {quote.surfaces.map((s) => (
            <div key={s.id} className="py-2.5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1 text-xs sm:text-sm">
              <div>
                <span className="font-medium text-stone-900">{s.label}</span>{" "}
                <span className="text-stone-500 capitalize">({s.surface_type})</span>
                <div className="text-xs text-stone-500">
                  {s.length_mm} × {s.width_mm} mm • {s.pattern || "straight"} • {s.direction || s.orientation} (
                  {s.orientation}) • origin: {s.layout_origin || "bottom-left"} • Joint {s.joint_mm} mm
                  {s.openings.length > 0 ? ` • ${s.openings.length} opening(s)` : ""}
                </div>
              </div>
              <div className="sm:text-right">
                <div className="font-semibold text-stone-900">
                  {s.tile_count_n} tiles ({s.full_tiles} full, {s.cut_tiles} cut)
                </div>
                <div className="text-xs text-stone-500">Net area: {Number(s.net_area_m2).toFixed(2)} m²</div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Itemized Quotation */}
      <div className="bg-white rounded-2xl border border-stone-200 p-4 sm:p-5 space-y-3">
        <h2 className="font-semibold text-stone-900 text-sm sm:text-base">Itemized Breakdown</h2>
        <div className="divide-y divide-stone-100">
            {quote.lines.map((line, idx) => (
            <div key={idx} className="py-3 flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2 text-sm">
              <div className="space-y-0.5 flex-1">
                <div className="font-medium text-stone-900">
                  {line.description}
                  {line.is_project_level ? (
                    <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded bg-stone-200 text-stone-700 uppercase">
                      Project
                    </span>
                  ) : null}
                </div>
                <div className="text-xs text-stone-500">
                  Qty: {Number(line.quantity)} {line.unit} × {formatMoney(c, line.unit_price)} • Tax:{" "}
                  {Number(line.tax_pct)}%
                </div>
              </div>
              <div className="font-bold text-stone-900 shrink-0">{formatMoney(c, line.line_total)}</div>
            </div>
          ))}
        </div>

        <div className="border-t border-stone-200 pt-3 space-y-1.5 text-sm">
          <div className="flex justify-between text-stone-600">
            <span>Subtotal (before tax)</span>
            <span>{formatMoney(c, quote.subtotal_before_tax)}</span>
          </div>
          <div className="flex justify-between text-stone-600">
            <span>Discount</span>
            <span>{formatMoney(c, quote.total_discount)}</span>
          </div>
          <div className="flex justify-between text-stone-600">
            <span>Total Tax</span>
            <span>{formatMoney(c, quote.total_tax)}</span>
          </div>
          <div className="flex justify-between text-base font-bold text-stone-900 pt-1.5 border-t border-stone-200">
            <span>Grand Total</span>
            <span>{formatMoney(c, quote.grand_total)}</span>
          </div>
        </div>
      </div>
    </div>
  );
}
