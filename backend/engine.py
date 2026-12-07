"""UAV Battery IVHM inference + 12S pack digital-twin engine.

Everything the API returns is computed live from the five artifacts produced by /ml:

  soh_model.joblib / rul_model.joblib   LightGBM regressors (real predictions)
  feature_metadata.json                 exact feature names + labels
  pack_trajectories.json                12 real KIT cells mapped to C1..C12, 101 aging steps
  model_report.json                     offline evaluation (served verbatim)

RUL explanations come from a real ``shap.TreeExplainer`` over the RUL model, evaluated
per request. Scenarios never replace model outputs: they perturb the *causal input
features* of the real trajectory (resistance, resistance ratio / growth / delta,
discharge voltage drop, voltage, temperature, thermal/rate stress) and the models
and TreeSHAP react to them.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

import joblib  # /ml writes these artifacts locally in this repo; only trusted files are loaded.
import numpy as np
import pandas as pd
import shap

ROOT = Path(__file__).resolve().parent.parent
ARTIFACT_DIR = Path(os.environ.get("IVHM_ARTIFACT_DIR", ROOT / "ml" / "artifacts"))

# --------------------------------------------------------------------------------------
# 12S pack digital-twin configuration (documented engineering assumptions)
# --------------------------------------------------------------------------------------
N_SERIES = 12              # 12S, cells C1..C12 are the 12 series positions
N_PARALLEL = 20            # each series position is a 20-cell parallel group (12S20P, ~2.5 kWh)
V_NOM_CELL = 3.65          # V, nominal cell voltage used for energy
V_CUT_CELL = 3.00          # V, discharge cut-off used for the voltage-limited power
I_LIMIT_C = 3.0            # continuous discharge limit of the cells (C)
BUSBAR_MOHM = 0.4          # pack interconnect resistance (mOhm)
SOC_RESERVE_PCT = 15.0     # landing reserve that mission energy may not touch
THERMAL_K_PER_W = 30.0     # K of self-heating per W dissipated in one cell
REFERENCE_TEMP_C = 25.0    # the KIT reference temperature; temperature deltas are mapped onto ambient

# Thermal-stress life adjustment (engineering assumption, not learned from the data).
# The RUL model is not monotonic in temperature, C-rate or sag, so on its own it can report *longer*
# life under stress. Degradation rate is taken to double per +10 C (the same weighting used for
# cumulative_thermal_stress).
THERMAL_STRESS_DELTA_C = 14.0
THERMAL_ACCELERATION = round(2.0 ** (THERMAL_STRESS_DELTA_C / 10.0), 2)   # 2.64, exactly as displayed
COLD_SERVICE_TEMP_C = 10.0  # warm the pack above this before judging cold-soaked health

# Open-circuit voltage curve of an NMC cell (SoC % -> V)
OCV_SOC = [0, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
OCV_V = [3.00, 3.35, 3.45, 3.55, 3.62, 3.68, 3.75, 3.84, 3.93, 4.03, 4.12, 4.20]

SCENARIOS: dict[str, dict[str, Any]] = {
    # current_a is the live pack load at the telemetry point (not the planned mission).
    "nominal": {"label": "Nominal", "current_a": 14.0, "ambient_c": None},
    "c12_anomaly": {"label": "C12 Anomaly", "current_a": 14.0, "ambient_c": None},
    "thermal_stress": {"label": "Thermal Stress", "current_a": 28.0, "ambient_c": None},
    "cold_altitude": {"label": "High-Alt Cold -10C", "current_a": 16.0, "ambient_c": -10.0},
}

PROFILES: dict[str, dict[str, Any]] = {
    "short_recon": {"label": "Short Recon", "minutes": 15, "avg_kw": 0.9, "peak_kw": 1.8},
    "standard_patrol": {"label": "Standard Patrol", "minutes": 25, "avg_kw": 1.4, "peak_kw": 2.8},
    "heavy_payload": {"label": "Heavy Payload", "minutes": 35, "avg_kw": 2.2, "peak_kw": 4.2},
}

# Per-cell status thresholds
SOH_CRITICAL, SOH_WARNING = 80.0, 88.0          # % (80 = KIT end-of-life)
RUL_CRITICAL, RUL_WARNING = 30, 250             # cycles
GROWTH_CRITICAL, GROWTH_WARNING = 35.0, 15.0    # % 1 s resistance growth
DEV_CRITICAL_MV, DEV_WARNING_MV = 100.0, 30.0   # cell voltage vs pack median
TEMP_CRITICAL, TEMP_WARNING = 55.0, 40.0        # degC
COLD_CRITICAL, COLD_WARNING = -5.0, 5.0         # degC
SPREAD_CRITICAL_MV, SPREAD_WARNING_MV = 150.0, 60.0

SHAP_TOP_N = 8


def _r(x: float, n: int = 1) -> float:
    return round(float(x), n) + 0.0  # + 0.0 turns -0.0 into 0.0


def _signed(x: float, n: int = 0) -> str:
    """Signed number for text; anything that rounds to zero prints as 0, never -0 or +0."""
    v = _r(x, n)
    return f"{0:.{n}f}" if v == 0 else f"{v:+,.{n}f}"


# --------------------------------------------------------------------------------------
# Feature-level fault / environment injection (all names come from feature_metadata.json)
# --------------------------------------------------------------------------------------
def _inject_resistance(f: dict, factor: float) -> None:
    """Scale the measured pulse resistances and keep every derived resistance feature consistent."""
    old = f["r_ref_1s_mOhm"]
    new = old * factor
    f["r_ref_1s_mOhm"] = new
    f["r_ref_10ms_mOhm"] *= factor
    f["resistance_ratio"] = new / f["r0_mohm"]
    f["resistance_growth_pct"] = (f["resistance_ratio"] - 1.0) * 100.0
    f["resistance_delta_mohm"] = new - f["r0_mohm"]
    f["resistance_slope_50"] += new - old


def _inject_sag(f: dict, volts: float) -> None:
    """Voltage sag: lower terminal voltage and a larger discharge voltage drop."""
    f["voltage_v"] -= volts
    f["voltage_delta_v"] -= volts
    f["discharge_voltage_drop_v"] += volts
    f["discharge_drop_delta_v"] += volts
    f["discharge_drop_slope_50"] += volts


def _inject_temperature(f: dict, delta_c: float, trend: bool) -> None:
    f["temp_c"] += delta_c
    f["temperature_delta_c"] += delta_c
    if trend:
        f["temperature_slope_50"] += delta_c


def _inject_duty(f: dict, delta_c: float, rate_c: float) -> None:
    """Sustained high-rate, hot duty: the cumulative stress features grow accordingly."""
    rate_factor = rate_c / max(f["age_dischg_rate"], 0.1)
    f["cumulative_thermal_stress"] *= 2.0 ** (delta_c / 10.0) * rate_factor  # weight doubles per +10 C
    f["cumulative_rate_cycles"] *= rate_factor
    f["age_dischg_rate"] = rate_c


def apply_scenario(features: list[dict], scenario: str, ambient_c: float) -> list[dict]:
    """Return perturbed copies of the 12 cells' feature dicts for a scenario."""
    out = [dict(f) for f in features]
    d_amb = ambient_c - REFERENCE_TEMP_C
    if d_amb:
        for f in out:
            _inject_temperature(f, d_amb, trend=False)

    if scenario == "c12_anomaly":
        f = out[11]
        _inject_resistance(f, 1.45)          # +45 % resistance
        _inject_sag(f, 0.18)                 # -0.18 V sag
        _inject_temperature(f, 5.0, trend=True)  # +5 C
    elif scenario == "thermal_stress":
        for f in out:
            _inject_temperature(f, THERMAL_STRESS_DELTA_C, trend=True)   # +14 C pack temperature
            _inject_duty(f, THERMAL_STRESS_DELTA_C, 2.0)                 # 2 C-class duty, thermally weighted
            _inject_resistance(f, 1.04)                # accelerated film growth under hot, high-rate duty
            _inject_sag(f, 0.007)
    elif scenario == "cold_altitude":
        for f in out:
            _inject_resistance(f, 1.60)      # +60 % cold-soak resistance
            _inject_sag(f, 0.03)
    return out


