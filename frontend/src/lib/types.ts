export const TILE_TYPES = [
  "vitrified",
  "double charge",
  "GVT/PGVT",
  "full body",
  "ceramic",
  "porcelain",
  "wooden finish",
  "parking",
  "elevation",
  "digital wall",
  "designer/3D",
  "marble-look",
  "large-format",
] as const;

export const PATTERNS = ["straight", "diagonal", "brick", "herringbone", "chevron"] as const;
export type PatternType = (typeof PATTERNS)[number];

export const LAYOUT_ORIGINS = ["bottom-left", "center"] as const;
export type LayoutOriginType = (typeof LAYOUT_ORIGINS)[number];

export const ROOM_TYPES = ["interior", "exterior_elevation", "parking"] as const;
export type RoomType = (typeof ROOM_TYPES)[number];

export const GROUT_SWATCHES = [
  { name: "White", hex: "#F5F5F4" },
  { name: "Ivory", hex: "#EAE0D0" },
  { name: "Silver Grey", hex: "#9CA3AF" },
  { name: "Charcoal", hex: "#374151" },
  { name: "Terracotta", hex: "#A05A47" },
] as const;

export interface ProductImage {
  id: number;
  url: string;
  alt_text: string | null;
  sort_order: number;
  is_primary: boolean;
}

export interface Product {
  id: number;
  code: string;
  name: string;
  brand: string;
  tile_type: string;
  length_mm: number;
  width_mm: number;
  thickness_mm: string | number;
  finish: string;
  tiles_per_box: number;
  price_per_m2: string | number;
  stock_boxes: number;
  on_hand_boxes?: number;
  reserved_boxes?: number;
  available_boxes?: number;
  low_stock_threshold_boxes?: number | null;
  colour_hex: string | null;
  suitable_parking: boolean;
  suitable_exterior: boolean;
  description: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  images: ProductImage[];
  ignored_fields?: string[];
  warning_message?: string | null;
}

export interface ProductListResponse {
  items: Product[];
  total: number;
  page: number;
  page_size: number;
}

export interface FilterFacets {
  tile_types: string[];
  sizes: string[];
  finishes: string[];
  brands: string[];
  min_price: string | null;
  max_price: string | null;
}

export interface PublicConfig {
  showroom_name: string;
  currency_symbol: string;
  whatsapp_business_number: string;
  public_app_url: string;
  rates_configured: boolean;
  default_wastage_pct: string | null;
  pattern_wastages: Record<string, string | null>;
  wastage_skirting_pct: string | null;
  cutting_kerf_mm: number | null;
  skirting_labour_rate_per_m: string | null;
  staircase_labour_rate_per_m2: string | null;
  photo_retention_hours?: number | null;
  default_joint_mm: number | null;
  tile_types: string[];
  patterns: PatternType[];
  layout_origins: LayoutOriginType[];
  room_types: RoomType[];
}

export interface OpeningInput {
  width_mm: number;
  height_mm: number;
  offset_left_mm: number;
  offset_bottom_mm: number;
}

export interface SurfaceInput {
  product_id: number;
  surface_type: "floor" | "wall";
  label: string;
  length_mm: number;
  width_mm: number;
  joint_mm: number | null;
  pattern: PatternType;
  orientation: "auto" | "lengthwise" | "rotated";
  direction?: "auto" | "lengthwise" | "rotated";
  layout_origin: LayoutOriginType;
  grout_color: string;
  openings: OpeningInput[];
}

export interface BorderedFloorInput {
  label: string;
  length_mm: number;
  width_mm: number;
  product_id: number;
  field_joint_mm: number | null;
  field_pattern: PatternType;
  field_orientation: "auto" | "lengthwise" | "rotated";
  field_layout_origin: LayoutOriginType;
  field_grout_color: string;
  border_product_id: number;
  border_joint_mm: number | null;
  border_layout_origin: LayoutOriginType;
  border_grout_color: string;
  corner_product_id: number | null;
}

export interface StaircaseInput {
  label: string;
  step_count: number;
  step_width_mm: number;
  tread_depth_mm: number;
  riser_height_mm: number;
  tread_product_id: number;
  tread_joint_mm: number | null;
  tread_pattern: PatternType;
  tread_orientation: "auto" | "lengthwise" | "rotated";
  tread_layout_origin: LayoutOriginType;
  tread_grout_color: string;
  riser_product_id: number;
  riser_joint_mm: number | null;
  riser_pattern: PatternType;
  riser_orientation: "auto" | "lengthwise" | "rotated";
  riser_layout_origin: LayoutOriginType;
  riser_grout_color: string;
}

export interface SkirtingDoorInput {
  offset_mm: number;
  width_mm: number;
}

export interface SkirtingWallSegmentInput {
  label: string;
  length_mm: number;
  doors: SkirtingDoorInput[];
}

export interface SkirtingInput {
  label: string;
  product_id: number;
  height_mm: number;
  joint_mm: number | null;
  grout_color: string;
  wall_segments: SkirtingWallSegmentInput[];
}

