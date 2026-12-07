import type { EvaluateResponse } from "@/lib/types";
import { fmt, TONE_CLASSES, cx, type Tone } from "@/lib/ui";
import { Card, Meter } from "./primitives";

function Kpi({
  label,
  value,
  unit,
  tone,
  meter,
  tick,
  caption,
}: {
  label: string;
  value: string;
  unit: string;
  tone: Tone;
  meter: number;
  tick?: number;
  caption: string;
}) {
  return (
    <Card className="animate-rise px-4 py-3.5">
      <div className="eyebrow">{label}</div>
      <div className="mt-1.5 flex items-baseline gap-1.5">
        <span className={cx("num text-[34px] font-semibold leading-none tracking-tight", TONE_CLASSES[tone].fg)}>{value}</span>
        <span className="text-sm text-ink-mute">{unit}</span>
      </div>
      <div className="mt-3">
        <Meter value={meter} tone={tone} tick={tick} label={`${label} gauge`} />
      </div>
      <p className="num mt-2 truncate text-xs text-ink-mute" title={caption}>
        {caption}
      </p>
    </Card>
  );
}

function Skeleton() {
  return <div className="card h-[132px] animate-pulseDot bg-surface" aria-hidden />;
}

export function KpiRow({ data }: { data: EvaluateResponse | null }) {
  if (!data) {
    return (
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} />
        ))}
      </div>
    );
  }
  const { kpis, physics, mission_readiness: m, telemetry } = data;
  const socTone: Tone = kpis.soc_pct >= 50 ? "sage" : kpis.soc_pct >= 25 ? "amber" : "coral";
  const sohTone: Tone = kpis.soh_pct >= 88 ? "sage" : kpis.soh_pct >= 80 ? "amber" : "coral";
  const sopRatio = physics.sop_kw_raw > 0 ? (kpis.sop_kw / physics.sop_kw_raw) * 100 : 0;
  const sopTone: Tone = sopRatio >= 80 ? "sage" : sopRatio >= 50 ? "amber" : "coral";
  const rulTone: Tone = kpis.rul_cycles > 500 ? "sage" : kpis.rul_cycles > 100 ? "amber" : "coral";

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <Kpi
        label="State of Charge"
        value={fmt(kpis.soc_pct, 0)}
        unit="%"
        tone={socTone}
        meter={kpis.soc_pct}
        tick={15}
        caption={`${fmt(m.usable_wh)} Wh usable above 15% reserve`}
      />
      <Kpi
        label="State of Health"
        value={fmt(kpis.soh_pct, 1)}
        unit="%"
        tone={sohTone}
        meter={kpis.soh_pct}
        tick={80}
        caption={`Weakest SoH ${telemetry.weakest_cell} at ${fmt(physics.weakest_soh_pct, 1)}% · EOL 80%`}
      />
      <Kpi
        label="State of Power"
        value={fmt(kpis.sop_kw, 2)}
        unit="kW"
        tone={sopTone}
        meter={sopRatio}
        caption={`Base ${fmt(physics.sop_kw_raw, 2)} kW · temp ×${fmt(physics.derate_temperature, 2)} · resistance ×${fmt(physics.derate_resistance, 2)}`}
      />
      <Kpi
        label="Remaining Useful Life"
        value={fmt(kpis.rul_cycles)}
        unit="cycles"
        tone={rulTone}
        meter={Math.min(100, (kpis.rul_cycles / 1000) * 100)}
        caption={`Weakest-link pack life to 80% SoH · ${physics.limiting_rul_cell}${data.scenario === "cold_altitude" ? " · cold-derated" : ""}`}
      />
    </div>
  );
}
