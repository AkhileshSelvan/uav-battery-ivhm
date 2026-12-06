import type { EvaluateRequest, EvaluateResponse, Health, HistoryPoint, ModelReport, ScenarioId } from "./types";

export const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) {
    let detail = "";
    try {
      detail = JSON.stringify(await res.json());
    } catch {
      /* body was not JSON */
    }
    throw new Error(`${res.status} ${res.statusText} ${detail}`.trim());
  }
  return (await res.json()) as T;
}

export const getHealth = (signal?: AbortSignal) => request<Health>("/api/health", { signal });

export const getReport = (signal?: AbortSignal) => request<ModelReport>("/api/model/report", { signal });

export const getHistory = (scenario: ScenarioId, signal?: AbortSignal) =>
  request<HistoryPoint[]>(`/api/pack/history?scenario=${scenario}`, { signal });

export const evaluatePack = (body: EvaluateRequest, signal?: AbortSignal) =>
  request<EvaluateResponse>("/api/pack/evaluate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