# --------------------------------------------------------------------------------------
# Plain-English phrase library for TreeSHAP features
# --------------------------------------------------------------------------------------
def _phrase(feature: str, v: float, ctx: dict) -> str:
    g = ctx["growth_pct"]
    table = {
        "r_ref_1s_mOhm": f"1 s pulse resistance of {v:.1f} mΩ ({_signed(g)}% vs fresh)",
        "r_ref_10ms_mOhm": f"10 ms pulse resistance of {v:.1f} mΩ",
        "resistance_growth_pct": f"resistance growth of {_signed(v, 1)}%",
        "resistance_ratio": f"resistance at {v:.2f}× its fresh value",
        "resistance_delta_mohm": f"a {_signed(v, 2)} mΩ resistance change",
        "resistance_slope_50": f"a resistance trend of {_signed(v, 2)} mΩ per 50 cycles",
        "r0_mohm": f"a fresh-cell resistance of {v:.1f} mΩ",
        "discharge_voltage_drop_v": f"a {v:.2f} V discharge voltage drop",
        "discharge_drop_delta_v": f"a {_signed(v, 3)} V shift in discharge voltage drop",
        "discharge_drop_slope_50": f"a {_signed(v, 4)} V/50-cycle drift in voltage drop",
        "voltage_v": f"an end-of-charge voltage of {v:.3f} V",
        "voltage_delta_v": f"a {_signed(v * 1000)} mV voltage shift from baseline",
        "initial_voltage_v": f"a {v:.3f} V initial voltage",
        "temp_c": f"a cell temperature of {v:.1f} °C",
        "temperature_delta_c": f"a {_signed(v, 1)} °C temperature change from baseline",
        "temperature_slope_50": f"a {_signed(v, 2)} °C/50-cycle temperature trend",
        "initial_temp_c": f"an initial charge temperature of {v:.1f} °C",
        "t_avg_degC": f"a {v:.1f} °C reference pulse temperature",
        "age_chg_rate": f"a {v:.2f} C charge-rate history",
        "age_dischg_rate": f"a {v:.2f} C discharge-rate history",
        "profile_cycling": "a dynamic load profile" if v >= 0.5 else "a constant-current load profile",
        "cycle": f"{v:.0f} operating cycles",
        "age_days": f"{v:.0f} days of operating time",
        "cumulative_rate_cycles": f"{v:.0f} C-rate-weighted cycles",
        "cumulative_thermal_stress": f"{v:.0f} thermally weighted cycles",
    }
    return table.get(feature, f"{feature} = {v:.3g}")


# --------------------------------------------------------------------------------------
def _thermal_explanation(raw: int, nominal: int, reported: int) -> str:
    """Spell out which figure was divided: the raw stressed output is capped at the nominal baseline."""
    factor = f"{THERMAL_ACCELERATION:.2f}× thermal derating"
    if raw > nominal:
        working = f"{nominal:,}-cycle nominal baseline ÷ {factor}; raw stressed model output {raw:,} cycles"
    else:
        working = f"{raw:,}-cycle raw stressed model output ÷ {factor}; nominal baseline {nominal:,} cycles"
    return f"Reported RUL {reported:,} cycles ({working})"


