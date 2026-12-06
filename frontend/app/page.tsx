"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw, WifiOff } from "lucide-react";
import { API_BASE, evaluatePack, getHealth, getHistory, getReport } from "@/lib/api";
import type { EvaluateResponse, HistoryPoint, ModelReport, ProfileId, ScenarioId } from "@/lib/types";
import { CellGrid } from "@/components/CellGrid";
import { ControlBar } from "@/components/ControlBar";
import { Diagnostics } from "@/components/Diagnostics";
import { Footer } from "@/components/Footer";
import { Header, type View } from "@/components/Header";
import { InspectionReport } from "@/components/InspectionReport";
import { KpiRow } from "@/components/KpiRow";
import { Maintenance } from "@/components/Maintenance";
import { Mission } from "@/components/Mission";
import { ModelMetrics } from "@/components/ModelMetrics";
import { TelemetryRow } from "@/components/TelemetryRow";

const PLAY_INTERVAL_MS = 450;
const RETRY_MS = 3000;

export default function Page() {
  const [view, setView] = useState<View>("live");
  const [step, setStep] = useState(45);
  const [playing, setPlaying] = useState(false);
  const [scenario, setScenario] = useState<ScenarioId>("nominal");
  const [selected, setSelected] = useState("C12");
  const [profile, setProfile] = useState<ProfileId>("standard_patrol");

  const [data, setData] = useState<EvaluateResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retryTick, setRetryTick] = useState(0);
  const [modelsLoaded, setModelsLoaded] = useState(true);

  const [report, setReport] = useState<ModelReport | null>(null);
  const [history, setHistory] = useState<HistoryPoint[] | null>(null);
  const [metricsError, setMetricsError] = useState<string | null>(null);
  const [metricsTick, setMetricsTick] = useState(0);
  const [reportTime, setReportTime] = useState<string | null>(null);

  // Live evaluation: latest request wins; the previous result stays on screen while the next one loads.
  useEffect(() => {
    const ctrl = new AbortController();
    evaluatePack(
      { step, scenario, selected_cell: selected, mission_profile: profile, ambient_temp_c: 25, soc_pct: 75 },
      ctrl.signal,
    )
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((e: unknown) => {
        if (ctrl.signal.aborted) return;
        setError(e instanceof Error ? e.message : String(e));
      });
    return () => ctrl.abort();
  }, [step, scenario, selected, profile, retryTick]);

  // Auto-retry while the backend is unreachable.
  useEffect(() => {
    if (!error) return;
    const t = setTimeout(() => setRetryTick((n) => n + 1), RETRY_MS);
    return () => clearTimeout(t);
  }, [error, retryTick]);

  useEffect(() => {
    getHealth()
      .then((h) => setModelsLoaded(h.models_loaded))
      .catch(() => undefined);
  }, [retryTick]);

  // Aging playback: advance one step per tick, stop at step 100.
  useEffect(() => {
    if (!playing) return;
    if (step >= 100) {
      setPlaying(false);
      return;
    }
    const t = setTimeout(() => setStep((s) => Math.min(100, s + 1)), PLAY_INTERVAL_MS);
    return () => clearTimeout(t);
  }, [playing, step]);

  // Metrics tab data is fetched on first visit.
  useEffect(() => {
    if (view !== "xai" || (report && history)) return;
    const ctrl = new AbortController();
    Promise.all([getReport(ctrl.signal), getHistory("nominal", ctrl.signal)])
      .then(([r, h]) => {
        setReport(r);
        setHistory(h);
        setMetricsError(null);
      })
      .catch((e: unknown) => {
        if (!ctrl.signal.aborted) setMetricsError(e instanceof Error ? e.message : String(e));
      });
    return () => ctrl.abort();
  }, [view, report, history, metricsTick]);

  const togglePlay = useCallback(() => {
    if (playing) {
      setPlaying(false);
      return;
    }
    if (step >= 100) setStep(0);
    setPlaying(true);
  }, [playing, step]);

  const exportReport = useCallback(() => {
    setReportTime(new Date().toLocaleString());
    setTimeout(() => window.print(), 80);
  }, []);

  const offline = error !== null && data === null;
  const status = data ? data.system_status : null;
  const weakest = data ? data.telemetry.weakest_cell : null;

  return (
    <>
      <main className="mx-auto flex w-full max-w-[1680px] flex-col gap-3 px-4 py-4 sm:px-6 print:hidden">
        <Header view={view} onView={setView} status={status} online={!offline} />

        {error ? (
          <div role="alert" className="card flex flex-wrap items-center gap-3 border-coral-line bg-coral-bg px-4 py-3 text-sm text-coral-fg">
            <WifiOff size={16} aria-hidden />
            <span className="flex-1">
              Backend unreachable at <code className="font-mono text-[13px]">{API_BASE}</code>. Start it with{" "}
              <code className="font-mono text-[13px]">uvicorn main:app --port 8000</code> from the backend folder. Retrying every {RETRY_MS / 1000} s.
            </span>
            <button
              type="button"
              onClick={() => setRetryTick((n) => n + 1)}
              className="flex items-center gap-1.5 rounded-[6px] border border-coral-line bg-surface px-3 py-1.5 text-[13px] font-medium text-coral-fg"
            >
              <RefreshCw size={14} aria-hidden /> Retry now
            </button>
          </div>
        ) : null}
        {!modelsLoaded ? (
          <div role="alert" className="card border-amber-line bg-amber-bg px-4 py-3 text-sm text-amber-fg">
            The backend reports that the ML models are not loaded.
          </div>
        ) : null}

        {view === "live" ? (
          <>
            <ControlBar
              step={step}
              packCycle={data?.pack_cycle ?? null}
              playing={playing}
              scenario={scenario}
              onStep={(s) => {
                setPlaying(false);
                setStep(s);
              }}
              onTogglePlay={togglePlay}
              onScenario={setScenario}
              onExport={exportReport}
              disabled={!data}
            />
            <KpiRow data={data} />
            <TelemetryRow data={data} />
            <div className="grid gap-3 xl:grid-cols-[5fr_7fr]">
              <CellGrid cells={data?.cells ?? null} selected={selected} weakest={weakest} onSelect={setSelected} />
              <Diagnostics diag={data?.diagnostics ?? null} rul={data?.cells.find((c) => c.cell_id === selected)?.rul_cycles ?? null} />
            </div>
            <div className="grid gap-3 xl:grid-cols-[5fr_7fr]">
              <Maintenance data={data?.maintenance ?? null} />
              <Mission data={data?.mission_readiness ?? null} profile={profile} onProfile={setProfile} />
            </div>
          </>
        ) : (
          <ModelMetrics
            report={report}
            history={history}
            error={metricsError}
            onRetry={() => {
              setMetricsError(null);
              setMetricsTick((n) => n + 1);
            }}
          />
        )}
        <Footer />
      </main>
      <InspectionReport data={data} generatedAt={reportTime} />
    </>
  );
}
