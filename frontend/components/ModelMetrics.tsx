"use client";

import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { HistoryPoint, Metric, ModelReport } from "@/lib/types";
import { cx, featureLabel, fmt } from "@/lib/ui";
import { Badge, Card, CardHeader } from "./primitives";

const INK = "#111111";
const SAGE = "#6B9B76";
const CORAL = "#D9695F";
const BLUE = "#1F6C9F";
const AXIS = { fontSize: 11, fill: "#787774" };
const TOOLTIP_STYLE = { border: "1px solid #EAEAEA", borderRadius: 8, fontSize: 12, boxShadow: "none" };

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="card px-4 py-3">
      <div className="eyebrow">{label}</div>
      <div className="num mt-1 text-[22px] font-semibold leading-7 text-ink">{value}</div>
      {sub ? <div className="num text-xs text-ink-mute">{sub}</div> : null}
    </div>
  );
}

// Plain SVG text: the default Recharts tick word-wraps labels that contain spaces.
function FeatureTick({ x, y, payload }: { x: number | string; y: number | string; payload: { value: string } }) {
  return (
    <text x={x} y={y} dy={4} textAnchor="end" fontSize={11.5} fill="#2F3437">
      {payload.value}
    </text>
  );
}

function GlobalShap({ report }: { report: ModelReport }) {
  const [target, setTarget] = useState<"rul_cycles" | "soh_pct">("rul_cycles");
  const rows = useMemo(
    () =>
      report.global_shap_by_target[target].slice(0, 12).map((r) => ({
        ...r,
        short: featureLabel(r.feature, r.label),
      })),
    [report, target],
  );
  const unit = target === "rul_cycles" ? "cycles" : "SoH pts";
  return (
    <Card className="flex h-full flex-col">
      <CardHeader
        title="Global SHAP feature importance"
        sub={`Mean |SHAP| over ${fmt(report.shap_rows)} held-out rows · top 12 of ${report.global_shap_by_target[target].length}`}
        right={
          <div role="group" aria-label="SHAP target" className="flex rounded-[8px] border border-line p-0.5">
            {(["rul_cycles", "soh_pct"] as const).map((t) => (
              <button
                key={t}
                type="button"
                aria-pressed={target === t}
                onClick={() => setTarget(t)}
                className={cx(
                  "rounded-[6px] px-3 py-1 text-xs font-medium",
                  target === t ? "bg-ink text-white" : "text-ink-mute hover:bg-canvas",
                )}
              >
                {t === "rul_cycles" ? "RUL" : "SoH"}
              </button>
            ))}
          </div>
        }
      />
      <div className="h-[410px] p-3">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 24, bottom: 4, left: 4 }} barCategoryGap={6}>
            <CartesianGrid horizontal={false} stroke="#EAEAEA" />
            <XAxis type="number" tick={AXIS} axisLine={{ stroke: "#EAEAEA" }} tickLine={false} tickFormatter={(v: number) => fmt(v, v < 10 ? 1 : 0)} />
            <YAxis type="category" dataKey="short" width={136} tick={FeatureTick} axisLine={false} tickLine={false} interval={0} />
            <Tooltip
              cursor={{ fill: "#F7F6F3" }}
              contentStyle={TOOLTIP_STYLE}
              formatter={(v) => [`${fmt(Number(v), 2)} ${unit}`, "Mean |SHAP|"]}
              labelFormatter={(_, p) => (p?.[0]?.payload as { label: string } | undefined)?.label ?? ""}
            />
            <Bar dataKey="mean_abs_shap" fill={INK} radius={2} maxBarSize={16} animationDuration={450} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Card>
  );
}

const METRIC_COLS: { key: keyof Metric; label: string; best: "min" | "max" }[] = [
  { key: "rmse", label: "RMSE", best: "min" },
  { key: "mae", label: "MAE", best: "min" },
  { key: "r2", label: "R²", best: "max" },
];

