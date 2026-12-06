"use client";

import { Pause, Play, Printer } from "lucide-react";
import type { ScenarioId } from "@/lib/types";
import { SCENARIOS, cx } from "@/lib/ui";

export function ControlBar({
  step,
  packCycle,
  playing,
  scenario,
  onStep,
  onTogglePlay,
  onScenario,
  onExport,
  disabled,
}: {
  step: number;
  packCycle: number | null;
  playing: boolean;
  scenario: ScenarioId;
  onStep: (s: number) => void;
  onTogglePlay: () => void;
  onScenario: (s: ScenarioId) => void;
  onExport: () => void;
  disabled: boolean;
}) {
  return (
    <div className="card flex flex-wrap items-center gap-x-5 gap-y-3 px-4 py-3">
      <button
        type="button"
        onClick={onTogglePlay}
        disabled={disabled}
        aria-label={playing ? "Pause aging playback" : "Play aging playback"}
        className="flex h-9 w-[92px] items-center justify-center gap-2 rounded-[6px] bg-ink text-[13px] font-medium text-white transition hover:bg-ink-2 active:scale-[0.98] disabled:opacity-40"
      >
        {playing ? <Pause size={15} aria-hidden /> : <Play size={15} aria-hidden />}
        {playing ? "Pause" : "Play"}
      </button>

      <div className="min-w-[240px] flex-1 basis-[300px]">
        <div className="flex items-baseline justify-between">
          <label htmlFor="aging-step" className="eyebrow">
            Aging cycle
          </label>
          <span className="num text-[13px] font-medium text-ink">
            Step {step} <span className="text-ink-faint">/ 100</span>
            <span className="mx-2 text-ink-faint">·</span>
            Cycle {packCycle ?? "–"}
          </span>
        </div>
        <input
          id="aging-step"
          type="range"
          min={0}
          max={100}
          step={1}
          value={step}
          onChange={(e) => onStep(Number(e.target.value))}
          className="scrubber"
          style={{ ["--fill" as string]: `${step}%` }}
          aria-valuetext={`Step ${step} of 100`}
        />
      </div>

      <div role="group" aria-label="Scenario" className="flex flex-wrap gap-1.5">
        {SCENARIOS.map((s) => (
          <button
            key={s.id}
            type="button"
            title={s.hint}
            onClick={() => onScenario(s.id)}
            aria-pressed={scenario === s.id}
            className={cx(
              "rounded-full border px-3.5 py-1.5 text-[13px] font-medium transition-colors",
              scenario === s.id
                ? "border-ink bg-ink text-white"
                : "border-line bg-surface text-ink-2 hover:border-ink-faint hover:bg-canvas",
            )}
          >
            {s.label}
          </button>
        ))}
      </div>

      <button
        type="button"
        onClick={onExport}
        disabled={disabled}
        className="flex h-9 items-center gap-2 rounded-[6px] border border-line bg-surface px-3.5 text-[13px] font-medium text-ink transition hover:bg-canvas active:scale-[0.98] disabled:opacity-40"
      >
        <Printer size={15} aria-hidden />
        Export Inspection Report
      </button>
    </div>
  );
}
