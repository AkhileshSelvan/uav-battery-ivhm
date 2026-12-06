import { Activity, CircuitBoard, Cable, Plug, ThermometerSnowflake, ThermometerSun, Zap, Crosshair } from "lucide-react";
import type { ReactNode } from "react";
import type { EvaluateResponse } from "@/lib/types";
import { cellTone, fmt, TONE_CLASSES, cx, type Tone } from "@/lib/ui";
import { Dot } from "./primitives";

function Tile({ label, icon, value, unit, tone = "neutral" }: { label: string; icon: ReactNode; value: string; unit?: string; tone?: Tone }) {
  return (
    <div className="card animate-rise px-3.5 py-3">
      <div className="flex items-center justify-between text-ink-faint">
        <span className="eyebrow !text-[10.5px]">{label}</span>
        {icon}
      </div>
      <div className="mt-1.5 flex items-center gap-1.5">
        {tone !== "neutral" ? <Dot tone={tone} /> : null}
        <span className={cx("num text-xl font-semibold leading-6", tone === "neutral" ? "text-ink" : TONE_CLASSES[tone].fg)}>{value}</span>
        {unit ? <span className="text-xs text-ink-mute">{unit}</span> : null}
      </div>
    </div>
  );
}

export function TelemetryRow({ data }: { data: EvaluateResponse | null }) {
  if (!data) {
    return (
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-8">
        {Array.from({ length: 8 }, (_, i) => (
          <div key={i} className="card h-[74px] animate-pulseDot" aria-hidden />
        ))}
      </div>
    );
  }
  const t = data.telemetry;
  const weakest = data.cells.find((c) => c.cell_id === t.weakest_cell);
  const current: Tone = t.current_a >= 25 ? "amber" : "neutral";
  const maxT: Tone = t.max_temp_c >= 55 ? "coral" : t.max_temp_c >= 40 ? "amber" : "neutral";
  const minT: Tone = t.min_temp_c <= -5 ? "coral" : t.min_temp_c <= 5 ? "amber" : "neutral";
  const spread: Tone = t.voltage_spread_mv >= 150 ? "coral" : t.voltage_spread_mv >= 60 ? "amber" : "neutral";

  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-8">
      <Tile label="Pack voltage" icon={<Zap size={15} aria-hidden />} value={fmt(t.pack_voltage_v, 1)} unit="V" />
      <Tile label="Current" icon={<Activity size={15} aria-hidden />} value={fmt(t.current_a, 1)} unit="A" tone={current} />
      <Tile label="Power" icon={<Plug size={15} aria-hidden />} value={fmt(t.power_kw, 2)} unit="kW" />
      <Tile label="Max temp" icon={<ThermometerSun size={15} aria-hidden />} value={fmt(t.max_temp_c, 1)} unit="°C" tone={maxT} />
      <Tile label="Min temp" icon={<ThermometerSnowflake size={15} aria-hidden />} value={fmt(t.min_temp_c, 1)} unit="°C" tone={minT} />
      <Tile label="Voltage spread" icon={<Cable size={15} aria-hidden />} value={fmt(t.voltage_spread_mv, 1)} unit="mV" tone={spread} />
      <Tile label="Cell count" icon={<CircuitBoard size={15} aria-hidden />} value={`${t.cell_count}`} unit="S" />
      <Tile
        label="Weakest cell"
        icon={<Crosshair size={15} aria-hidden />}
        value={t.weakest_cell}
        unit={weakest ? `${fmt(weakest.soh_pct, 1)}%` : undefined}
        tone={weakest ? cellTone(weakest.status) : "neutral"}
      />
    </div>
  );
}
