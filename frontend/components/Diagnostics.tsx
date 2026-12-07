"use client";

import { CircleAlert, CircleCheck, Info } from "lucide-react";
import type { Diagnostics as Diag } from "@/lib/types";
import { fmt, levelTone, severityTone, TONE_CLASSES, cx } from "@/lib/ui";
import { Badge, Card, CardHeader, Dot } from "./primitives";
import { ShapChart } from "./ShapChart";

const INDICATORS: { key: keyof Diag["indicators"]; label: string }[] = [
  { key: "resistance_growth", label: "Resistance growth" },
  { key: "capacity_fade", label: "Capacity fade" },
  { key: "voltage_deviation", label: "Voltage deviation" },
  { key: "temperature_trend", label: "Temperature trend" },
];

const ANOMALY_LABEL = { normal: "No anomaly", warning: "Watch", critical: "Anomaly detected" } as const;

export function Diagnostics({ diag, rul }: { diag: Diag | null; rul: number | null }) {
  if (!diag) {
    return (
      <Card className="h-full">
        <CardHeader title="Cell diagnostics & SHAP attribution" />
        <div className="m-4 h-[360px] animate-pulseDot rounded-[8px] bg-canvas" aria-hidden />
      </Card>
    );
  }
  const tone = severityTone(diag.severity);
  return (
    <Card className="flex h-full flex-col">
      <CardHeader
        title="Cell diagnostics & SHAP attribution"
        right={
          <Badge tone={tone}>
            {diag.severity === "normal" ? <CircleCheck size={13} aria-hidden /> : <CircleAlert size={13} aria-hidden />}
            {ANOMALY_LABEL[diag.severity]}
          </Badge>
        }
      />
      <div className="flex flex-1 flex-col gap-3.5 p-4">
        <div>
          <p className="text-[15px] font-semibold leading-snug text-ink">{diag.headline}</p>
          {diag.status_note ? <p className="mt-0.5 text-xs font-medium text-amber-fg">{diag.status_note}</p> : null}
          {diag.scenario_effect ? (
            <p className="num mt-0.5 text-xs text-ink-mute">
              Scenario effect vs un-faulted: RUL {diag.scenario_effect.delta_rul > 0 ? "+" : ""}
              {fmt(diag.scenario_effect.delta_rul)} cycles · SoH {diag.scenario_effect.delta_soh > 0 ? "+" : ""}
              {fmt(diag.scenario_effect.delta_soh, 1)} pts
            </p>
          ) : null}
        </div>

        <ul className="grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label="Severity indicators">
          {INDICATORS.map(({ key, label }) => {
            const level = diag.indicators[key];
            const t = TONE_CLASSES[levelTone(level)];
            return (
              <li key={key} className={cx("rounded-[8px] border px-2.5 py-2", t.bg, t.line)}>
                <div className="text-[10.5px] font-medium uppercase tracking-[0.06em] text-ink-mute">{label}</div>
                <div className={cx("mt-0.5 flex items-center gap-1.5 text-sm font-semibold", t.fg)}>
                  <Dot tone={levelTone(level)} />
                  {level}
                </div>
              </li>
            );
          })}
        </ul>

        <div>
          <div className="flex flex-wrap items-baseline justify-between gap-x-3">
            <h3 className="eyebrow">
              Why {diag.selected_cell} {diag.rul_adjustment ? "model output" : diag.shap_target.replace(/\s*\(.*\)/, "")} ={" "}
              {rul === null ? "–" : fmt(diag.shap_prediction)} cycles
            </h3>
            <span className="num text-[11px] text-ink-mute">
              TreeSHAP · baseline {fmt(diag.shap_base_value)} → {fmt(diag.shap_prediction)}
            </span>
          </div>
          {diag.rul_adjustment ? (
            <p className="num mt-0.5 text-xs text-ink-mute">
              {diag.rul_adjustment.explanation}. The derating is an assumption outside the SHAP attribution.
            </p>
          ) : null}
          <div className="mt-1.5">
            <ShapChart features={diag.shap_features} />
          </div>
          <div className="num mt-1 flex flex-wrap items-center justify-between gap-2 text-[11px] text-ink-mute">
            <span>
              <span className="text-coral-fg">◀ shortens life</span>
              <span className="mx-2">|</span>
              <span className="text-sage-fg">extends life ▶</span>
            </span>
            <span>
              + {diag.other_features_count} other features: {diag.other_features_shap > 0 ? "+" : diag.other_features_shap < 0 ? "−" : ""}
              {fmt(Math.abs(diag.other_features_shap))} cycles
            </span>
          </div>
        </div>

        <div className="mt-auto flex gap-2.5 rounded-[8px] border border-line bg-canvas px-3 py-2.5">
          <Info size={16} className="mt-0.5 shrink-0 text-ink-mute" aria-hidden />
          <p className="text-[13px] leading-relaxed text-ink-2">{diag.plain_english_summary}</p>
        </div>
      </div>
    </Card>
  );
}