function ComparisonTable({ report }: { report: ModelReport }) {
  const rows = report.model_comparison;
  const best = (target: "soh_pct" | "rul_cycles", key: keyof Metric, mode: "min" | "max") => {
    const vals = rows.map((r) => r[target][key]);
    return mode === "min" ? Math.min(...vals) : Math.max(...vals);
  };
  const cell = (target: "soh_pct" | "rul_cycles", key: keyof Metric, mode: "min" | "max", v: number) => (
    <td
      key={`${target}-${key}`}
      className={cx("num px-3 py-2.5 text-right", v === best(target, key, mode) ? "bg-sage-bg font-semibold text-sage-fg" : "text-ink-2")}
    >
      {key === "r2" ? fmt(v, 3) : fmt(v, target === "soh_pct" ? 2 : 1)}
    </td>
  );
  return (
    <Card>
      <CardHeader title="Model accuracy comparison" sub="Held-out test cells (split by cell ID, no leakage) · best per column highlighted" />
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] border-collapse text-[13px]">
          <thead>
            <tr className="border-b border-line text-[11px] uppercase tracking-[0.06em] text-ink-mute">
              <th rowSpan={2} className="px-3 py-2 text-left font-semibold">Model</th>
              <th colSpan={3} className="border-l border-line px-3 py-2 text-center font-semibold">SoH (%)</th>
              <th colSpan={3} className="border-l border-line px-3 py-2 text-center font-semibold">RUL (cycles)</th>
            </tr>
            <tr className="border-b border-line text-[11px] uppercase tracking-[0.06em] text-ink-mute">
              {[0, 1].flatMap((g) =>
                METRIC_COLS.map((c, i) => (
                  <th key={`${g}-${c.key}`} className={cx("px-3 py-1.5 text-right font-medium", g === 1 && i === 0 && "")}>
                    {c.label}
                  </th>
                )),
              )}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.model} className="border-b border-line last:border-0">
                <td className="px-3 py-2.5 font-medium text-ink">
                  {r.model === "GRU" ? "GRU / MLP" : r.model}
                  {r.model === "LightGBM" ? <Badge tone="sage" className="ml-2">Deployed</Badge> : null}
                </td>
                {METRIC_COLS.map((c) => cell("soh_pct", c.key, c.best, r.soh_pct[c.key]))}
                {METRIC_COLS.map((c) => cell("rul_cycles", c.key, c.best, r.rul_cycles[c.key]))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="border-t border-line px-4 py-2.5 text-xs leading-relaxed text-ink-mute">
        LightGBM is deployed because its RUL error near end-of-life is the one that matters operationally: held-out
        post-EOL MAE is {fmt(report.rul_diagnostics.held_out_post_eol.mae_cycles, 1)} cycles with{" "}
        {fmt(report.rul_diagnostics.held_out_post_eol.fraction_within_20_cycles * 100, 0)}% of predictions within ±20 cycles
        (RUL target scale: {report.rul_diagnostics.target_scale}).
      </p>
    </Card>
  );
}

