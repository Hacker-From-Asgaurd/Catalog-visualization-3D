import type {
  AdminDashboard,
  AdminSettings,
  CalculationPreview,
  FilterFacets,
  InventoryProduct,
  Order,
  OrderSummary,
  Product,
  ProductListResponse,
  PublicConfig,
  QuotationAdminSummary,
  QuotationPublic,
  RoomInput,
  RoomPhotoUploadOut,
  SegmentSurfaceOut,
  StockMovement,
  SurfaceInput,
  ValidateOverlayOut,
} from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "";

export function mediaUrl(path: string | null | undefined): string {
  if (!path) return "";
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  return `${API_BASE}${path}`;
}

export function formatMoney(currency: string, amount: string | number): string {
  const num = typeof amount === "string" ? parseFloat(amount) : amount;
  if (Number.isNaN(num)) return `${currency}0.00`;
  return `${currency}${num.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) {
        detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      // ignore json parse error
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export function getPublicConfig(): Promise<PublicConfig> {
  return apiFetch<PublicConfig>("/api/config");
}

export function getFilterFacets(): Promise<FilterFacets> {
  return apiFetch<FilterFacets>("/api/products/filters");
}

export function listProducts(params: {
  q?: string;
  tile_type?: string;
  size?: string;
  finish?: string;
  brand?: string;
  min_price?: string;
  max_price?: string;
  in_stock?: boolean;
  suitable_parking?: boolean;
  suitable_exterior?: boolean;
  sort?: string;
  page?: number;
  page_size?: number;
}): Promise<ProductListResponse> {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") {
      sp.set(k, String(v));
    }
  });
  return apiFetch<ProductListResponse>(`/api/products?${sp.toString()}`);
}

export function getProduct(idOrCode: string): Promise<Product> {
  return apiFetch<Product>(`/api/products/${encodeURIComponent(idOrCode)}`);
}

export function previewCalculation(payload: {
  surfaces?: SurfaceInput[];
  rooms?: RoomInput[];
  include_adhesive: boolean;
  include_grout: boolean;
  include_labour: boolean;
  include_transport: boolean;
}): Promise<CalculationPreview> {
  return apiFetch<CalculationPreview>("/api/calculator/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function createQuotation(payload: {
  surfaces?: SurfaceInput[];
  rooms?: RoomInput[];
  include_adhesive: boolean;
  include_grout: boolean;
  include_labour: boolean;
  include_transport: boolean;
  customer_name?: string;
  customer_phone?: string;
  notes?: string;
}): Promise<QuotationPublic> {
  return apiFetch<QuotationPublic>("/api/quotations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getQuotationByToken(token: string): Promise<QuotationPublic> {
  return apiFetch<QuotationPublic>(`/api/quotations/${encodeURIComponent(token)}`);
}

export function quotationPdfUrl(token: string): string {
  return `${API_BASE}/api/quotations/${encodeURIComponent(token)}/pdf`;
}

// ---------- Admin API ----------

function authHeaders(token: string, extra?: Record<string, string>): Record<string, string> {
  return {
    Authorization: `Bearer ${token}`,
    ...(extra || {}),
  };
}

export function adminLogin(email: string, password: string): Promise<{ access_token: string; token_type: string }> {
  return apiFetch("/api/admin/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
}

export function adminListProducts(token: string, q?: string): Promise<ProductListResponse> {
  const sp = new URLSearchParams({ include_inactive: "true", page_size: "200" });
  if (q) sp.set("q", q);
  return apiFetch(`/api/admin/products?${sp.toString()}`, {
    headers: authHeaders(token),
  });
}

export function adminCreateProduct(token: string, payload: Record<string, unknown>): Promise<Product> {
  return apiFetch("/api/admin/products", {
    method: "POST",
    headers: authHeaders(token, { "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
}

export function adminUpdateProduct(
  token: string,
  productId: number,
  payload: Record<string, unknown>
): Promise<Product> {
  return apiFetch(`/api/admin/products/${productId}`, {
    method: "PUT",
    headers: authHeaders(token, { "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
}

export function adminDeactivateProduct(token: string, productId: number): Promise<Product> {
  return apiFetch(`/api/admin/products/${productId}`, {
    method: "DELETE",
    headers: authHeaders(token),
  });
}

export async function adminUploadProductImage(token: string, productId: number, file: File): Promise<unknown> {
  const form = new FormData();
  form.append("file", file);
  return apiFetch(`/api/admin/products/${productId}/images?is_primary=true`, {
    method: "POST",
    headers: authHeaders(token),
    body: form,
  });
}

export async function adminImportCsv(
  token: string,
  file: File
): Promise<{
  created: number;
  updated: number;
  errors: Array<{ row: number; code: string | null; error: string }>;
  ignored_stock: Array<{
    row: number;
    code: string | null;
    submitted_stock_boxes: number;
    current_on_hand_boxes: number;
    message: string;
  }>;
}> {
  const form = new FormData();
  form.append("file", file);
  return apiFetch("/api/admin/products/import-csv", {
    method: "POST",
    headers: authHeaders(token),
    body: form,
  });
}

export function adminGetSettings(token: string): Promise<AdminSettings> {
  return apiFetch("/api/admin/settings", {
    headers: authHeaders(token),
  });
}

export function adminSaveSettings(token: string, payload: AdminSettings): Promise<AdminSettings> {
  return apiFetch("/api/admin/settings", {
    method: "PUT",
    headers: authHeaders(token, { "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
}

export function adminListQuotations(token: string, q?: string): Promise<QuotationAdminSummary[]> {
  const sp = new URLSearchParams();
  if (q) sp.set("q", q);
  return apiFetch(`/api/admin/quotations?${sp.toString()}`, {
    headers: authHeaders(token),
  });
}

// ---------- Phase 3B: Orders, Inventory & Dashboard ----------

export function adminGetDashboard(token: string): Promise<AdminDashboard> {
  return apiFetch("/api/admin/dashboard", { headers: authHeaders(token) });
}

export function adminListOrders(
  token: string,
  params?: { status?: string; q?: string }
): Promise<OrderSummary[]> {
  const sp = new URLSearchParams();
  if (params?.status) sp.set("status", params.status);
  if (params?.q) sp.set("q", params.q);
  return apiFetch(`/api/admin/orders?${sp.toString()}`, { headers: authHeaders(token) });
}

export function adminGetOrder(token: string, orderId: number): Promise<Order> {
  return apiFetch(`/api/admin/orders/${orderId}`, { headers: authHeaders(token) });
}

export function adminCreateOrderFromQuotation(
  token: string,
  payload: { quotation_id?: number; quote_number?: string; notes?: string }
): Promise<Order> {
  return apiFetch("/api/admin/orders/from-quotation", {
    method: "POST",
    headers: authHeaders(token, { "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
}

export function adminConfirmOrder(token: string, orderId: number): Promise<Order> {
  return apiFetch(`/api/admin/orders/${orderId}/confirm`, {
    method: "POST",
    headers: authHeaders(token),
  });
}

export function adminDispatchOrder(token: string, orderId: number): Promise<Order> {
  return apiFetch(`/api/admin/orders/${orderId}/dispatch`, {
    method: "POST",
    headers: authHeaders(token),
  });
}

export function adminDeliverOrder(token: string, orderId: number): Promise<Order> {
  return apiFetch(`/api/admin/orders/${orderId}/deliver`, {
    method: "POST",
    headers: authHeaders(token),
  });
}

export function adminCancelOrder(token: string, orderId: number, reason?: string): Promise<Order> {
  return apiFetch(`/api/admin/orders/${orderId}/cancel`, {
    method: "POST",
    headers: authHeaders(token, { "Content-Type": "application/json" }),
    body: JSON.stringify({ reason: reason || null }),
  });
}

export function adminListInventory(
  token: string,
  params?: { low_stock_only?: boolean; q?: string }
): Promise<InventoryProduct[]> {
  const sp = new URLSearchParams();
  if (params?.low_stock_only) sp.set("low_stock_only", "true");
  if (params?.q) sp.set("q", params.q);
  return apiFetch(`/api/admin/inventory?${sp.toString()}`, { headers: authHeaders(token) });
}

export function adminCreateInventoryMovement(
  token: string,
  productId: number,
  payload: { movement_type: "receipt" | "adjustment"; quantity_boxes: number; reason: string }
): Promise<StockMovement> {
  return apiFetch(`/api/admin/inventory/${productId}/movements`, {
    method: "POST",
    headers: authHeaders(token, { "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
}

export function adminListInventoryMovements(
  token: string,
  params?: { product_id?: number; movement_type?: string; limit?: number }
): Promise<StockMovement[]> {
  const sp = new URLSearchParams();
  if (params?.product_id) sp.set("product_id", String(params.product_id));
  if (params?.movement_type) sp.set("movement_type", params.movement_type);
  if (params?.limit) sp.set("limit", String(params.limit));
  return apiFetch(`/api/admin/inventory/movements?${sp.toString()}`, { headers: authHeaders(token) });
}

export function adminPurgeExpiredPhotos(token: string): Promise<{ purged_count: number }> {
  return apiFetch("/api/admin/visualizer/purge-expired", {
    method: "POST",
    headers: authHeaders(token),
  });
}

// ---------- Phase 4A: Room Photo Visualizer ----------

export async function uploadRoomPhoto(file: File, consentAccepted: boolean): Promise<RoomPhotoUploadOut> {
  const form = new FormData();
  form.append("file", file);
  form.append("consent_accepted", consentAccepted ? "true" : "false");
  return apiFetch<RoomPhotoUploadOut>("/api/visualizer/photos", {
    method: "POST",
    body: form,
  });
}

export function roomPhotoUrl(photoToken: string): string {
  return `${API_BASE}/api/visualizer/photos/${encodeURIComponent(photoToken)}`;
}

export function deleteRoomPhoto(photoToken: string): Promise<{ deleted: boolean }> {
  return apiFetch(`/api/visualizer/photos/${encodeURIComponent(photoToken)}`, {
    method: "DELETE",
  });
}

export function segmentRoomPhoto(
  photoToken: string,
  payload: { surface_type: "floor" | "wall"; points: Array<{ x: number; y: number; label: 0 | 1 }> },
  signal?: AbortSignal
): Promise<SegmentSurfaceOut> {
  return apiFetch<SegmentSurfaceOut>(`/api/visualizer/photos/${encodeURIComponent(photoToken)}/segment`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
}

export function validateVisualizerOverlay(
  photoToken: string,
  payload: {
    product_id: number;
    surface_type: "floor" | "wall";
    approximate_width_mm: number;
    approximate_length_mm: number;
    corners: Array<[number, number]>;
    tile_orientation: "lengthwise" | "rotated";
  }
): Promise<ValidateOverlayOut> {
  return apiFetch<ValidateOverlayOut>(
    `/api/visualizer/photos/${encodeURIComponent(photoToken)}/validate-overlay`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
}
