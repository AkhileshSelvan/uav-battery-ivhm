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
  s === "Normal" ? "sage" : s === "Inspection advised" ? "amber" : "coral";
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

export const fmt = (n: number, d = 0) =>
  n.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });

export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" ");

export function truncate(text: string, max: number) {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}
