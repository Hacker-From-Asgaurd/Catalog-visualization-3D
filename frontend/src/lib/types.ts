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
  description: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  images: ProductImage[];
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
  default_joint_mm: number | null;
  tile_types: string[];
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
  orientation: "auto" | "lengthwise" | "rotated";
  openings: OpeningInput[];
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

export interface SurfaceCalculation {
  product_id: number;
  product_code: string;
  product_name: string;
  surface_type: "floor" | "wall";
  label: string;
  length_mm: number;
  width_mm: number;
  joint_mm: number;
  selected_orientation: "lengthwise" | "rotated";
  tile_a_mm: number;
  tile_b_mm: number;
  n_length: number;
  n_width: number;
  tile_count_n: number;
  full_tiles: number;
  cut_tiles: number;
  net_area_m2: string;
  openings: OpeningInput[];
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
  meta_json: Record<string, unknown>;
}

export interface CalculationPreview {
  provisional_notice: string;
  currency_symbol: string;
  wastage_pct: string;
  surfaces: SurfaceCalculation[];
  product_pools: ProductPoolSummary[];
  stock_warnings: StockWarning[];
  total_net_area_m2: string;
  adhesive_kg: string;
  adhesive_packs: number;
  grout_kg: string;
  grout_packs: number;
  lines: QuotationLine[];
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
  surfaces: Array<{
    id: number;
    product_id: number;
    surface_type: "floor" | "wall";
    label: string;
    length_mm: number;
    width_mm: number;
    joint_mm: number;
    orientation: "lengthwise" | "rotated";
    openings: OpeningInput[];
    tile_count_n: number;
    full_tiles: number;
    cut_tiles: number;
    net_area_m2: string;
  }>;
  lines: QuotationLine[];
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
  default_joint_mm: number;
  adhesive_kg_per_m2: string;
  adhesive_pack_kg: string;
  adhesive_price_per_pack: string;
  grout_depth_mm: number;
  grout_density_kg_dm3: string;
  grout_pack_kg: string;
  grout_price_per_pack: string;
  labour_rate_per_m2: string;
  transport_flat_rate: string;
  tile_tax_pct: string;
  adhesive_tax_pct: string;
  grout_tax_pct: string;
  labour_tax_pct: string;
  transport_tax_pct: string;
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
