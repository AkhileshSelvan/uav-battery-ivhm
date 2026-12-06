# UAV Battery IVHM — Technical Specification (v1 Prototype)

## 1. Goal
Build a working UAV Battery Integrated Vehicle Health Monitoring (IVHM) web dashboard with real Machine Learning predictions (SoC, SoH, SoP, RUL) and Explainable AI (SHAP) trained on the real KIT Li-ion Battery Aging Dataset (v2).
Designed for a live defence conference prototype demo — runs 100% locally/offline.

## 2. Dataset Location & Format
- Base folder: D:\Downloads\archive\extracted\10.35097-1969\data\dataset
- Primary zips:
  - cell_eocv2.zip (240 semicolon-delimited ';' CSV files — End-of-Cycle capacity, voltage, current, temp, cycle counts)
  - cell_plsv2.zip (228 semicolon-delimited ';' CSV files — pulse resistance r_ref_10ms_mOhm, r_ref_1s_mOhm, t_avg_degC, soc_nom, v_raw_V, i_raw_A)
- IMPORTANT: All CSVs use semicolon (';') as delimiter. Inspect exact headers of cell_eocv2_P001_1*.csv and cell_plsv2_P001_1*.csv programmatically before parsing. Skip calibration/empty files (e.g., P000 if they lack aging cycles).

## 3. Folder Ownership (No Merge Conflicts)
- /ml — Data extraction, feature engineering, ML training (LightGBM/XGBoost + benchmark models), SHAP setup, and artifact export.
- /backend — FastAPI server loading /ml/artifacts, running live ML + real shap.TreeExplainer inference, 12S UAV pack physics calculations, fault/scenario injection, and mission readiness logic.
- /frontend — Next.js (App Router) + TypeScript + Tailwind CSS + Recharts web dashboard matching the clean executive UAV BATTERY IVHM layout.

## 4. Shared Artifact Contract (ml/artifacts/)
/ml MUST produce these exact 5 files:
1. soh_model.joblib — Trained LightGBM (or XGBoost) Regressor predicting soh_pct (0–100%).
2. rul_model.joblib — Trained LightGBM (or XGBoost) Regressor predicting rul_cycles (remaining cycles until 80% SoH End-of-Life threshold).
3. feature_metadata.json — JSON object with keys:
   - feature_names: ordered list of exact feature names used by both models
   - feature_labels: map of feature_name -> clean human-readable display label
   - baseline_resistance_mohm: float (e.g., 25.0)
   - eol_soh_threshold_pct: float (80.0)
   (Exact feature list may adapt to verified columns in cell_eocv2/cell_plsv2, as long as feature_metadata.json, both .joblib models, and pack_trajectories.json use the exact same feature_names.)
4. pack_trajectories.json — 12 real aged cells from the dataset mapped to a 12S UAV battery pack (C1..C12), sampled across 101 synchronized aging steps (step: 0 fresh to step: 100 aged). Pick 10 healthy/nominal aging cells for C1–C10, 1 moderately stressed cell for C11, and 1 faster-degrading cell for C12 so C12 naturally emerges as the weakest cell as cycles advance.
   Each step object has: step (int 0..100), pack_cycle (int), and cells (array of 12 objects, each with: cell_id, source_cell, cycle, voltage_v, temp_c, resistance_mohm, resistance_growth_pct, capacity_ah, true_soh_pct, true_rul_cycles, and features dict matching feature_names).
5. model_report.json — Dataset stats (cell count, rows, train/test split by cell ID to prevent data leakage), model comparison table (LightGBM vs. RandomForest vs. GRU/MLP with RMSE, MAE, R2 for SoH and RUL), global SHAP importance array [{feature, label, mean_abs_shap}], and actual-vs-predicted curves for 2 held-out test cells.

