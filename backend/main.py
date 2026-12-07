"""FastAPI server for the UAV Battery IVHM dashboard (http://localhost:8000).

Run:  uvicorn main:app --host 127.0.0.1 --port 8000     (from the /backend folder)
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field

from engine import Engine

DATASET_NAME = "KIT Li-ion Battery Aging v2"
ScenarioName = Literal["nominal", "c12_anomaly", "thermal_stress", "cold_altitude"]
ProfileName = Literal["short_recon", "standard_patrol", "heavy_payload"]


# ------------------------------------------------------------------ request / response schemas
class EvaluateRequest(BaseModel):
    step: int = Field(45, ge=0, le=100, description="Aging step 0 (fresh) .. 100 (aged)")
    scenario: ScenarioName = "nominal"
    selected_cell: str | None = Field(None, pattern=r"^C(1[0-2]|[1-9])$", description="C1..C12; default = weakest cell")
    mission_profile: ProfileName = "standard_patrol"
    ambient_temp_c: float = Field(25.0, ge=-40.0, le=60.0)
    soc_pct: float = Field(75.0, ge=0.0, le=100.0)


class _Open(BaseModel):
    model_config = ConfigDict(extra="allow")  # responses may carry extra, additive fields


class Health(BaseModel):
    status: str
    models_loaded: bool
    dataset: str


class Kpis(_Open):
    soc_pct: float
    soh_pct: float
    sop_kw: float
    rul_cycles: int


class Telemetry(_Open):
    pack_voltage_v: float
    current_a: float
    power_kw: float
    max_temp_c: float
    min_temp_c: float
    voltage_spread_mv: float
    cell_count: int
    weakest_cell: str


class Cell(_Open):
    cell_id: str
    source_cell: str
    soh_pct: float
    rul_cycles: int
    voltage_v: float
    temp_c: float
    resistance_mohm: float
    status: Literal["healthy", "warning", "critical"]


class Indicators(BaseModel):
    resistance_growth: Literal["Low", "Medium", "High"]
    capacity_fade: Literal["Low", "Medium", "High"]
    voltage_deviation: Literal["Low", "Medium", "High"]
    temperature_trend: Literal["Low", "Medium", "High"]


class ShapFeature(BaseModel):
    feature: str
    label: str
    value: float
    shap_value: float
    direction: Literal["negative", "positive"]


class Diagnostics(_Open):
    headline: str
    severity: Literal["normal", "warning", "critical"]
    indicators: Indicators
    shap_target: str
    shap_base_value: float
    shap_prediction: float
    shap_features: list[ShapFeature]
    plain_english_summary: str


class Maintenance(BaseModel):
    status: Literal["Normal", "Inspection advised", "Thermal conditioning", "Immediate service"]
    priority: Literal["low", "medium", "high"]
    actions: list[str]


class MissionReadiness(_Open):
    verdict: Literal["READY", "REVIEW REQUIRED", "NO-GO"]
    safe_margin_pct: float
    limiting_factor: str
    summary: str


class EvaluateResponse(_Open):
    system_status: Literal["SAFE", "WARNING", "CRITICAL"]
    kpis: Kpis
    telemetry: Telemetry
    cells: list[Cell]
    diagnostics: Diagnostics
    maintenance: Maintenance
    mission_readiness: MissionReadiness


class HistoryPoint(BaseModel):
    step: int
    pack_cycle: int
    pack_soh_pct: float
    weakest_soh_pct: float
    pack_rul_cycles: int
    max_resistance_mohm: float
    voltage_spread_mv: float


# ------------------------------------------------------------------ app
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Load all 5 artifacts and build shap.TreeExplainer(rul_model) once at startup.
    app.state.engine = Engine()
    yield


app = FastAPI(title="UAV Battery IVHM API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


def _engine(request: Request) -> Engine:
    return request.app.state.engine


@app.get("/api/health", response_model=Health)
def health(request: Request) -> dict[str, Any]:
    return {"status": "ok", "models_loaded": _engine(request).models_loaded, "dataset": DATASET_NAME}


@app.get("/api/model/report")
def model_report(request: Request) -> dict[str, Any]:
    return _engine(request).report


@app.get("/api/pack/history", response_model=list[HistoryPoint])
def pack_history(request: Request, scenario: ScenarioName = "nominal") -> list[dict[str, Any]]:
    return _engine(request).history(scenario)


@app.post("/api/pack/evaluate", response_model=EvaluateResponse)
def pack_evaluate(request: Request, body: EvaluateRequest) -> dict[str, Any]:
    return _engine(request).evaluate(
        step=body.step,
        scenario=body.scenario,
        selected_cell=body.selected_cell,
        mission_profile=body.mission_profile,
        ambient_temp_c=body.ambient_temp_c,
        soc_pct=body.soc_pct,
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=False)
