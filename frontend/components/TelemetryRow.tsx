import type { EvaluateResponse } from "@/lib/types";
import { cellTone, fmt, TONE_CLASSES, cx, type Tone } from "@/lib/ui";
import { Dot } from "./primitives";

function Tile({ label, value, unit, tone = "neutral" }: { label: string; value: string; unit?: string; tone?: Tone }) {
  return (
    <div className="card animate-rise px-3.5 py-3">
      <div className="eyebrow !text-[10.5px]">{label}</div>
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
      <Tile label="Pack voltage" value={fmt(t.pack_voltage_v, 1)} unit="V" />
      <Tile label="Current" value={fmt(t.current_a, 1)} unit="A" tone={current} />
      <Tile label="Power" value={fmt(t.power_kw, 2)} unit="kW" />
      <Tile label="Max temp" value={fmt(t.max_temp_c, 1)} unit="°C" tone={maxT} />
      <Tile label="Min temp" value={fmt(t.min_temp_c, 1)} unit="°C" tone={minT} />
      <Tile label="Voltage spread" value={fmt(t.voltage_spread_mv, 1)} unit="mV" tone={spread} />
      <Tile label="Cell count" value={`${t.cell_count}`} unit="S" />
      <Tile
        label="Weakest SoH"
        value={t.weakest_cell}
        unit={weakest ? `${fmt(weakest.soh_pct, 1)}%` : undefined}
        tone={weakest ? cellTone(weakest.status) : "neutral"}
      />
    </div>
  );
}
