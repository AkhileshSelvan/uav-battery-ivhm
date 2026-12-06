"use client";

import { Bar, BarChart, CartesianGrid, Cell as BarCell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { ShapFeature } from "@/lib/types";
import { fmt, truncate } from "@/lib/ui";

const CORAL = "#D9695F";
const SAGE = "#6B9B76";

const shortLabel = (label: string) => truncate(label.replace(/\s*\([^)]*\)\s*$/, ""), 30);
const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${fmt(Math.abs(v), 0)}`;

interface Row extends ShapFeature {
  short: string;
}

function ShapTooltip({ active, payload }: { active?: boolean; payload?: { payload: Row }[] }) {
  if (!active || !payload?.length) return null;
  const r = payload[0].payload;
  return (
    <div className="max-w-[260px] rounded-[8px] border border-line bg-surface px-3 py-2 text-xs">
      <div className="font-medium text-ink">{r.label}</div>
      <div className="num mt-1 text-ink-mute">Value {fmt(r.value, 4)}</div>
      <div className="num font-semibold" style={{ color: r.shap_value < 0 ? "#9F2F2D" : "#346538" }}>
        {signed(r.shap_value)} cycles {r.shap_value < 0 ? "(shortens life)" : "(extends life)"}
      </div>
    </div>
  );
}

export function ShapChart({ features }: { features: ShapFeature[] }) {
  const rows: Row[] = features.map((f) => ({ ...f, short: shortLabel(f.label) }));
  const peak = Math.max(1, ...rows.map((r) => Math.abs(r.shap_value)));
  const bound = Math.ceil((peak * 1.15) / 50) * 50;
  const height = rows.length * 29 + 34;

  // Category tick: truncated feature label followed by its signed SHAP value.
  const Tick = ({ x, y, index }: { x?: number; y?: number; index?: number }) => {
    const r = rows[index ?? 0];
    if (!r || x === undefined || y === undefined) return null;
    return (
      <text x={x - 4} y={y} dy={4} textAnchor="end" fontSize={11.5} fill="#2F3437">
        {r.short}
        <tspan dx={8} fontWeight={600} fill={r.shap_value < 0 ? "#9F2F2D" : "#346538"}>
          {signed(r.shap_value)}
        </tspan>
      </text>
    );
  };

  return (
    <div className="w-full" style={{ height }} role="img" aria-label="Diverging bar chart of TreeSHAP contributions to remaining useful life">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} layout="vertical" margin={{ top: 2, right: 14, bottom: 2, left: 4 }} barCategoryGap={5}>
          <CartesianGrid horizontal={false} stroke="#EAEAEA" />
          <XAxis
            type="number"
            domain={[-bound, bound]}
            tick={{ fontSize: 10.5, fill: "#787774" }}
            tickFormatter={(v: number) => fmt(v, 0)}
            axisLine={{ stroke: "#EAEAEA" }}
            tickLine={false}
          />
          <YAxis type="category" dataKey="short" width={252} tick={<Tick />} axisLine={false} tickLine={false} interval={0} />
          <ReferenceLine x={0} stroke="#111111" strokeWidth={1} />
          <Tooltip content={<ShapTooltip />} cursor={{ fill: "#F7F6F3" }} />
          <Bar dataKey="shap_value" radius={2} maxBarSize={16} animationDuration={450}>
            {rows.map((r) => (
              <BarCell key={r.feature} fill={r.shap_value < 0 ? CORAL : SAGE} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