function Trajectory({ history }: { history: HistoryPoint[] }) {
  return (
    <Card className="flex h-full flex-col">
      <CardHeader title="Pack degradation trajectory" sub="12S pack, nominal scenario · SoH and RUL across 500 operating cycles" />
      <div className="h-[330px] p-3">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={history} margin={{ top: 8, right: 8, bottom: 4, left: 0 }}>
            <CartesianGrid stroke="#EAEAEA" vertical={false} />
            <XAxis dataKey="pack_cycle" tick={AXIS} minTickGap={40} axisLine={{ stroke: "#EAEAEA" }} tickLine={false} label={{ value: "Pack cycle", position: "insideBottom", offset: -2, style: AXIS }} height={36} />
            <YAxis yAxisId="soh" domain={[70, 100]} tick={AXIS} axisLine={false} tickLine={false} width={40} tickFormatter={(v: number) => `${v}%`} />
            <YAxis yAxisId="rul" orientation="right" tick={AXIS} axisLine={false} tickLine={false} width={46} tickFormatter={(v: number) => fmt(v)} />
            <ReferenceLine yAxisId="soh" y={80} stroke={CORAL} strokeDasharray="4 4" label={{ value: "EOL 80%", position: "insideBottomLeft", style: { ...AXIS, fill: "#9F2F2D" } }} />
            <Tooltip contentStyle={TOOLTIP_STYLE} labelFormatter={(c) => `Cycle ${c}`} formatter={(v, n) => [String(n).includes("RUL") ? `${fmt(Number(v))} cycles` : `${fmt(Number(v), 1)}%`, String(n)]} />
            <Legend verticalAlign="top" height={28} iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
            <Line yAxisId="soh" type="monotone" dataKey="pack_soh_pct" name="Pack SoH (mean)" stroke={INK} strokeWidth={2} dot={false} />
            <Line yAxisId="soh" type="monotone" dataKey="weakest_soh_pct" name="Weakest-cell SoH" stroke={CORAL} strokeWidth={2} dot={false} />
            <Line yAxisId="rul" type="monotone" dataKey="pack_rul_cycles" name="Pack RUL (weakest link)" stroke={BLUE} strokeWidth={2} strokeDasharray="5 3" dot={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </Card>
  );
}

function ActualVsPredicted({ report }: { report: ModelReport }) {
  const [idx, setIdx] = useState(0);
  const series = report.actual_vs_predicted;
  const sel = series[Math.min(idx, series.length - 1)];
  const mae = useMemo(
    () => sel.points.reduce((a, p) => a + Math.abs(p.predicted_rul_cycles - p.actual_rul_cycles), 0) / sel.points.length,
    [sel],
  );
  const { bias, postEolMae } = useMemo(() => {
    const err = sel.points.map((p) => p.predicted_rul_cycles - p.actual_rul_cycles);
    const post = err.filter((_, i) => sel.points[i].actual_rul_cycles === 0);
    return {
      bias: err.reduce((a, e) => a + e, 0) / err.length,
      postEolMae: post.length ? post.reduce((a, e) => a + Math.abs(e), 0) / post.length : null,
    };
  }, [sel]);
  const pooled = report.rul_diagnostics.held_out_post_eol.mae_cycles;
  return (
    <Card className="flex h-full flex-col">
      <CardHeader
        title="Actual vs predicted RUL"
        sub={`Held-out KIT test cell ${sel.cell_id} · ${sel.points.length} observations · MAE ${fmt(mae, 0)} cycles`}
        right={
          <div role="group" aria-label="Held-out cell" className="flex rounded-[8px] border border-line p-0.5">
            {series.map((s, i) => (
              <button
                key={s.cell_id}
                type="button"
                aria-pressed={idx === i}
                onClick={() => setIdx(i)}
                className={cx("num rounded-[6px] px-2.5 py-1 text-xs font-medium", idx === i ? "bg-ink text-white" : "text-ink-mute hover:bg-canvas")}
              >
                {s.cell_id}
              </button>
            ))}
          </div>
        }
      />
      <p className="num px-4 pt-2 text-xs text-ink-mute">
        Whole-life MAE for this cell (mean bias {bias > 0 ? "+" : ""}
        {fmt(bias)}
        {postEolMae === null ? "" : `, ${fmt(postEolMae)} after EOL`}); the {fmt(pooled, 1)}-cycle figure pools post-EOL rows of all held-out cells.
      </p>
      <div className="h-[330px] p-3">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={sel.points} margin={{ top: 8, right: 12, bottom: 4, left: 0 }}>
            <CartesianGrid stroke="#EAEAEA" vertical={false} />
            <XAxis dataKey="cycle" type="number" domain={["dataMin", "dataMax"]} tick={AXIS} axisLine={{ stroke: "#EAEAEA" }} tickLine={false} height={36} label={{ value: "Operating cycle", position: "insideBottom", offset: -2, style: AXIS }} />
            <YAxis tick={AXIS} axisLine={false} tickLine={false} width={48} tickFormatter={(v: number) => fmt(v)} />
            <Tooltip contentStyle={TOOLTIP_STYLE} labelFormatter={(c) => `Cycle ${c}`} formatter={(v, n) => [`${fmt(Number(v))} cycles`, String(n)]} />
            <Legend verticalAlign="top" height={28} iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
            <Line type="monotone" dataKey="actual_rul_cycles" name="Actual RUL" stroke={INK} strokeWidth={2} dot={false} isAnimationActive={false} />
            <Line type="monotone" dataKey="predicted_rul_cycles" name="Predicted RUL" stroke={SAGE} strokeWidth={2} strokeDasharray="5 3" dot={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </Card>
  );
}

export function ModelMetrics({
  report,
  history,
  error,
  onRetry,
}: {
  report: ModelReport | null;
  history: HistoryPoint[] | null;
  error: string | null;
  onRetry: () => void;
}) {
  if (error) {
    return (
      <Card className="p-6">
        <p className="text-sm text-coral-fg">Could not load model metrics: {error}</p>
        <button type="button" onClick={onRetry} className="mt-3 rounded-[6px] bg-ink px-3.5 py-2 text-[13px] font-medium text-white">
          Retry
        </button>
      </Card>
    );
  }
  if (!report || !history) {
    return <div className="card h-[520px] animate-pulseDot" aria-hidden />;
  }
  const d = report.dataset;
  const post = report.rul_diagnostics.held_out_post_eol;
  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="KIT cells" value={fmt(d.cell_count)} sub={`${fmt(d.eoc_files)} EOC + ${fmt(d.pulse_files)} pulse files`} />
        <Stat label="Training rows" value={fmt(d.train_rows)} sub={`${fmt(d.train_cells.length)} cells`} />
        <Stat label="Held-out rows" value={fmt(d.test_rows)} sub={`${fmt(d.test_cells.length)} cells · ${d.split_method}`} />
        <Stat label="Right-censored" value={fmt(d.right_censored_cells.length)} sub="cells never reach 80% SoH" />
        <Stat label="Post-EOL RUL MAE" value={`${fmt(post.mae_cycles, 1)}`} sub="cycles, held-out cells" />
        <Stat label="Within ±20 cycles" value={`${fmt(post.fraction_within_20_cycles * 100, 0)}%`} sub={`${fmt(post.rows)} post-EOL rows`} />
      </div>
      <div className="grid gap-3 xl:grid-cols-[7fr_6fr]">
        <GlobalShap report={report} />
        <div className="flex flex-col gap-3">
          <ComparisonTable report={report} />
        </div>
      </div>
      <div className="grid gap-3 xl:grid-cols-2">
        <Trajectory history={history} />
        <ActualVsPredicted report={report} />
      </div>
    </div>
  );
}