def _limiting_rul_cell(cells: list[dict]) -> dict:
    """Cell that sets the pack RUL: lowest predicted RUL, ties broken by lowest SoH.

    This can differ from the weakest-SoH cell, so RUL text must use this one.
    """
    return min(cells, key=lambda c: (c["rul_cycles"], c["soh_pct"]))


class Engine:
    def __init__(self, artifact_dir: Path = ARTIFACT_DIR):
        self.dir = Path(artifact_dir)
        self._lock = threading.Lock()  # LightGBM / TreeSHAP calls are serialised (each is a few ms)
        self._history_cache: dict[str, list[dict]] = {}

        self.meta = json.loads((self.dir / "feature_metadata.json").read_text(encoding="utf-8"))
        self.features: list[str] = self.meta["feature_names"]
        self.labels: dict[str, str] = self.meta["feature_labels"]
        self.eol_soh = float(self.meta["eol_soh_threshold_pct"])
        self.baseline_r = float(self.meta["baseline_resistance_mohm"])
        self.report = json.loads((self.dir / "model_report.json").read_text(encoding="utf-8"))
        self.traj: list[dict] = json.loads((self.dir / "pack_trajectories.json").read_text(encoding="utf-8"))

        self.soh_model = joblib.load(self.dir / "soh_model.joblib")
        self.rul_model = joblib.load(self.dir / "rul_model.joblib")
        self.explainer = shap.TreeExplainer(self.rul_model)  # real TreeSHAP over the RUL model
        self.shap_base = float(np.ravel(self.explainer.expected_value)[0])
        self._validate()
        self.rated_ah = [c["capacity_ah"] for c in self.traj[0]["cells"]]
        self.cell_ids = [c["cell_id"] for c in self.traj[0]["cells"]]

    # ---------------------------------------------------------------- validation / health
    def _validate(self) -> None:
        if len(self.traj) != 101 or any(len(s["cells"]) != N_SERIES for s in self.traj):
            raise RuntimeError("pack_trajectories.json must hold 101 steps x 12 cells")
        names = set(self.features)
        for s in (self.traj[0], self.traj[-1]):
            for c in s["cells"]:
                if set(c["features"]) != names:
                    raise RuntimeError(f"feature mismatch for {c['cell_id']}")
        for m in (self.soh_model, self.rul_model):
            if getattr(m, "n_features_in_", len(self.features)) != len(self.features):
                raise RuntimeError("model feature count does not match feature_metadata.json")

    @property
    def models_loaded(self) -> bool:
        return all(x is not None for x in (self.soh_model, self.rul_model, self.explainer))

    # ---------------------------------------------------------------- model helpers
    def _frame(self, feats: list[dict]) -> pd.DataFrame:
        return pd.DataFrame([[f[k] for k in self.features] for f in feats], columns=self.features)

    def _predict(self, feats: list[dict]) -> tuple[np.ndarray, np.ndarray]:
        x = self._frame(feats)
        with self._lock:
            soh = np.clip(self.soh_model.predict(x), 0.0, 100.0)
            rul = np.maximum(self.rul_model.predict(x), 0.0)
        return soh, rul

    def _predict_scenario(self, step: int, scenario: str, ambient_c: float,
                          feats: list[dict]) -> tuple[np.ndarray, np.ndarray]:
        """Reported SoH / RUL. Thermal stress may never look healthier than the same cell unstressed."""
        soh, rul = self._predict(feats)
        if scenario == "thermal_stress":
            base_soh, base_rul = self._predict(self._features_for(step, "nominal", ambient_c))
            soh = np.minimum(soh, base_soh)
            # Divide the whole-cycle figure, so the sum shown on screen reconciles for every cell.
            rul = np.rint(np.minimum(rul, base_rul)) / THERMAL_ACCELERATION
        return soh, rul

    def _shap(self, feat: dict) -> tuple[np.ndarray, float]:
        x = self._frame([feat])
        with self._lock:
            sv = np.asarray(self.explainer.shap_values(x))[0]
            pred = float(self.rul_model.predict(x)[0])
        return sv, pred

    # ---------------------------------------------------------------- scenario plumbing
    def _scenario_ambient(self, scenario: str, requested: float) -> float:
        forced = SCENARIOS[scenario]["ambient_c"]
        return float(forced if forced is not None else requested)

    def _features_for(self, step: int, scenario: str, ambient_c: float) -> list[dict]:
        base = [c["features"] for c in self.traj[step]["cells"]]
        return apply_scenario(base, scenario, ambient_c)

    # ---------------------------------------------------------------- cell + pack physics
    def _physical_view(self, feats: list[dict], current_a: float, soc_pct: float) -> dict:
        """Per-cell terminal voltage, temperature and resistance for the 12S20P twin."""
        ocv = float(np.interp(soc_pct, OCV_SOC, OCV_V))
        i_cell = current_a / N_PARALLEL
        volts, temps, res = [], [], []
        for f in feats:
            r_mohm = f["r_ref_1s_mOhm"]
            heat = i_cell**2 * (r_mohm / 1000.0) * THERMAL_K_PER_W
            temps.append(REFERENCE_TEMP_C + f["temperature_delta_c"] + heat)
            volts.append(ocv + f["voltage_delta_v"] - i_cell * r_mohm / 1000.0)
            res.append(r_mohm)
        v = np.array(volts)
        return {
            "ocv_cell": ocv,
            "voltage": v,
            "temp": np.array(temps),
            "res": np.array(res),
            "deviation_mv": (v - np.median(v)) * 1000.0,
            "spread_mv": float((v.max() - v.min()) * 1000.0),
            "pack_voltage": float(v.sum()),
        }

    @staticmethod
    def _derate_temperature(t_min: float, t_max: float) -> float:
        cold = 1.0 if t_min >= 15.0 else max(0.2, 1.0 - (15.0 - t_min) / 35.0 * 0.8)
        hot = 1.0 if t_max <= 30.0 else max(0.0, 1.0 - (t_max - 30.0) / 30.0)
        return min(cold, hot)

    def _sop(self, view: dict, soh: np.ndarray, feats: list[dict], soc_pct: float) -> dict:
        """State of power: voltage- / current-limited power, then temperature and resistance derating."""
        v_cut = N_SERIES * V_CUT_CELL
        ocv_pack = N_SERIES * view["ocv_cell"]
        r_pack = view["res"].sum() / 1000.0 / N_PARALLEL + BUSBAR_MOHM / 1000.0
        cap_pack_ah = min(r * s / 100.0 for r, s in zip(self.rated_ah, soh)) * N_PARALLEL
        p_volt = v_cut * max(0.0, ocv_pack - v_cut) / r_pack
        p_cur = I_LIMIT_C * cap_pack_ah * ocv_pack * 0.92
        raw = min(p_volt, p_cur)
        d_temp = self._derate_temperature(float(view["temp"].min()), float(view["temp"].max()))
        ratio_max = max(f["resistance_ratio"] for f in feats)
        d_res = 1.0 / (1.0 + max(0.0, ratio_max - 1.10))
        d_soc = min(1.0, 0.3 + 0.7 * soc_pct / 25.0)
        return {
            "sop_kw": raw * d_temp * d_res * d_soc / 1000.0,
            "raw_kw": raw / 1000.0,
            "limit": "voltage" if p_volt < p_cur else "current",
            "d_temp": d_temp, "d_res": d_res, "d_soc": d_soc,
            "cap_pack_ah": cap_pack_ah, "r_pack_mohm": r_pack * 1000.0,
        }

    def _cell_status(self, soh: float, rul: float, growth: float, dev_mv: float, temp: float) -> tuple[str, list[str]]:
        crit, warn = [], []
        if soh <= SOH_CRITICAL: crit.append(f"SoH {soh:.1f}% at end-of-life")
        elif soh <= SOH_WARNING: warn.append(f"SoH {soh:.1f}%")
        if rul <= RUL_CRITICAL: crit.append(f"RUL {rul:.0f} cycles")
        elif rul <= RUL_WARNING: warn.append(f"RUL {rul:.0f} cycles")
        if growth >= GROWTH_CRITICAL: crit.append(f"resistance {_signed(growth)}%")
        elif growth >= GROWTH_WARNING: warn.append(f"resistance {_signed(growth)}%")
        if abs(dev_mv) >= DEV_CRITICAL_MV: crit.append(f"voltage {_signed(dev_mv, 1)} mV vs pack median")
        elif abs(dev_mv) >= DEV_WARNING_MV: warn.append(f"voltage {_signed(dev_mv, 1)} mV vs pack median")
        if temp >= TEMP_CRITICAL: crit.append(f"{temp:.0f} °C")
        elif temp >= TEMP_WARNING: warn.append(f"{temp:.0f} °C")
        if temp <= COLD_CRITICAL: crit.append(f"cold-soaked {temp:.0f} °C")
        elif temp <= COLD_WARNING: warn.append(f"cold {temp:.0f} °C")
        if crit: return "critical", crit
        if warn: return "warning", warn
        return "healthy", []

    # ---------------------------------------------------------------- diagnostics
    @staticmethod
    def _level(value: float, medium: float, high: float) -> str:
        return "High" if value >= high else "Medium" if value >= medium else "Low"

    def _indicators(self, cell: dict, f: dict, ambient_c: float) -> dict:
        growth = f["resistance_growth_pct"]
        fade = 100.0 - cell["soh_pct"]
        temp = cell["temp_c"]
        heat_level = self._level(temp - ambient_c, 5.0, 10.0)
        cold_level = "High" if temp <= COLD_CRITICAL else "Medium" if temp <= COLD_WARNING else "Low"
        rank = {"Low": 0, "Medium": 1, "High": 2}
        return {
            "resistance_growth": self._level(growth, GROWTH_WARNING, GROWTH_CRITICAL),
            "capacity_fade": self._level(fade, 10.0, 100.0 - SOH_CRITICAL),
            "voltage_deviation": self._level(abs(cell["deviation_mv"]), DEV_WARNING_MV, DEV_CRITICAL_MV),
            "temperature_trend": heat_level if rank[heat_level] >= rank[cold_level] else cold_level,
        }

    def _headline(self, cid: str, status: str, ind: dict, cell: dict, scenario: str) -> str:
        if scenario == "cold_altitude":
            return f"{cid} — cold-soak resistance rise ({_signed(cell['resistance_growth_pct'])}% vs fresh, temperature-induced)"
        if ind["resistance_growth"] == "High":
            return f"{cid} — internal resistance anomaly ({_signed(cell['resistance_growth_pct'])}% vs fresh)"
        if ind["voltage_deviation"] == "High":
            return f"{cid} — voltage sag anomaly ({_signed(cell['deviation_mv'], 1)} mV vs pack median)"
        if ind["temperature_trend"] == "High":
            return f"{cid} — thermal excursion ({cell['temp_c']:.0f} °C)"
        if ind["capacity_fade"] == "High":
            return f"{cid} — end-of-life reached (SoH {cell['soh_pct']:.1f}%)"
        if status == "warning":
            lead = next((k for k, v in ind.items() if v == "Medium"), None)
            what = {"resistance_growth": "resistance growth", "capacity_fade": "capacity fade",
                    "voltage_deviation": "voltage deviation", "temperature_trend": "temperature trend"}.get(lead, "degradation")
            return f"{cid} — {what} under watch (RUL {cell['rul_cycles']} cycles)"
        return f"{cid} — operating within normal envelope"

    def _summary(self, cid: str, status: str, cell: dict, rows: list[dict], scenario: str,
                 effect: dict | None, ambient_c: float, pred: float) -> str:
        negs = [r for r in rows if r["direction"] == "negative"]
        poss = [r for r in rows if r["direction"] == "positive"]
        ctx = {"growth_pct": cell["resistance_growth_pct"]}

        def _join(items: list[str]) -> str:
            return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]

        def _drivers(group: list[dict]) -> str:
            text = _join([_phrase(r["feature"], r["value"], ctx) for r in group])
            return f"{text} ({_signed(sum(r['shap_value'] for r in group))} cycles combined)"

        parts = [f"{cid} is estimated at {cell['rul_cycles']:,} cycles of remaining life (SoH {cell['soh_pct']:.1f}%)."]
        # TreeSHAP explains the model output, so "above / below baseline" is judged on that value.
        above = pred > self.shap_base
        lead, offset = (poss, negs) if above else (negs, poss)
        subject = (f"Before thermal derating, the model output of {max(0.0, pred):,.0f} cycles"
                   if scenario == "thermal_stress" else "The model output")
        where = f"the {self.shap_base:,.0f}-cycle model baseline"
        if lead:
            move = "lifted above" if above else "pulled below"
            parts.append(f"{subject} is {move} {where} mainly by {_drivers(lead[:3])}.")
        else:
            parts.append(f"{subject} is {'above' if above else 'below'} {where}.")
        if offset:
            parts.append(f"It is {'partially offset by' if above else 'partly supported by'} {_drivers(offset[:2])}.")

        if effect is not None:
            d_rul, d_soh = int(round(effect["delta_rul"])), _r(effect["delta_soh"], 1)
            moves = f"RUL by {_signed(d_rul)} cycles and SoH by {_signed(d_soh, 1)} pts"
            if scenario == "c12_anomaly":
                parts.append("The injected fault (+45% resistance, −0.18 V sag, +5 °C) moves this cell's "
                             f"{moves} versus its un-faulted trajectory.")
            elif scenario == "thermal_stress":
                life = (f"RUL falls from {effect['baseline_rul_cycles']:,} to {cell['rul_cycles']:,} cycles" if d_rul < 0
                        else f"RUL stays at {cell['rul_cycles']:,} cycles")
                health = f"SoH changes by {_signed(d_soh, 1)} pts" if d_soh else "SoH is unchanged"
                working = _thermal_explanation(int(round(max(0.0, pred))), effect["baseline_rul_cycles"], cell["rul_cycles"])
                parts.append(f"Sustained 28 A, +14 °C duty accelerates wear: {life} and {health}. {working}.")
            elif scenario == "cold_altitude":
                parts.append(f"At {ambient_c:.0f} °C the +60% resistance moves this cell's {moves} versus the {REFERENCE_TEMP_C:.0f} °C estimate. "
                             "The rise is temperature-induced and expected to recover once the pack is warmed, "
                             "so these health estimates are temperature-confounded.")
        if status == "healthy" and not negs:
            parts.append("No feature is materially shortening its life.")
        return " ".join(parts)

    # ---------------------------------------------------------------- maintenance
    def _cold_maintenance(self, tele: dict, sop: dict, warm: list[dict]) -> dict:
        """Cold-soak impedance is reversible: condition the pack first, never condemn cells on cold data.

        ``warm`` holds the same cells evaluated at reference temperature, so a cell that is worn out
        regardless of temperature is still held back.
        """
        actions = [f"Warm the pack above {COLD_SERVICE_TEMP_C:.0f} °C (coldest cell now {tele['min_temp_c']:.0f} °C) and re-run the "
                   "pulse-resistance check before servicing. The cold-induced impedance rise and power derating "
                   f"({sop['sop_kw']:.1f} kW available) are temporary and reversible."]
        worn = [c for c in warm if c["soh_pct"] <= SOH_CRITICAL or c["rul_cycles"] <= RUL_CRITICAL]
        for c in worn:
            actions.append(f"{c['cell_id']}: also at end-of-life in the {REFERENCE_TEMP_C:.0f} °C estimate "
                           f"(SoH {c['soh_pct']:.1f}%, RUL {c['rul_cycles']:,} cycles). Keep it grounded and confirm with the warm check.")
        limiting = _limiting_rul_cell(warm)
        if limiting["rul_cycles"] > 0:
            actions.append(f"Forecast at {REFERENCE_TEMP_C:.0f} °C: pack reaches the {self.eol_soh:.0f}% SoH end-of-life threshold "
                           f"in about {limiting['rul_cycles']:,} cycles (weakest link {limiting['cell_id']}).")
        return {"status": "Immediate service" if worn else "Thermal conditioning", "priority": "high", "actions": actions}

    def _maintenance(self, cells: list[dict], tele: dict, sop: dict, status: str, scenario: str, ambient_c: float) -> dict:
        crit = [c for c in cells if c["status"] == "critical"]
        warn = sorted([c for c in cells if c["status"] == "warning"], key=lambda c: c["rul_cycles"])
        limiting = _limiting_rul_cell(cells)
        min_rul = limiting["rul_cycles"]
        actions: list[str] = []

        for c in crit:
            if c["soh_pct"] <= SOH_CRITICAL or c["rul_cycles"] <= RUL_CRITICAL:
                actions.append(f"{c['cell_id']}: end-of-life reached (SoH {c['soh_pct']:.1f}% vs {self.eol_soh:.0f}% limit). "
                               "Replace the cell group before the next sortie.")
            elif c["resistance_growth_pct"] >= GROWTH_CRITICAL:
                actions.append(f"{c['cell_id']}: ground the aircraft. Resistance {c['resistance_mohm']:.1f} mΩ "
                               f"({_signed(c['resistance_growth_pct'])}%) indicates an internal fault; run a pulse-resistance test and inspect for swelling or heat damage.")
            else:
                actions.append(f"{c['cell_id']}: critical ({'; '.join(c['reasons'])}). Remove from service and inspect.")
        for c in warn[:3]:
            due = max(10, int(round(min(c["rul_cycles"] * 0.25, 60) / 5) * 5))
            actions.append(f"{c['cell_id']}: schedule a capacity and pulse-resistance check within {due} cycles "
                           f"({'; '.join(c['reasons'])}).")
        if len(warn) > 3:
            actions.append(f"{len(warn) - 3} further cells show early warning; include them in the next inspection.")
        if tele["voltage_spread_mv"] >= SPREAD_WARNING_MV:
            actions.append(f"Run a balance charge and re-check: cell voltage spread is {tele['voltage_spread_mv']:.1f} mV.")
        if tele["max_temp_c"] >= TEMP_WARNING:
            actions.append(f"Cool the pack below 35 °C before launch (now {tele['max_temp_c']:.0f} °C); reduce sustained load and check airflow.")
        if tele["min_temp_c"] <= COLD_WARNING:
            actions.append(f"Pre-heat the pack to at least 15 °C before launch (now {tele['min_temp_c']:.0f} °C, power capability "
                           f"derated to {sop['sop_kw']:.1f} kW). The resistance rise is temperature-induced and should recover.")
        if min_rul > 0:
            actions.append(f"Forecast: pack reaches the {self.eol_soh:.0f}% SoH end-of-life threshold in about {min_rul:,} cycles "
                           f"(weakest link {limiting['cell_id']}).")
        if status == "SAFE":
            actions.insert(0, "No corrective action required. Continue routine health logging.")
            actions.append("Next scheduled inspection: 50 cycles.")

        if status == "CRITICAL":
            return {"status": "Immediate service", "priority": "high", "actions": actions}
        if status == "WARNING":
            return {"status": "Inspection advised", "priority": "medium", "actions": actions}
        return {"status": "Normal", "priority": "low", "actions": actions}

    # ---------------------------------------------------------------- mission readiness
    def _mission(self, profile: str, cells: list[dict], tele: dict, sop: dict, soc_pct: float,
                 soh: np.ndarray, ambient_c: float) -> dict:
        p = PROFILES[profile]
        t_mean = float(np.mean([c["temp_c"] for c in cells]))
        cap_factor = max(0.5, 1.0 - 0.012 * max(0.0, 15.0 - t_mean))
        energy_full_wh = sop["cap_pack_ah"] * N_SERIES * V_NOM_CELL * cap_factor
        usable_wh = energy_full_wh * max(0.0, soc_pct - SOC_RESERVE_PCT) / 100.0
        required_wh = p["avg_kw"] * p["minutes"] / 60.0 * 1000.0
        def _margin(available: float, demand: float) -> float:
            # A surplus is a share of what is available; a deficit is a share of demand, so it stays within -100%.
            return (available - demand) / (available if available >= demand else demand) * 100.0

        energy_margin = _margin(usable_wh, required_wh)
        power_margin = _margin(sop["sop_kw"], p["peak_kw"])
        margin = min(energy_margin, power_margin)

        crit = [c for c in cells if c["status"] == "critical"]
        limit_text = (f"Peak power: {sop['sop_kw']:.1f} kW available vs {p['peak_kw']:.1f} kW peak demand"
                      if power_margin <= energy_margin else
                      f"Endurance: {usable_wh:,.0f} Wh usable vs {required_wh:,.0f} Wh required for {p['minutes']} min")
        verdict = "READY"
        if margin < 0:
            verdict = "NO-GO"
        elif margin < 25.0:
            verdict = "REVIEW REQUIRED"
        if tele["max_temp_c"] >= TEMP_WARNING or tele["min_temp_c"] <= COLD_WARNING or tele["voltage_spread_mv"] >= SPREAD_WARNING_MV:
            if verdict == "READY":
                verdict = "REVIEW REQUIRED"
                if tele["max_temp_c"] >= TEMP_WARNING:
                    limit_text = f"Pack temperature {tele['max_temp_c']:.0f} °C exceeds the {TEMP_WARNING:.0f} °C launch limit"
                elif tele["min_temp_c"] <= COLD_WARNING:
                    limit_text = f"Pack temperature {tele['min_temp_c']:.0f} °C is below the {COLD_WARNING:.0f} °C launch limit"
                else:
                    limit_text = f"Cell voltage spread {tele['voltage_spread_mv']:.1f} mV exceeds {SPREAD_WARNING_MV:.0f} mV"
        if crit or tele["max_temp_c"] >= TEMP_CRITICAL or tele["voltage_spread_mv"] >= SPREAD_CRITICAL_MV:
            verdict = "NO-GO"
            if crit and tele["min_temp_c"] <= COLD_WARNING:
                limit_text = (f"Cold-soak at {tele['min_temp_c']:.0f} °C: {sop['sop_kw']:.1f} kW available vs "
                              f"{p['peak_kw']:.1f} kW peak, and resistance +{max(c['resistance_growth_pct'] for c in cells):.0f}% "
                              "is temperature-induced. Warm the pack before launch.")
            elif crit:
                worst = min(crit, key=lambda c: c["soh_pct"])
                limit_text = f"{worst['cell_id']} critical: {'; '.join(worst['reasons'])}"
            elif tele["voltage_spread_mv"] >= SPREAD_CRITICAL_MV:
                limit_text = f"Cell voltage spread {tele['voltage_spread_mv']:.1f} mV exceeds {SPREAD_CRITICAL_MV:.0f} mV"
            else:
                limit_text = f"Pack temperature {tele['max_temp_c']:.0f} °C exceeds the {TEMP_CRITICAL:.0f} °C limit"

        summary = {
            "READY": f"{p['label']} ({p['minutes']} min, {p['avg_kw']:.1f} kW avg / {p['peak_kw']:.1f} kW peak) is within limits with {margin:.0f}% safe margin.",
            "REVIEW REQUIRED": f"{p['label']} is marginal ({margin:.0f}% safe margin). Review the limiting factor before launch.",
            "NO-GO": f"{p['label']} is not supported by the current pack state. Do not launch until the limiting factor is cleared.",
        }[verdict]
        return {
            "verdict": verdict,
            "safe_margin_pct": _r(margin, 1),
            "limiting_factor": limit_text,
            "summary": summary,
            "profile": profile,
            "label": p["label"],
            "duration_min": p["minutes"], "avg_kw": p["avg_kw"], "peak_kw": p["peak_kw"],
            "required_wh": _r(required_wh, 0), "usable_wh": _r(usable_wh, 0), "sop_kw": _r(sop["sop_kw"], 2),
            "energy_margin_pct": _r(energy_margin, 1), "power_margin_pct": _r(power_margin, 1),
        }

    # ---------------------------------------------------------------- main evaluation
    def evaluate(self, step: int, scenario: str, selected_cell: str | None, mission_profile: str,
                 ambient_temp_c: float, soc_pct: float) -> dict:
        scen = SCENARIOS[scenario]
        ambient = self._scenario_ambient(scenario, ambient_temp_c)
        current = float(scen["current_a"])
        feats = self._features_for(step, scenario, ambient)
        soh, rul = self._predict_scenario(step, scenario, ambient, feats)
        view = self._physical_view(feats, current, soc_pct)
        sop = self._sop(view, soh, feats, soc_pct)

        cells: list[dict] = []
        for i, c in enumerate(self.traj[step]["cells"]):
            f = feats[i]
            status, reasons = self._cell_status(float(soh[i]), float(rul[i]), f["resistance_growth_pct"],
                                                float(view["deviation_mv"][i]), float(view["temp"][i]))
            if scenario == "cold_altitude":
                reasons = [x.replace("at end-of-life", "(cold-derated)") for x in reasons]
            cells.append({
                "cell_id": c["cell_id"], "source_cell": c["source_cell"],
                "soh_pct": _r(soh[i], 1), "rul_cycles": int(round(float(rul[i]))),
                "voltage_v": _r(view["voltage"][i], 3), "temp_c": _r(view["temp"][i], 1),
                "resistance_mohm": _r(f["r_ref_1s_mOhm"], 2),
                "status": status,
                "resistance_growth_pct": _r(f["resistance_growth_pct"], 1),
                "deviation_mv": _r(view["deviation_mv"][i], 1),
                "kit_true_soh_pct": _r(c["true_soh_pct"], 1), "kit_true_rul_cycles": int(c["true_rul_cycles"]),
                "reasons": reasons,
            })

        weakest = min(cells, key=lambda c: (c["soh_pct"], c["rul_cycles"]))
        tele = {
            "pack_voltage_v": _r(view["pack_voltage"], 2),
            "current_a": _r(current, 1),
            "power_kw": _r(view["pack_voltage"] * current / 1000.0, 2),
            "max_temp_c": _r(view["temp"].max(), 1),
            "min_temp_c": _r(view["temp"].min(), 1),
            "voltage_spread_mv": _r(view["spread_mv"], 1),
            "cell_count": N_SERIES,
            "weakest_cell": weakest["cell_id"],
        }

        crit = any(c["status"] == "critical" for c in cells)
        warn = any(c["status"] == "warning" for c in cells)
        if crit or tele["voltage_spread_mv"] >= SPREAD_CRITICAL_MV or tele["max_temp_c"] >= TEMP_CRITICAL:
            system = "CRITICAL"
        elif (warn or tele["voltage_spread_mv"] >= SPREAD_WARNING_MV or tele["max_temp_c"] >= TEMP_WARNING
              or tele["min_temp_c"] <= COLD_WARNING):
            system = "WARNING"
        else:
            system = "SAFE"

        pack_soh = float(np.mean(soh))
        limiting = _limiting_rul_cell(cells)
        kpis = {"soc_pct": _r(soc_pct, 1), "soh_pct": _r(pack_soh, 1), "sop_kw": _r(sop["sop_kw"], 2),
                "rul_cycles": limiting["rul_cycles"]}

        # ---- diagnostics for the selected cell (real TreeSHAP over the RUL model)
        sel_id = selected_cell if selected_cell in self.cell_ids else weakest["cell_id"]
        si = self.cell_ids.index(sel_id)
        sel = cells[si]
        sv, shap_pred = self._shap(feats[si])
        order = np.argsort(-np.abs(sv))
        rows = [{
            "feature": self.features[j], "label": self.labels[self.features[j]],
            "value": round(float(feats[si][self.features[j]]), 4),
            "shap_value": _r(sv[j], 1), "direction": "positive" if sv[j] >= 0 else "negative",
        } for j in order[:SHAP_TOP_N]]
        other = order[SHAP_TOP_N:]

        # The C12 anomaly perturbs only C12; the other scenarios perturb every cell.
        effect = None
        if scenario != "nominal" and not (scenario == "c12_anomaly" and sel_id != "C12"):
            # Cold effects are quoted against the warm estimate, matching the maintenance forecast.
            b_feats = self._features_for(step, "nominal", REFERENCE_TEMP_C if scenario == "cold_altitude" else ambient)
            b_soh, b_rul = self._predict([b_feats[si]])
            effect = {"baseline_soh_pct": _r(b_soh[0], 1), "baseline_rul_cycles": int(round(float(b_rul[0]))),
                      "delta_soh": float(soh[si] - b_soh[0]), "delta_rul": float(rul[si] - b_rul[0])}

        indicators = self._indicators(sel, feats[si], ambient)
        status_note = None
        if (sel["status"] != "healthy" and all(v == "Low" for v in indicators.values())
                and all(x.startswith("RUL") for x in sel["reasons"])):
            status_note = "Triggered by RUL forecast" + (" (pre-threshold)" if sel["status"] == "warning" else "")
        rul_adjustment = None
        if scenario == "thermal_stress":
            raw, nominal = int(round(max(0.0, shap_pred))), effect["baseline_rul_cycles"]
            rul_adjustment = {"model_cycles": raw, "nominal_cycles": nominal, "reported_cycles": sel["rul_cycles"],
                              "acceleration": THERMAL_ACCELERATION,
                              "explanation": _thermal_explanation(raw, nominal, sel["rul_cycles"])}
        severity = {"healthy": "normal", "warning": "warning", "critical": "critical"}[sel["status"]]
        diagnostics = {
            "headline": self._headline(sel_id, sel["status"], indicators, sel, scenario),
            "severity": severity,
            "indicators": indicators,
            "shap_target": "RUL (Cycles)",
            "shap_base_value": _r(self.shap_base, 1),
            "shap_prediction": _r(shap_pred, 1),
            "shap_features": rows,
            "plain_english_summary": self._summary(sel_id, sel["status"], sel, rows, scenario, effect, ambient, shap_pred),
            "selected_cell": sel_id,
            "status_note": status_note,
            "rul_adjustment": rul_adjustment,
            "other_features_shap": _r(sv[other].sum(), 1),
            "other_features_count": int(len(other)),
            "scenario_effect": None if effect is None else {
                **effect, "delta_soh": _r(effect["delta_soh"], 1), "delta_rul": int(round(effect["delta_rul"]))},
        }

        if scenario == "cold_altitude":
            w_soh, w_rul = self._predict(self._features_for(step, "nominal", REFERENCE_TEMP_C))
            warm = [{"cell_id": cid, "soh_pct": _r(w_soh[i], 1), "rul_cycles": int(round(float(w_rul[i])))}
                    for i, cid in enumerate(self.cell_ids)]
            maintenance = self._cold_maintenance(tele, sop, warm)
        else:
            maintenance = self._maintenance(cells, tele, sop, system, scenario, ambient)
        mission = self._mission(mission_profile, cells, tele, sop, soc_pct, soh, ambient)
        mission["profiles"] = [
            {k: v for k, v in self._mission(pid, cells, tele, sop, soc_pct, soh, ambient).items()
             if k in ("profile", "label", "verdict", "safe_margin_pct", "duration_min", "avg_kw", "peak_kw")}
            for pid in PROFILES
        ]

        return {
            "system_status": system,
            "step": step,
            "pack_cycle": self.traj[step]["pack_cycle"],
            "scenario": scenario,
            "ambient_temp_c": _r(ambient, 1),
            "kpis": kpis,
            "telemetry": tele,
            "cells": cells,
            "diagnostics": diagnostics,
            "maintenance": maintenance,
            "mission_readiness": mission,
            "physics": {
                "pack_config": f"{N_SERIES}S{N_PARALLEL}P",
                "sop_kw_raw": _r(sop["raw_kw"], 2), "sop_limit": sop["limit"],
                "derate_temperature": _r(sop["d_temp"], 2), "derate_resistance": _r(sop["d_res"], 2),
                "pack_capacity_ah": _r(sop["cap_pack_ah"], 1), "pack_resistance_mohm": _r(sop["r_pack_mohm"], 2),
                "weakest_soh_pct": weakest["soh_pct"], "pack_soh_mean_pct": _r(pack_soh, 1),
                "limiting_rul_cell": limiting["cell_id"],
            },
        }

    # ---------------------------------------------------------------- history
    def history(self, scenario: str) -> list[dict]:
        if scenario in self._history_cache:
            return self._history_cache[scenario]
        scen = SCENARIOS[scenario]
        ambient = self._scenario_ambient(scenario, REFERENCE_TEMP_C)
        feats = [self._features_for(s, scenario, ambient) for s in range(len(self.traj))]
        out = []
        for s, step_feats in enumerate(feats):
            soh, rul = self._predict_scenario(s, scenario, ambient, step_feats)
            view = self._physical_view(step_feats, float(scen["current_a"]), 75.0)
            out.append({
                "step": s, "pack_cycle": self.traj[s]["pack_cycle"],
                "pack_soh_pct": _r(soh.mean(), 2), "weakest_soh_pct": _r(soh.min(), 2),
                "pack_rul_cycles": int(round(float(rul.min()))),
                "max_resistance_mohm": _r(view["res"].max(), 2),
                "voltage_spread_mv": _r(view["spread_mv"], 1),
            })
        self._history_cache[scenario] = out
        return out
