"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Download, ExternalLink, LogOut, Plus, Upload } from "lucide-react";
import {
  adminCreateProduct,
  adminDeactivateProduct,
  adminGetSettings,
  adminImportCsv,
  adminListProducts,
  adminListQuotations,
  adminLogin,
  adminSaveSettings,
  adminUpdateProduct,
  adminUploadProductImage,
  formatMoney,
} from "@/lib/api";
import {
  TILE_TYPES,
  type AdminSettings,
  type Product,
  type QuotationAdminSummary,
} from "@/lib/types";

const DEFAULT_SETTINGS_FORM: AdminSettings = {
  showroom_name: "Tile Showroom",
  currency_symbol: "₹",
  quote_prefix: "QT",
  wastage_pct: "5.00",
  wastage_diagonal_pct: null,
  wastage_brick_pct: null,
  wastage_herringbone_pct: null,
  wastage_chevron_pct: null,
  wastage_skirting_pct: null,
  cutting_kerf_mm: null,
  default_joint_mm: 2,
  adhesive_kg_per_m2: "4.500",
  adhesive_pack_kg: "20.00",
  adhesive_price_per_pack: "420.00",
  grout_depth_mm: 8,
  grout_density_kg_dm3: "1.600",
  grout_pack_kg: "1.00",
  grout_price_per_pack: "120.00",
  labour_rate_per_m2: "300.00",
  skirting_labour_rate_per_m: null,
  staircase_labour_rate_per_m2: null,
  transport_flat_rate: "1200.00",
  tile_tax_pct: "18.00",
  adhesive_tax_pct: "18.00",
  grout_tax_pct: "18.00",
  labour_tax_pct: "18.00",
  transport_tax_pct: "18.00",
};

