export type UserRole = 'OWNER' | 'MANAGER' | 'FINANCE';

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  last_login_at?: string | null;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface UploadedFileSummary {
  id: number;
  original_filename: string;
  file_type: string;
  upload_type: string;
  file_size_bytes: number;
  file_hash: string;
  row_count: number;
  status: string;
  is_demo: boolean;
  created_at: string;
  notes: string;
}

export interface MappingProposal {
  canonical_field: string;
  required: boolean;
  source_column: string | null;
  confidence: number;
  reason: string;
  ambiguous?: boolean;
  candidates: { column: string; confidence: number; reason: string }[];
}

export interface CleaningLogItem {
  id: number;
  step: string;
  severity: 'info' | 'warning' | 'error';
  affected_rows: number;
  message: string;
  sample_data: Record<string, unknown>[];
  created_at: string;
}

export interface DataQualityReport {
  uploaded_file: UploadedFileSummary;
  total_rows: number;
  valid_rows: number;
  rejected_rows: number;
  duplicate_rows: number;
  return_rows: number;
  missing_values: Record<string, number>;
  mapping_confidence: Record<string, number>;
  proposed_mapping: Record<string, MappingProposal>;
  confirmed_mapping: Record<string, string | null> | null;
  column_profile: Record<string, { dtype: string; missing: number; missing_pct: number; unique: number; samples: string[] }>;
  warnings: string[];
  detected_date_start: string | null;
  detected_date_end: string | null;
  available_granularity: string;
  has_low_confidence_mapping: boolean;
  duplicate_import_detected: boolean;
  cleaning_logs: CleaningLogItem[];
  sample_rejected_rows: Record<string, string>[];
}

export interface DatasetVersion {
  id: number;
  version_number: number;
  uploaded_file_id: number | null;
  import_mode: string;
  row_count: number;
  date_start: string | null;
  date_end: string | null;
  has_timestamps: boolean;
  is_demo: boolean;
  is_active: boolean;
  approved_at: string;
  notes: string;
}

export interface OverviewResponse {
  has_data: boolean;
  currency: string;
  kpis: {
    total_revenue: number;
    total_units: number;
    total_transactions: number;
    active_skus: number;
    active_categories: number;
    avg_order_value: number;
    return_units: number;
  };
  date_range: {
    start: string;
    end: string;
    observed_days: number;
    calendar_span_days: number;
    missing_days: number;
  } | null;
  has_timestamps: boolean;
  is_demo_included: boolean;
  daily_trend: { date: string; revenue: number; units: number; transactions: number }[];
  top_products: { sku_id: string; product_name: string; category: string; revenue: number; units: number }[];
  category_share: { category: string; revenue: number; units: number; share_pct: number }[];
  warnings: string[];
}

export interface ProductIntelligenceItem {
  sku_id: string;
  product_name: string;
  category: string;
  total_units: number;
  total_revenue: number;
  avg_unit_price: number;
  active_days: number;
  growth_pct: number | null;
  consistency_cv: number | null;
  intelligence_score: number | null;
  score_status: string;
  components: Record<string, number>;
  missing_components: string[];
  forecast_reliability: string;
  predicted_next_30d: number | null;
  rank?: number;
}

export interface ForecastItem {
  id: number;
  target_date: string;
  target_hour: number | null;
  scope_type: string;
  sku_id: string | null;
  category: string | null;
  predicted_qty: number;
  lower_bound: number;
  upper_bound: number;
  predicted_revenue: number | null;
  reliability_status: string;
  warnings: string[];
  factors: string[];
  model_name: string;
  wape_ref: number | null;
}

export interface ModelInfo {
  id: number;
  model_name: string;
  version_tag: string;
  scope_type: string;
  scope_key: string;
  horizon: string;
  training_rows: number;
  eval_period: string;
  is_selected: boolean;
  is_fallback: boolean;
  notes: string;
  trained_at: string;
  metrics: Record<string, number>;
}

export interface StoreSettings {
  business_name: string;
  country: string;
  region: string;
  currency: string;
  timezone_name: string;
  has_stock_data: boolean;
  has_footfall_data: boolean;
  updated_at?: string | null;
}
