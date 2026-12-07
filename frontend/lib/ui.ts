import type { CellStatus, Level, ProfileId, ScenarioId, SystemStatus, Verdict } from "./types";

export type Tone = "sage" | "amber" | "coral" | "neutral";

export const TONE_CLASSES: Record<Tone, { bg: string; fg: string; line: string; solid: string; hex: string }> = {
  sage: { bg: "bg-sage-bg", fg: "text-sage-fg", line: "border-sage-line", solid: "bg-sage", hex: "#6B9B76" },
  amber: { bg: "bg-amber-bg", fg: "text-amber-fg", line: "border-amber-line", solid: "bg-amber", hex: "#C9962B" },
  coral: { bg: "bg-coral-bg", fg: "text-coral-fg", line: "border-coral-line", solid: "bg-coral", hex: "#D9695F" },
  neutral: { bg: "bg-canvas", fg: "text-ink-2", line: "border-line", solid: "bg-ink-mute", hex: "#787774" },
};

export const systemTone = (s: SystemStatus): Tone => (s === "SAFE" ? "sage" : s === "WARNING" ? "amber" : "coral");
export const cellTone = (s: CellStatus): Tone => (s === "healthy" ? "sage" : s === "warning" ? "amber" : "coral");
export const levelTone = (l: Level): Tone => (l === "Low" ? "sage" : l === "Medium" ? "amber" : "coral");
export const verdictTone = (v: Verdict): Tone => (v === "READY" ? "sage" : v === "REVIEW REQUIRED" ? "amber" : "coral");
export const maintenanceTone = (s: string): Tone =>
  s === "Normal" ? "sage" : s === "Inspection advised" || s === "Thermal conditioning" ? "amber" : "coral";
export const severityTone = (s: "normal" | "warning" | "critical"): Tone =>
  s === "normal" ? "sage" : s === "warning" ? "amber" : "coral";

export const SCENARIOS: { id: ScenarioId; label: string; hint: string }[] = [
  { id: "nominal", label: "Nominal", hint: "Raw KIT trajectory" },
  { id: "c12_anomaly", label: "C12 Anomaly", hint: "+45% R, -0.18 V, +5 C on C12" },
  { id: "thermal_stress", label: "Thermal Stress", hint: "28 A load, +14 C pack" },
  { id: "cold_altitude", label: "High-Alt Cold -10C", hint: "-10 C ambient, +60% R" },
];

export const PROFILES: { id: ProfileId; label: string }[] = [
  { id: "short_recon", label: "Short Recon" },
  { id: "standard_patrol", label: "Standard Patrol" },
  { id: "heavy_payload", label: "Heavy Payload" },
];

// Values that round to zero print as "0", never "-0".
export const fmt = (n: number, d = 0) =>
  (Math.abs(n) < 0.5 / 10 ** d ? 0 : n).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });

export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" ");

/** Short chart-axis names for the 25 model features. Tooltips and the print report keep the full labels. */
const FEATURE_SHORT_LABELS: Record<string, string> = {
  cycle: "Cycle Count",
  age_days: "Operating Time",
  voltage_v: "Charge End OCV",
  temp_c: "Charge End Temp",
  r_ref_10ms_mOhm: "10ms Pulse R",
  r_ref_1s_mOhm: "1s Pulse R",
  t_avg_degC: "Pulse Ref Temp",
  resistance_growth_pct: "1s R Growth",
  age_chg_rate: "Charge C-Rate",
  age_dischg_rate: "Discharge C-Rate",
  profile_cycling: "Dynamic Profile",
  r0_mohm: "Init 1s Pulse R",
  initial_voltage_v: "Init Charge OCV",
  voltage_delta_v: "ΔOCV Charge",
  initial_temp_c: "Init Charge Temp",
  resistance_ratio: "1s R Ratio",
  resistance_delta_mohm: "ΔR 1s Pulse",
  resistance_slope_50: "1s R Slope",
  discharge_voltage_drop_v: "Discharge V Drop",
  discharge_drop_delta_v: "ΔV Discharge Drop",
  discharge_drop_slope_50: "V Drop Slope",
  temperature_delta_c: "ΔT Charge",
  temperature_slope_50: "Charge Temp Slope",
  cumulative_rate_cycles: "C-Rate Load",
  cumulative_thermal_stress: "Temp×C-Rate Load",
};

export const featureLabel = (feature: string, fallback: string) => FEATURE_SHORT_LABELS[feature] ?? fallback;