export interface RoomInput {
  name: string;
  room_type: RoomType;
  surfaces: SurfaceInput[];
  bordered_floors: BorderedFloorInput[];
  staircases: StaircaseInput[];
  skirtings: SkirtingInput[];
}

export interface OrientationComparison {
  orientation: "lengthwise" | "rotated";
  tile_a_mm: number;
  tile_b_mm: number;
  n_length: number;
  n_width: number;
  tile_count_n: number;
  full_tiles: number;
  cut_tiles: number;
}

export interface ClippedTile {
  source_tile_id: number;
  status: "full" | "cut";
  area_mm2: number;
  rings: Array<Array<[number, number]>>;
  holes: Array<Array<Array<[number, number]>>>;
}

export interface SurfaceCalculation {
  room_index: number;
  room_name: string;
  room_type: RoomType | string;
  surface_role: string;
  unit_multiplier: number;
  parent_group_id: string | null;
  extra_meta: Record<string, unknown>;
  product_id: number;
  product_code: string;
  product_name: string;
  product_colour_hex: string | null;
  product_finish: string;
  surface_type: string;
  label: string;
  length_mm: number;
  width_mm: number;
  joint_mm: number;
  pattern: PatternType;
  direction: "auto" | "lengthwise" | "rotated";
  selected_orientation: "lengthwise" | "rotated";
  layout_origin: LayoutOriginType;
  grout_color: string;
  wastage_pct: string;
  tile_a_mm: number;
  tile_b_mm: number;
  n_length: number;
  n_width: number;
  tile_count_n: number;
  full_tiles: number;
  cut_tiles: number;
  net_area_m2: string;
  clipped_tile_area_mm2: number;
  net_surface_area_mm2: number;
  openings: OpeningInput[];
  tiles: ClippedTile[];
  lengthwise_option: OrientationComparison;
  rotated_option: OrientationComparison;
}

export interface ProductPoolSummary {
  product_id: number;
  product_code: string;
  product_name: string;
  total_n: number;
  wastage_pct: string;
  required_tiles: number;
  tiles_per_box: number;
  boxes_required: number;
  stock_boxes: number;
  exceeds_stock: boolean;
  billed_area_m2: string;
  price_per_m2: string;
}

export interface StockWarning {
  product_id: number;
  product_code: string;
  product_name: string;
  boxes_required: number;
  stock_boxes: number;
  shortfall_boxes: number;
  message: string;
}

export interface QuotationLine {
  line_type: string;
  description: string;
  product_id: number | null;
  product_code_snapshot: string | null;
  quantity: string;
  unit: string;
  unit_price: string;
  discount_amount: string;
  tax_pct: string;
  line_total: string;
  is_project_level?: boolean;
  meta_json: Record<string, unknown>;
}

export interface RoomSubtotal {
  room_index: number;
  name: string;
  room_type: string;
  net_area_m2: string;
  tile_count_n: number;
  tile_share_total: string;
  labour_total: string;
  subtotal_amount: string;
}

export interface CalculationPreview {
  provisional_notice: string;
  currency_symbol: string;
  wastage_pct: string;
  rooms: RoomSubtotal[];
  surfaces: SurfaceCalculation[];
  product_pools: ProductPoolSummary[];
  stock_warnings: StockWarning[];
  total_net_area_m2: string;
  adhesive_kg: string;
  adhesive_packs: number;
  grout_kg: string;
  grout_packs: number;
  lines: QuotationLine[];
  project_lines: QuotationLine[];
  rooms_total: string;
  project_lines_total: string;
  subtotal_before_tax: string;
  total_discount: string;
  total_tax: string;
  grand_total: string;
}

export interface QuotationPublic {
  quote_number: string;
  public_token: string;
  provisional_notice: string;
  showroom_name: string;
  currency_symbol: string;
  whatsapp_url: string;
  customer_name: string | null;
  customer_phone: string | null;
  notes: string | null;
  created_at: string;
  rooms?: Array<{
    id: number;
    name: string;
    room_type: string;
    sort_order: number;
    net_area_m2?: string;
    tile_share_total?: string;
    labour_total?: string;
    subtotal_amount: string;
  }>;
  surfaces: Array<{
    id: number;
    room_id?: number | null;
    surface_role?: string;
    unit_multiplier?: number;
    parent_group_id?: string | null;
    extra_meta?: Record<string, unknown>;
    product_id: number;
    surface_type: string;
    label: string;
    length_mm: number;
    width_mm: number;
    joint_mm: number;
    pattern?: PatternType;
    direction?: string;
    orientation: "lengthwise" | "rotated";
    layout_origin?: LayoutOriginType;
    grout_color?: string | null;
    openings: OpeningInput[];
    tile_count_n: number;
    full_tiles: number;
    cut_tiles: number;
    net_area_m2: string;
  }>;
  lines: QuotationLine[];
  project_lines?: QuotationLine[];
  stock_warnings: StockWarning[];
  subtotal_before_tax: string;
  total_discount: string;
  total_tax: string;
  grand_total: string;
}

