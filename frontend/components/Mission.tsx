"use client";

import { CircleAlert, Plane } from "lucide-react";
import type { MissionReadiness, ProfileId } from "@/lib/types";
import { PROFILES, TONE_CLASSES, cx, fmt, verdictTone } from "@/lib/ui";
import { Badge, Card, CardHeader, Dot, Meter } from "./primitives";

// A negative margin is a shortfall against demand, so say so rather than print a negative "margin".
const marginText = (pct: number, kind: string) =>
  pct < 0 ? `${fmt(-pct, 0)}% ${kind} deficit` : `${fmt(pct, 0)}% ${kind} margin`;

function Stat({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="rounded-[8px] border border-line bg-canvas px-3 py-2">
      <div className="text-[10.5px] font-medium uppercase tracking-[0.06em] text-ink-mute">{label}</div>
      <div className="num text-[15px] font-semibold text-ink">{value}</div>
      <div className="num text-[11px] text-ink-mute">{sub}</div>
    </div>
  );
}

export function Mission({
  data,
  profile,
  onProfile,
}: {
  data: MissionReadiness | null;
  profile: ProfileId;
  onProfile: (p: ProfileId) => void;
}) {
  const tone = data ? verdictTone(data.verdict) : "neutral";
  return (
    <Card className="flex h-full flex-col">
      <CardHeader
        title="Mission readiness"
        right={
          data ? (
            <Badge tone={tone} className="px-3 py-1 text-xs">
              <Plane size={13} aria-hidden />
              {data.verdict}
            </Badge>
          ) : null
        }
      />
      <div className="flex flex-1 flex-col gap-3.5 p-4">
        <div role="group" aria-label="Mission profile" className="flex w-fit flex-wrap rounded-[8px] border border-line bg-surface p-0.5">
          {PROFILES.map((p) => {
            const summary = data?.profiles.find((x) => x.profile === p.id);
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => onProfile(p.id)}
                aria-pressed={profile === p.id}
                className={cx(
                  "flex items-center gap-2 rounded-md px-3.5 py-1.5 text-[13px] font-medium transition-colors",
                  profile === p.id ? "bg-ink text-white" : "text-ink-mute hover:bg-canvas hover:text-ink",
                )}
                title={summary ? `${summary.verdict} · ${summary.duration_min} min, ${summary.avg_kw} kW avg / ${summary.peak_kw} kW peak` : undefined}
              >
                {summary ? <Dot tone={verdictTone(summary.verdict)} /> : null}
                {p.label}
              </button>
            );
          })}
        </div>

        {data ? (
          <>
            <div>
              <div className="mb-1.5 flex items-baseline justify-between">
                <span className="eyebrow">
                  {data.safe_margin_pct < 0 ? "Power / endurance deficit (share of demand)" : "Safe power / endurance margin"}
                </span>
                <span className={cx("num text-xl font-semibold", TONE_CLASSES[tone].fg)}>
                  {data.safe_margin_pct < 0 ? "−" : ""}
                  {fmt(Math.abs(data.safe_margin_pct), 0)}%
                </span>
              </div>
              <Meter value={Math.max(0, data.safe_margin_pct)} tone={tone} tick={25} label="Safe margin" />
              <div className="num mt-1 flex justify-between text-[10.5px] text-ink-faint">
                <span>0%</span>
                <span>25% READY threshold</span>
                <span>100%</span>
              </div>
            </div>

            <div className={cx("flex gap-2.5 rounded-[8px] border px-3 py-2.5", TONE_CLASSES[tone].bg, TONE_CLASSES[tone].line)}>
              <CircleAlert size={16} className={cx("mt-0.5 shrink-0", TONE_CLASSES[tone].fg)} aria-hidden />
              <div>
                <div className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-ink-mute">Limiting factor</div>
                <p className="text-[13px] leading-relaxed text-ink">{data.limiting_factor}</p>
              </div>
            </div>

            <div className="grid grid-cols-3 gap-2">
              <Stat label="Endurance" value={`${data.duration_min} min`} sub={`${fmt(data.required_wh)} Wh needed`} />
              <Stat label="Usable energy" value={`${fmt(data.usable_wh)} Wh`} sub={marginText(data.energy_margin_pct, "energy")} />
              <Stat label="Peak vs SoP" value={`${fmt(data.peak_kw, 1)} / ${fmt(data.sop_kw, 1)} kW`} sub={marginText(data.power_margin_pct, "power")} />
            </div>

            <p className="mt-auto text-[13px] leading-relaxed text-ink-mute">{data.summary}</p>
          </>
        ) : (
          <div className="h-44 animate-pulseDot rounded-[8px] bg-canvas" aria-hidden />
        )}
      </div>
    </Card>
  );
}
