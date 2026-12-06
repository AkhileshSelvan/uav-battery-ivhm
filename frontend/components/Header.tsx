"use client";

import { Activity } from "lucide-react";
import type { SystemStatus } from "@/lib/types";
import { cx, systemTone } from "@/lib/ui";
import { Badge, Dot } from "./primitives";

export type View = "live" | "xai";

const TABS: { id: View; label: string }[] = [
  { id: "live", label: "Live Monitor" },
  { id: "xai", label: "XAI & Model Metrics" },
];

export function Header({
  view,
  onView,
  status,
  online,
}: {
  view: View;
  onView: (v: View) => void;
  status: SystemStatus | null;
  online: boolean;
}) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
      <div className="flex items-center gap-3">
        <div className="flex h-9 w-9 items-center justify-center rounded-[8px] bg-ink text-white">
          <Activity size={18} strokeWidth={2.25} aria-hidden />
        </div>
        <div>
          <h1 className="text-[17px] font-semibold leading-5 tracking-[0.04em] text-ink">UAV BATTERY IVHM</h1>
          <p className="text-xs text-ink-mute">Integrated Health Monitoring System</p>
        </div>
      </div>

      <nav aria-label="View" className="flex rounded-[8px] border border-line bg-surface p-0.5">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => onView(t.id)}
            aria-pressed={view === t.id}
            className={cx(
              "rounded-[6px] px-4 py-1.5 text-[13px] font-medium transition-colors",
              view === t.id ? "bg-ink text-white" : "text-ink-mute hover:bg-canvas hover:text-ink",
            )}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {online && status ? (
        <Badge tone={systemTone(status)} className="px-3 py-1.5 text-xs">
          <Dot tone={systemTone(status)} pulse />
          SYSTEM ONLINE <span aria-hidden>•</span> {status}
        </Badge>
      ) : (
        <Badge tone="neutral" className="px-3 py-1.5 text-xs">
          <Dot tone={online ? "neutral" : "coral"} />
          {online ? "CONNECTING" : "SYSTEM OFFLINE"}
        </Badge>
      )}
    </header>
  );
}