## 5. Backend API Contract (http://localhost:8000)
Enable CORS for http://localhost:3000.
- GET /api/health -> {"status": "ok", "models_loaded": true, "dataset": "KIT Li-ion Battery Aging v2"}
- GET /api/model/report -> returns model_report.json
- GET /api/pack/history?scenario=nominal -> returns time-series array across steps 0..100 (step, pack_cycle, pack_soh_pct, weakest_soh_pct, pack_rul_cycles, max_resistance_mohm, voltage_spread_mv)
- POST /api/pack/evaluate
  - Request body:
    {
      "step": 45,
      "scenario": "nominal",
      "selected_cell": "C12",
      "mission_profile": "standard_patrol",
      "ambient_temp_c": 25.0,
      "soc_pct": 75.0
    }
  - Scenarios supported:
    - nominal: Raw real trajectory from KIT dataset
    - c12_anomaly: Elevates C12 resistance (+45%), voltage sag (-0.18V), and temp (+5C) to trigger clear anomaly & SHAP shift
    - thermal_stress: High discharge load (28 A), elevated pack temp (+14C), rapid SoP derating
    - cold_altitude: High-altitude cold environment (-10C ambient), increased internal resistance (+60%), severe SoP/voltage sag derating
  - Mission profiles:
    - short_recon (15 min, 0.9 kW avg / 1.8 kW peak)
    - standard_patrol (25 min, 1.4 kW avg / 2.8 kW peak)
    - heavy_payload (35 min, 2.2 kW avg / 4.2 kW peak)
  - Response body:
    - system_status: "SAFE" | "WARNING" | "CRITICAL"
    - kpis: { soc_pct, soh_pct, sop_kw, rul_cycles }
    - telemetry: { pack_voltage_v, current_a, power_kw, max_temp_c, min_temp_c, voltage_spread_mv, cell_count: 12, weakest_cell }
    - cells: array of 12 cell objects (cell_id, source_cell, soh_pct, rul_cycles, voltage_v, temp_c, resistance_mohm, status: "healthy" | "warning" | "critical")
    - diagnostics: { headline, severity ("normal"|"warning"|"critical"), indicators: { resistance_growth, capacity_fade, voltage_deviation, temperature_trend } ("Low"|"Medium"|"High"), shap_target: "RUL (Cycles)", shap_base_value, shap_prediction, shap_features: [{feature, label, value, shap_value, direction: "negative"|"positive"}], plain_english_summary }
    - maintenance: { status ("Normal"|"Inspection advised"|"Immediate service"), priority ("low"|"medium"|"high"), actions: [...] }
    - mission_readiness: { verdict ("READY"|"REVIEW REQUIRED"|"NO-GO"), safe_margin_pct, limiting_factor, summary }

## 6. Frontend Layout (http://localhost:3000)
Clean, crisp, projector-friendly light theme (white/off-white surfaces, slate borders, sage green / amber / soft red status badges — matching the UAV BATTERY IVHM reference mockup):
- Header: UAV BATTERY IVHM (Integrated Health Monitoring System), view toggle (Live Monitor | XAI & Model Metrics), and status pill (SYSTEM ONLINE • SAFE / WARNING / CRITICAL).
- Compact Demo Control Bar: Aging Cycle Scrubber (Step 0–100) with Play/Pause button, 4 Scenario preset pills (Nominal, C12 Anomaly, Thermal Stress, High-Alt Cold -10C), and Export Inspection Report (print-friendly view).
- Row 1: 4 primary KPI cards (SoC, SoH, SoP, RUL).
- Row 2: 8 telemetry cards (Pack Voltage, Current, Power, Max Temp, Min Temp, Voltage Spread, Cell Count, Weakest Cell).
- Middle Split (2 columns):
  - Left: CELL HEALTH – SoH (%) — 3x4 interactive grid (C1–C12), color-coded green/amber/red. Clicking any cell selects it and updates the XAI diagnostics panel for that cell.
  - Right: FAULT & AI DIAGNOSTICS — anomaly badge, the 4 severity indicators (Resistance growth, Capacity fade, Voltage deviation, Temperature trend), live horizontal diverging SHAP bar chart (Recharts), and plain-English explanation.
- Bottom Split (2 columns):
  - Left: PREDICTIVE MAINTENANCE — status badge + concrete action bullets.
  - Right: MISSION READINESS — mission profile selector pills (Short Recon, Standard Patrol, Heavy Payload), live verdict badge (READY / REVIEW REQUIRED / NO-GO), safe power/endurance margin bar, and limiting factor text.
- Second View (XAI & Model Metrics tab):
  - Global SHAP Feature Importance bar chart
  - Model Accuracy Comparison table (LightGBM vs. RandomForest vs. GRU/MLP — RMSE, MAE, R2)
  - Pack Degradation Trajectory chart (SoH & RUL over cycles) + Actual vs. Predicted RUL on held-out KIT test cells.
- Footer: Degradation monitoring · LightGBM + TreeSHAP · 12S UAV Pack Digital Twin · KIT Li-ion Aging Dataset v2