export interface AdminSettings {
  showroom_name: string;
  currency_symbol: string;
  quote_prefix: string;
  wastage_pct: string;
  wastage_diagonal_pct: string | null;
  wastage_brick_pct: string | null;
  wastage_herringbone_pct: string | null;
  wastage_chevron_pct: string | null;
  wastage_skirting_pct: string | null;
  cutting_kerf_mm: number | null;
  default_joint_mm: number;
  adhesive_kg_per_m2: string;
  adhesive_pack_kg: string;
  adhesive_price_per_pack: string;
  grout_depth_mm: number;
  grout_density_kg_dm3: string;
  grout_pack_kg: string;
  grout_price_per_pack: string;
  labour_rate_per_m2: string;
  skirting_labour_rate_per_m: string | null;
  staircase_labour_rate_per_m2: string | null;
  transport_flat_rate: string;
  tile_tax_pct: string;
  adhesive_tax_pct: string;
  grout_tax_pct: string;
  labour_tax_pct: string;
  transport_tax_pct: string;
  photo_retention_hours?: number | null;
}

export interface QuotationAdminSummary {
  id: number;
  quote_number: string;
  public_token: string;
  customer_name: string | null;
  customer_phone: string | null;
  grand_total: string;
  created_at: string;
}

export type OrderStatus = "draft" | "confirmed" | "dispatched" | "delivered" | "cancelled";

export interface OrderLine {
  id: number;
  product_id: number | null;
  line_type: string;
  description: string;
  product_code_snapshot: string | null;
  boxes_required: number;
  quantity: string;
  unit: string;
  unit_price: string;
  discount_amount: string;
  tax_pct: string;
  line_total: string;
  meta_json: Record<string, unknown>;
}

export interface Order {
  id: number;
  order_number: string;
  quotation_id: number;
  quote_number: string;
  status: OrderStatus;
  customer_name: string | null;
  customer_phone: string | null;
  notes: string | null;
  currency_symbol: string;
  subtotal_before_tax: string;
  total_discount: string;
  total_tax: string;
  grand_total: string;
  created_at: string;
  confirmed_at: string | null;
  dispatched_at: string | null;
  delivered_at: string | null;
  cancelled_at: string | null;
  cancellation_reason: string | null;
  lines: OrderLine[];
}

export interface OrderSummary {
  id: number;
  order_number: string;
  quotation_id: number;
  quote_number: string;
  status: OrderStatus;
  customer_name: string | null;
  customer_phone: string | null;
  currency_symbol: string;
  total_boxes: number;
  grand_total: string;
  created_at: string;
  confirmed_at: string | null;
  dispatched_at: string | null;
  delivered_at: string | null;
  cancelled_at: string | null;
}

export interface StockMovement {
  id: number;
  product_id: number;
  product_code: string;
  product_name: string;
  order_id: number | null;
  order_number: string | null;
  movement_type: "receipt" | "reserve" | "release" | "dispatch" | "adjustment";
  delta_on_hand_boxes: number;
  delta_reserved_boxes: number;
  on_hand_after: number;
  reserved_after: number;
  available_after: number;
  reason: string;
  created_at: string;
}

export interface InventoryProduct {
  id: number;
  code: string;
  name: string;
  brand: string;
  tile_type: string;
  length_mm: number;
  width_mm: number;
  tiles_per_box: number;
  on_hand_boxes: number;
  reserved_boxes: number;
  available_boxes: number;
  low_stock_threshold_boxes: number | null;
  is_low_stock: boolean;
  is_active: boolean;
}

export interface OrderStatusSummary {
  status: string;
  count: number;
  total_value: string;
}

export interface AdminDashboard {
  currency_symbol: string;
  committed_order_value: string;
  committed_order_count: number;
  draft_order_value: string;
  draft_order_count: number;
  cancelled_order_value: string;
  cancelled_order_count: number;
  orders_by_status: OrderStatusSummary[];
  low_stock_products: InventoryProduct[];
  recent_movements: StockMovement[];
}

export interface RoomPhotoUploadOut {
  photo_token: string;
  width_px: number;
  height_px: number;
  mime_type: string;
  expires_at: string;
  retention_hours: number;
  approximate_notice: string;
}

export interface ClickPointInput {
  x: number;
  y: number;
  label: 0 | 1;
}

export interface SegmentSurfaceOut {
  photo_token: string;
  surface_type: "floor" | "wall";
  model_used: boolean;
  model_id: string;
  model_version: string;
  original_license: string;
  onnx_export_license: string;
  fallback_reason: string | null;
  latency_ms: number;
  mask_png_base64: string | null;
  suggested_corners: Array<[number, number]>;
  approximate_notice: string;
}

export interface ValidateOverlayOut {
  valid: boolean;
  repeats_x: number;
  repeats_y: number;
  corners: Array<[number, number]>;
  approximate_notice: string;
  scaling_note: string;
}