export default function AdminPage() {
  const [token, setToken] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  const [tab, setTab] = useState<"products" | "settings" | "quotations">("products");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [products, setProducts] = useState<Product[]>([]);
  const [settingsForm, setSettingsForm] = useState<AdminSettings>(DEFAULT_SETTINGS_FORM);
  const [quotations, setQuotations] = useState<QuotationAdminSummary[]>([]);
  const [quoteSearch, setQuoteSearch] = useState("");

  // New / Edit Product form
  const [editingId, setEditingId] = useState<number | null>(null);
  const [prodForm, setProdForm] = useState({
    code: "",
    name: "",
    brand: "",
    tile_type: "vitrified",
    length_mm: 600,
    width_mm: 600,
    thickness_mm: "9.0",
    finish: "Glossy",
    tiles_per_box: 4,
    price_per_m2: "750.00",
    stock_boxes: 20,
    colour_hex: "#E7E2D8",
    suitable_parking: false,
    suitable_exterior: false,
    description: "",
  });

  useEffect(() => {
    const saved = typeof window !== "undefined" ? sessionStorage.getItem("admin_jwt") : null;
    if (saved) setToken(saved);
  }, []);

  const loadAll = useCallback(
    async (tok: string) => {
      try {
        const [prods, quotes] = await Promise.all([
          adminListProducts(tok),
          adminListQuotations(tok, quoteSearch),
        ]);
        setProducts(prods.items);
        setQuotations(quotes);
        try {
          const s = await adminGetSettings(tok);
          setSettingsForm(s);
        } catch {
          // Not configured yet
        }
      } catch (e) {
        setErrorMsg(e instanceof Error ? e.message : "Failed to load admin data");
      }
    },
    [quoteSearch]
  );

  useEffect(() => {
    if (token) loadAll(token);
  }, [token, loadAll]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    try {
      const res = await adminLogin(email, password);
      sessionStorage.setItem("admin_jwt", res.access_token);
      setToken(res.access_token);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Login failed");
    }
  };

  const handleLogout = () => {
    sessionStorage.removeItem("admin_jwt");
    setToken(null);
  };

  const handleSaveProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      if (editingId) {
        await adminUpdateProduct(token, editingId, prodForm);
        setStatusMsg("Product updated.");
      } else {
        await adminCreateProduct(token, prodForm);
        setStatusMsg("Product created.");
      }
      setEditingId(null);
      setProdForm({
        code: "",
        name: "",
        brand: "",
        tile_type: "vitrified",
        length_mm: 600,
        width_mm: 600,
        thickness_mm: "9.0",
        finish: "Glossy",
        tiles_per_box: 4,
        price_per_m2: "750.00",
        stock_boxes: 20,
        colour_hex: "#E7E2D8",
        suitable_parking: false,
        suitable_exterior: false,
        description: "",
      });
      await loadAll(token);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save product");
    }
  };

  const handleImageUpload = async (productId: number, file: File | undefined) => {
    if (!token || !file) return;
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await adminUploadProductImage(token, productId, file);
      setStatusMsg("Image uploaded.");
      await loadAll(token);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Image upload failed");
    }
  };

  const handleCsvUpload = async (file: File | undefined) => {
    if (!token || !file) return;
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await adminImportCsv(token, file);
      setStatusMsg(
        `CSV imported: ${res.created} created, ${res.updated} updated, ${res.errors.length} errors.`
      );
      if (res.errors.length > 0) {
        setErrorMsg(res.errors.map((x) => `Row ${x.row} (${x.code || "-"}): ${x.error}`).join("; "));
      }
      await loadAll(token);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "CSV import failed");
    }
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const saved = await adminSaveSettings(token, settingsForm);
      setSettingsForm(saved);
      setStatusMsg("Showroom rates & tax settings saved.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save settings");
    }
  };

  if (!token) {
    return (
      <div className="max-w-md mx-auto bg-white rounded-2xl border border-stone-200 p-6 space-y-4 mt-4">
        <h1 className="text-xl font-bold text-stone-900">Admin Sign In</h1>
        {authError && (
          <div className="rounded-lg bg-red-50 border border-red-200 p-2.5 text-xs text-red-700">
            {authError}
          </div>
        )}
        <form onSubmit={handleLogin} className="space-y-3">
          <div>
            <label className="block text-xs font-medium text-stone-600 mb-1">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-lg border border-stone-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-stone-600 mb-1">Password</label>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-stone-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            className="w-full py-2.5 rounded-xl bg-stone-900 text-white text-sm font-semibold hover:bg-stone-800"
          >
            Sign In
          </button>
        </form>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl sm:text-2xl font-bold text-stone-900">Showroom Admin</h1>
        <button
          type="button"
          onClick={handleLogout}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-stone-600 hover:text-stone-900 px-3 py-1.5 rounded-lg border border-stone-300 bg-white"
        >
          <LogOut className="h-3.5 w-3.5" /> Sign Out
        </button>
      </div>

      {/* Tabs */}
      <div className="flex gap-2 border-b border-stone-200 pb-2">
        {(["products", "settings", "quotations"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={`px-3.5 py-1.5 rounded-lg text-sm font-medium capitalize ${
              tab === t ? "bg-amber-600 text-white" : "bg-white text-stone-700 border border-stone-200"
            }`}
          >
            {t}
          </button>
        ))}
      </div>

      {statusMsg && (
        <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-3 text-xs sm:text-sm text-emerald-800">
          {statusMsg}
        </div>
      )}
      {errorMsg && (
        <div className="rounded-xl bg-red-50 border border-red-200 p-3 text-xs sm:text-sm text-red-800">
          {errorMsg}
        </div>
      )}

      {tab === "products" && (
        <div className="space-y-4">
          {/* CSV Import */}
          <div className="bg-white rounded-2xl border border-stone-200 p-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-semibold text-sm text-stone-900">Bulk CSV Import</h2>
              <p className="text-xs text-stone-500">Upsert products by code (JPEG/PNG/WebP images uploaded per product below).</p>
            </div>
            <label className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-stone-900 text-white text-xs font-semibold cursor-pointer hover:bg-stone-800">
              <Upload className="h-3.5 w-3.5" /> Import CSV
              <input
                type="file"
                accept=".csv,text/csv"
                className="hidden"
                onChange={(e) => handleCsvUpload(e.target.files?.[0])}
              />
            </label>
          </div>

          {/* Product Form */}
          <form onSubmit={handleSaveProduct} className="bg-white rounded-2xl border border-stone-200 p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="font-semibold text-sm text-stone-900 flex items-center gap-1.5">
                <Plus className="h-4 w-4" /> {editingId ? "Edit Product" : "Add Product"}
              </h2>
              {editingId && (
                <button
                  type="button"
                  onClick={() => setEditingId(null)}
                  className="text-xs text-stone-500 hover:underline"
                >
                  Cancel edit
                </button>
              )}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-sm">
              <input
                required
                placeholder="Code (e.g. SMP-001)"
                value={prodForm.code}
                onChange={(e) => setProdForm({ ...prodForm, code: e.target.value })}
                className="rounded-lg border border-stone-300 px-2.5 py-2"
              />
              <input
                required
                placeholder="Name"
                value={prodForm.name}
                onChange={(e) => setProdForm({ ...prodForm, name: e.target.value })}
                className="rounded-lg border border-stone-300 px-2.5 py-2"
              />
              <input
                required
                placeholder="Brand"
                value={prodForm.brand}
                onChange={(e) => setProdForm({ ...prodForm, brand: e.target.value })}
                className="rounded-lg border border-stone-300 px-2.5 py-2"
              />
              <select
                value={prodForm.tile_type}
                onChange={(e) => setProdForm({ ...prodForm, tile_type: e.target.value })}
                className="rounded-lg border border-stone-300 px-2.5 py-2 bg-white"
              >
                {TILE_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
              <input
                required
                placeholder="Finish"
                value={prodForm.finish}
                onChange={(e) => setProdForm({ ...prodForm, finish: e.target.value })}
                className="rounded-lg border border-stone-300 px-2.5 py-2"
              />
              <input
                required
                type="number"
                placeholder="Length (mm)"
                value={prodForm.length_mm}
                onChange={(e) => setProdForm({ ...prodForm, length_mm: Number(e.target.value) })}
                className="rounded-lg border border-stone-300 px-2.5 py-2"
              />
              <input
                required
                type="number"
                placeholder="Width (mm)"
                value={prodForm.width_mm}
                onChange={(e) => setProdForm({ ...prodForm, width_mm: Number(e.target.value) })}
                className="rounded-lg border border-stone-300 px-2.5 py-2"
              />
              <input
                required
                type="number"
                step="0.1"
                placeholder="Thickness (mm)"
                value={prodForm.thickness_mm}
                onChange={(e) => setProdForm({ ...prodForm, thickness_mm: e.target.value })}
                className="rounded-lg border border-stone-300 px-2.5 py-2"
              />
              <input
                required
                type="number"
                placeholder="Tiles / box"
                value={prodForm.tiles_per_box}
                onChange={(e) => setProdForm({ ...prodForm, tiles_per_box: Number(e.target.value) })}
                className="rounded-lg border border-stone-300 px-2.5 py-2"
              />
              <input
                required
                type="number"
                step="0.01"
                placeholder="Price / m²"
                value={prodForm.price_per_m2}
                onChange={(e) => setProdForm({ ...prodForm, price_per_m2: e.target.value })}
                className="rounded-lg border border-stone-300 px-2.5 py-2"
              />
              <input
                required
                type="number"
                placeholder="Stock (boxes)"
                value={prodForm.stock_boxes}
                onChange={(e) => setProdForm({ ...prodForm, stock_boxes: Number(e.target.value) })}
                className="rounded-lg border border-stone-300 px-2.5 py-2"
              />
              <div className="flex items-center gap-2 rounded-lg border border-stone-300 px-2.5 py-1.5">
                <span className="text-xs text-stone-500">Preview Colour</span>
                <input
                  type="color"
                  value={prodForm.colour_hex || "#E7E2D8"}
                  onChange={(e) => setProdForm({ ...prodForm, colour_hex: e.target.value })}
                  className="h-6 w-10 cursor-pointer"
                />
              </div>
              <label className="flex items-center gap-2 rounded-lg border border-stone-300 px-2.5 py-2 text-xs text-stone-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={prodForm.suitable_parking}
                  onChange={(e) => setProdForm({ ...prodForm, suitable_parking: e.target.checked })}
                />
                Suitable for Parking
              </label>
              <label className="flex items-center gap-2 rounded-lg border border-stone-300 px-2.5 py-2 text-xs text-stone-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={prodForm.suitable_exterior}
                  onChange={(e) => setProdForm({ ...prodForm, suitable_exterior: e.target.checked })}
                />
                Suitable for Exterior Elevation
              </label>
            </div>
            <button
              type="submit"
              className="px-4 py-2 rounded-xl bg-amber-600 text-white text-sm font-semibold hover:bg-amber-700"
            >
              {editingId ? "Update Product" : "Create Product"}
            </button>
          </form>

          {/* Product List */}
          <div className="bg-white rounded-2xl border border-stone-200 divide-y divide-stone-100">
            {products.map((p) => (
              <div key={p.id} className="p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-sm">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs text-stone-500">{p.code}</span>
                    <span className="font-semibold text-stone-900">{p.name}</span>
                    {!p.is_active && (
                      <span className="px-2 py-0.5 text-[11px] rounded-full bg-stone-200 text-stone-600">
                        Inactive
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-stone-500">
                    {p.tile_type} • {p.length_mm}×{p.width_mm}×{p.thickness_mm}mm • {p.stock_boxes} boxes •{" "}
                    {formatMoney(settingsForm.currency_symbol, p.price_per_m2)}/m²
                    {p.suitable_parking ? " • Parking" : ""}
                    {p.suitable_exterior ? " • Exterior" : ""}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <label className="px-2.5 py-1.5 rounded-lg border border-stone-300 cursor-pointer hover:bg-stone-50">
                    Upload Image
                    <input
                      type="file"
                      accept="image/jpeg,image/png,image/webp"
                      className="hidden"
                      onChange={(e) => handleImageUpload(p.id, e.target.files?.[0])}
                    />
                  </label>
                  <button
                    type="button"
                    onClick={() => {
                      setEditingId(p.id);
                      setProdForm({
                        code: p.code,
                        name: p.name,
                        brand: p.brand,
                        tile_type: p.tile_type,
                        length_mm: p.length_mm,
                        width_mm: p.width_mm,
                        thickness_mm: String(p.thickness_mm),
                        finish: p.finish,
                        tiles_per_box: p.tiles_per_box,
                        price_per_m2: String(p.price_per_m2),
                        stock_boxes: p.stock_boxes,
                        colour_hex: p.colour_hex || "#E7E2D8",
                        suitable_parking: p.suitable_parking,
                        suitable_exterior: p.suitable_exterior,
                        description: p.description || "",
                      });
                    }}
                    className="px-2.5 py-1.5 rounded-lg border border-stone-300 hover:bg-stone-50"
                  >
                    Edit
                  </button>
                  {p.is_active ? (
                    <button
                      type="button"
                      onClick={async () => {
                        await adminDeactivateProduct(token, p.id);
                        setStatusMsg(`Deactivated ${p.code}`);
                        loadAll(token);
                      }}
                      className="px-2.5 py-1.5 rounded-lg border border-red-200 text-red-700 hover:bg-red-50"
                    >
                      Deactivate
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={async () => {
                        await adminUpdateProduct(token, p.id, { is_active: true });
                        setStatusMsg(`Reactivated ${p.code}`);
                        loadAll(token);
                      }}
                      className="px-2.5 py-1.5 rounded-lg border border-emerald-200 text-emerald-700 hover:bg-emerald-50"
                    >
                      Reactivate
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "settings" && (
        <form onSubmit={handleSaveSettings} className="bg-white rounded-2xl border border-stone-200 p-4 space-y-4">
          <h2 className="font-semibold text-stone-900">Rates, Wastage &amp; Tax Settings</h2>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm">
            {(
              [
                ["showroom_name", "Showroom Name", "text", true],
                ["currency_symbol", "Currency Symbol", "text", true],
                ["quote_prefix", "Quote Prefix", "text", true],
                ["wastage_pct", "Straight Wastage (%)", "number", true],
                ["wastage_diagonal_pct", "Diagonal 45° Wastage (%)", "number", false],
                ["wastage_brick_pct", "Brick Wastage (%)", "number", false],
                ["wastage_herringbone_pct", "Herringbone Wastage (%)", "number", false],
                ["wastage_chevron_pct", "Chevron Wastage (%)", "number", false],
                ["wastage_skirting_pct", "Skirting Wastage (%)", "number", false],
                ["cutting_kerf_mm", "Cutting Kerf (mm)", "number", false],
                ["default_joint_mm", "Default Joint (mm)", "number", true],
                ["labour_rate_per_m2", "Labour Rate (/m²)", "number", true],
                ["skirting_labour_rate_per_m", "Skirting Labour (/m)", "number", false],
                ["staircase_labour_rate_per_m2", "Staircase Labour (/m²)", "number", false],
                ["transport_flat_rate", "Transport Flat Rate", "number", true],
                ["adhesive_kg_per_m2", "Adhesive (kg/m²)", "number", true],
                ["adhesive_pack_kg", "Adhesive Pack (kg)", "number", true],
                ["adhesive_price_per_pack", "Adhesive Price / pack", "number", true],
                ["grout_depth_mm", "Grout Depth (mm)", "number", true],
                ["grout_density_kg_dm3", "Grout Density (kg/dm³)", "number", true],
                ["grout_pack_kg", "Grout Pack (kg)", "number", true],
                ["grout_price_per_pack", "Grout Price / pack", "number", true],
                ["tile_tax_pct", "Tile Tax (%)", "number", true],
                ["adhesive_tax_pct", "Adhesive Tax (%)", "number", true],
                ["grout_tax_pct", "Grout Tax (%)", "number", true],
                ["labour_tax_pct", "Labour Tax (%)", "number", true],
                ["transport_tax_pct", "Transport Tax (%)", "number", true],
              ] as const
            ).map(([key, label, type, isRequired]) => (
              <div key={key}>
                <label className="block text-xs font-medium text-stone-600 mb-1">{label}</label>
                <input
                  type={type}
                  step={type === "number" ? "any" : undefined}
                  required={isRequired}
                  placeholder={!isRequired ? "Unset" : undefined}
                  value={settingsForm[key] === null ? "" : String(settingsForm[key])}
                  onChange={(e) =>
                    setSettingsForm({
                      ...settingsForm,
                      [key]:
                        e.target.value === "" && !isRequired
                          ? null
                          : key === "default_joint_mm" || key === "grout_depth_mm" || key === "cutting_kerf_mm"
                          ? Number(e.target.value)
                          : e.target.value,
                    })
                  }
                  className="w-full rounded-lg border border-stone-300 px-2.5 py-2"
                />
              </div>
            ))}
          </div>
          <button
            type="submit"
            className="px-5 py-2.5 rounded-xl bg-amber-600 text-white text-sm font-semibold hover:bg-amber-700"
          >
            Save Settings
          </button>
        </form>
      )}

      {tab === "quotations" && (
        <div className="space-y-3">
          <div className="flex gap-2">
            <input
              type="search"
              value={quoteSearch}
              onChange={(e) => setQuoteSearch(e.target.value)}
              placeholder="Lookup by quote number (e.g. QT-2026-0001) or customer..."
              className="flex-1 rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm"
            />
          </div>
          <div className="bg-white rounded-2xl border border-stone-200 divide-y divide-stone-100">
            {quotations.length === 0 ? (
              <div className="p-6 text-center text-sm text-stone-500">No quotations found.</div>
            ) : (
              quotations.map((q) => (
                <div key={q.id} className="p-3.5 flex flex-wrap items-center justify-between gap-2 text-sm">
                  <div>
                    <div className="font-bold text-stone-900">{q.quote_number}</div>
                    <div className="text-xs text-stone-500">
                      {q.customer_name || "Walk-in"} {q.customer_phone ? `(${q.customer_phone})` : ""} •{" "}
                      {new Date(q.created_at).toLocaleString()}
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="font-bold">{formatMoney(settingsForm.currency_symbol, q.grand_total)}</span>
                    <Link
                      href={`/quotations/${encodeURIComponent(q.public_token)}`}
                      className="inline-flex items-center gap-1 text-xs text-amber-700 font-medium hover:underline"
                    >
                      View <ExternalLink className="h-3 w-3" />
                    </Link>
                    <a
                      href={`/api/quotations/${encodeURIComponent(q.public_token)}/pdf`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-xs text-stone-700 font-medium hover:underline"
                    >
                      <Download className="h-3 w-3" /> PDF
                    </a>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
