"use client";

import type { Cell } from "@/lib/types";
import { cellTone, cx, fmt, TONE_CLASSES } from "@/lib/ui";
import { Card, CardHeader, Dot } from "./primitives";

export function CellGrid({
  cells,
  selected,
  weakest,
  onSelect,
}: {
  cells: Cell[] | null;
  selected: string;
  weakest: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <Card className="flex h-full flex-col">
      <CardHeader
        title="Cell health · SoH (%)"
        sub="Select a cell to explain its RUL"
        right={
          <div className="flex items-center gap-3 text-[11px] text-ink-mute">
            <span className="flex items-center gap-1.5"><Dot tone="sage" /> Healthy</span>
            <span className="flex items-center gap-1.5"><Dot tone="amber" /> Warning</span>
            <span className="flex items-center gap-1.5"><Dot tone="coral" /> Critical</span>
          </div>
        }
      />
      <div className="grid flex-1 grid-cols-3 gap-2.5 p-4" role="listbox" aria-label="Cells C1 to C12">
        {(cells ?? Array.from({ length: 12 }, () => null)).map((c, i) => {
          if (!c) return <div key={i} className="min-h-[84px] animate-pulseDot rounded-[8px] border border-line bg-canvas" aria-hidden />;
          const tone = cellTone(c.status);
          const t = TONE_CLASSES[tone];
          const isSel = c.cell_id === selected;
          return (
            <button
              key={c.cell_id}
              type="button"
              role="option"
              aria-selected={isSel}
              onClick={() => onSelect(c.cell_id)}
              title={`${c.source_cell}\n${c.reasons.join(" · ") || "Within normal envelope"}`}
              className={cx(
                "relative flex min-h-[84px] flex-col justify-between rounded-[8px] border p-2.5 text-left transition active:scale-[0.98]",
                t.bg,
                t.line,
                isSel ? "outline outline-2 outline-offset-1 outline-ink" : "hover:brightness-[0.98]",
              )}
            >
              <div className="flex items-center justify-between">
                <span className="text-[13px] font-semibold text-ink">{c.cell_id}</span>
                {c.cell_id === weakest ? (
                  <span className="rounded-[4px] border border-line bg-surface px-1.5 text-[9.5px] font-semibold uppercase tracking-[0.06em] text-ink-2">
                    Weakest SoH
                  </span>
                ) : null}
              </div>
              <div className={cx("num text-[26px] font-semibold leading-none", t.fg)}>
                {fmt(c.soh_pct, 1)}
                <span className="ml-0.5 text-sm font-medium">%</span>
              </div>
              <div className="num flex items-center justify-between text-[11px] text-ink-mute">
                <span>RUL {fmt(c.rul_cycles)}</span>
                <span>{fmt(c.resistance_mohm, 1)} mΩ</span>
              </div>
            </button>
          );
        })}
      </div>
    </Card>
  );
}
