import type { EvaluateResponse } from "@/lib/types";
import { SCENARIOS, fmt } from "@/lib/ui";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-2.5 break-inside-avoid">
      <h2 className="mb-1 border-b border-black pb-0.5 text-[11px] font-semibold uppercase tracking-[0.08em]">{title}</h2>
      {children}
    </section>
  );
}

/** Print-only inspection report. Hidden on screen; shown by the browser's print stylesheet. */
export function InspectionReport({ data, generatedAt }: { data: EvaluateResponse | null; generatedAt: string | null }) {
  if (!data) return null;
  const scenario = SCENARIOS.find((s) => s.id === data.scenario)?.label ?? data.scenario;
  const d = data.diagnostics;
  const m = data.mission_readiness;
  const t = data.telemetry;
  return (
    <article className="hidden text-[11px] leading-snug text-black print:block [&_table]:leading-tight">
      <header className="flex items-end justify-between border-b-2 border-black pb-2">
        <div>
          <h1 className="text-lg font-semibold tracking-wide">UAV BATTERY IVHM · INSPECTION REPORT</h1>
          <p>12S UAV pack digital twin · KIT Li-ion Aging Dataset v2 · LightGBM + TreeSHAP</p>
        </div>
        <div className="text-right">
          <p>Generated {generatedAt ?? ""}</p>
          <p className="font-semibold">System status: {data.system_status}</p>
        </div>
      </header>

      <Section title="Operating point">
        <p>
          Scenario <b>{scenario}</b> · aging step {data.step}/100 (pack cycle {data.pack_cycle}) · ambient {fmt(data.ambient_temp_c, 0)} °C · mission profile {m.label}
        </p>
      </Section>

      <Section title="Pack key indicators">
        <table className="w-full border-collapse">
          <tbody>
            <tr>
              <td>State of charge <b>{fmt(data.kpis.soc_pct, 0)}%</b></td>
              <td>State of health <b>{fmt(data.kpis.soh_pct, 1)}%</b></td>
              <td>State of power <b>{fmt(data.kpis.sop_kw, 2)} kW</b></td>
              <td>Remaining useful life <b>{fmt(data.kpis.rul_cycles)} cycles</b></td>
            </tr>
            <tr>
              <td>Pack voltage {fmt(t.pack_voltage_v, 1)} V</td>
              <td>Current {fmt(t.current_a, 1)} A</td>
              <td>Temp {fmt(t.min_temp_c, 1)} to {fmt(t.max_temp_c, 1)} °C</td>
              <td>Voltage spread {fmt(t.voltage_spread_mv, 1)} mV</td>
            </tr>
          </tbody>
        </table>
      </Section>

      <Section title="Cell health">
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="border-b border-black">
              {["Cell", "Source cell", "SoH %", "RUL cycles", "Voltage V", "Temp °C", "Resistance mΩ", "Status"].map((h) => (
                <th key={h} className="py-px pr-2 font-semibold">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.cells.map((c) => (
              <tr key={c.cell_id} className="border-b border-neutral-300">
                <td className="py-px pr-2 font-semibold">{c.cell_id}</td>
                <td className="pr-2">{c.source_cell}</td>
                <td className="pr-2">{fmt(c.soh_pct, 1)}</td>
                <td className="pr-2">{fmt(c.rul_cycles)}</td>
                <td className="pr-2">{fmt(c.voltage_v, 3)}</td>
                <td className="pr-2">{fmt(c.temp_c, 1)}</td>
                <td className="pr-2">{fmt(c.resistance_mohm, 2)}</td>
                <td className="uppercase">{c.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>

      <Section title={`Diagnostics · ${d.selected_cell}`}>
        <p className="font-semibold">{d.headline}</p>
        {d.status_note ? <p>{d.status_note}</p> : null}
        {d.rul_adjustment ? (
          <p>{d.rul_adjustment.explanation}. The derating is an engineering assumption.</p>
        ) : null}
        <p className="mt-1">
          Resistance growth {d.indicators.resistance_growth} · Capacity fade {d.indicators.capacity_fade} · Voltage deviation{" "}
          {d.indicators.voltage_deviation} · Temperature trend {d.indicators.temperature_trend}
        </p>
        <table className="mt-1.5 w-full border-collapse text-left">
          <thead>
            <tr className="border-b border-black">
              <th className="py-px font-semibold">TreeSHAP feature (RUL)</th>
              <th className="font-semibold">Value</th>
              <th className="font-semibold">Contribution (cycles)</th>
            </tr>
          </thead>
          <tbody>
            {d.shap_features.map((f) => (
              <tr key={f.feature} className="border-b border-neutral-300">
                <td className="py-px">{f.label}</td>
                <td>{fmt(f.value, 3)}</td>
                <td>{f.shap_value > 0 ? "+" : ""}{fmt(f.shap_value, 1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-1.5">{d.plain_english_summary}</p>
      </Section>

      <Section title={`Predictive maintenance · ${data.maintenance.status} (priority ${data.maintenance.priority})`}>
        <ul className="list-disc pl-4">
          {data.maintenance.actions.map((a, i) => (
            <li key={i}>{a}</li>
          ))}
        </ul>
      </Section>

      <Section title="Mission readiness">
        <p>
          <b>{m.verdict}</b> for {m.label}: {m.safe_margin_pct < 0 ? "deficit" : "safe margin"} {fmt(Math.abs(m.safe_margin_pct), 0)}% · limiting factor: {m.limiting_factor}
        </p>
        <p className="mt-1">
          All profiles: {m.profiles.map((p) => `${p.label} ${p.verdict} (${fmt(p.safe_margin_pct, 0)}%)`).join(" · ")}
        </p>
      </Section>

      <footer className="mt-2.5 break-inside-avoid border-t border-black pt-1 text-[10px]">
        Model-estimated health values. Verify against measured pulse-resistance and capacity checks before any airworthiness decision.
      </footer>
    </article>
  );
}
