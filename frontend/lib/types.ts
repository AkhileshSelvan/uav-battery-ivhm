// Types mirror the FastAPI schemas (backend/main.py) and ml/artifacts/model_report.json exactly.

export type ScenarioId = "nominal" | "c12_anomaly" | "thermal_stress" | "cold_altitude";
export type ProfileId = "short_recon" | "standard_patrol" | "heavy_payload";
export type SystemStatus = "SAFE" | "WARNING" | "CRITICAL";
export type CellStatus = "healthy" | "warning" | "critical";
export type Level = "Low" | "Medium" | "High";

export interface EvaluateRequest {
  step: number;
  scenario: ScenarioId;
  selected_cell: string | null;
  mission_profile: ProfileId;
  ambient_temp_c: number;
  soc_pct: number;
}

export interface Kpis {
  soc_pct: number;
  soh_pct: number;
  sop_kw: number;
  rul_cycles: number;
}

export interface Telemetry {
  pack_voltage_v: number;
  current_a: number;
  power_kw: number;
  max_temp_c: number;
  min_temp_c: number;
  voltage_spread_mv: number;
  cell_count: number;
  weakest_cell: string;
}

export interface Cell {
  cell_id: string;
  source_cell: string;
  soh_pct: number;
  rul_cycles: number;
  voltage_v: number;
  temp_c: number;
  resistance_mohm: number;
  status: CellStatus;
  resistance_growth_pct: number;
  deviation_mv: number;
  kit_true_soh_pct: number;
  kit_true_rul_cycles: number;
  reasons: string[];
}

export interface ShapFeature {
  feature: string;
  label: string;
  value: number;
  shap_value: number;
  direction: "negative" | "positive";
}

export interface Diagnostics {
  headline: string;
  severity: "normal" | "warning" | "critical";
  indicators: {
    resistance_growth: Level;
    capacity_fade: Level;
    voltage_deviation: Level;
    temperature_trend: Level;
  };
  shap_target: string;
  shap_base_value: number;
  shap_prediction: number;
  shap_features: ShapFeature[];
  plain_english_summary: string;
  selected_cell: string;
  /** Why the cell is flagged when no rule-based indicator is raised. */
  status_note: string | null;
  /** Set when the reported RUL is derated from the model output that TreeSHAP explains. */
  rul_adjustment: {
    model_cycles: number;
    nominal_cycles: number;
    reported_cycles: number;
    acceleration: number;
    explanation: string;
  } | null;
  other_features_shap: number;
  other_features_count: number;
  scenario_effect: {
    baseline_soh_pct: number;
    baseline_rul_cycles: number;
    delta_soh: number;
    delta_rul: number;
  } | null;
}

export interface Maintenance {
  status: "Normal" | "Inspection advised" | "Thermal conditioning" | "Immediate service";
  priority: "low" | "medium" | "high";
  actions: string[];
}

export type Verdict = "READY" | "REVIEW REQUIRED" | "NO-GO";

export interface MissionProfileSummary {
  profile: ProfileId;
  label: string;
  verdict: Verdict;
  safe_margin_pct: number;
  duration_min: number;
  avg_kw: number;
  peak_kw: number;
}

export interface MissionReadiness {
  verdict: Verdict;
  safe_margin_pct: number;
  limiting_factor: string;
  summary: string;
  profile: ProfileId;
  label: string;
  duration_min: number;
  avg_kw: number;
  peak_kw: number;
  required_wh: number;
  usable_wh: number;
  sop_kw: number;
  energy_margin_pct: number;
  power_margin_pct: number;
  profiles: MissionProfileSummary[];
}

export interface Physics {
  pack_config: string;
  sop_kw_raw: number;
  sop_limit: string;
  derate_temperature: number;
  derate_resistance: number;
  pack_capacity_ah: number;
  pack_resistance_mohm: number;
  weakest_soh_pct: number;
  pack_soh_mean_pct: number;
  /** Cell with the lowest predicted RUL; it sets the pack RUL. */
  limiting_rul_cell: string;
}

export interface EvaluateResponse {
  system_status: SystemStatus;
  step: number;
  pack_cycle: number;
  scenario: ScenarioId;
  ambient_temp_c: number;
  kpis: Kpis;
  telemetry: Telemetry;
  cells: Cell[];
  diagnostics: Diagnostics;
  maintenance: Maintenance;
  mission_readiness: MissionReadiness;
  physics: Physics;
}

export interface HistoryPoint {
  step: number;
  pack_cycle: number;
  pack_soh_pct: number;
  weakest_soh_pct: number;
  pack_rul_cycles: number;
  max_resistance_mohm: number;
  voltage_spread_mv: number;
}

export interface Health {
  status: string;
  models_loaded: boolean;
  dataset: string;
}

// ---- model_report.json (exact schema of ml/artifacts/model_report.json)
export interface Metric {
  rmse: number;
  mae: number;
  r2: number;
}

export interface ModelComparisonRow {
  model: string;
  soh_pct: Metric;
  rul_cycles: Metric;
}

export interface ShapImportance {
  feature: string;
  label: string;
  mean_abs_shap: number;
}

export interface AvpPoint {
  cycle: number;
  actual_soh_pct: number;
  actual_rul_cycles: number;
  predicted_soh_pct: number;
  predicted_rul_cycles: number;
}

export interface PostEol {
  rows: number;
  mae_cycles: number;
  fraction_within_20_cycles: number;
}

export interface ModelReport {
  dataset: {
    eoc_files: number;
    pulse_files: number;
    eoc_rows: number;
    pulse_rows: number;
    cell_count: number;
    rows: number;
    train_rows: number;
    test_rows: number;
    train_cells: string[];
    test_cells: string[];
    split_seed: number;
    split_method: string;
    right_censored_cells: string[];
    rul_train_rows: number;
    rul_test_rows: number;
  };
  model_comparison: ModelComparisonRow[];
  global_shap_importance: ShapImportance[];
  global_shap_target: string;
  global_shap_by_target: { soh_pct: ShapImportance[]; rul_cycles: ShapImportance[] };
  shap_rows: number;
  actual_vs_predicted: { cell_id: string; points: AvpPoint[] }[];
  rul_diagnostics: {
    target_scale: string;
    held_out_post_eol: PostEol;
  };
  methodology: Record<string, string>;
}
