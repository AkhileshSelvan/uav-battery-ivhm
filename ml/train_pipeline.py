"""Build KIT battery aging artifacts. Run with Python 3.11 and ml/requirements.txt."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import joblib
from lightgbm import LGBMRegressor
import numpy as np
import pandas as pd
import shap
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import GroupShuffleSplit
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler

from inspect_data import DATA_DIR, csv_members


ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
SEED = 42
EOL = 80.0
HISTORY_CYCLES = 50
LABELS = {
    "cycle": "Operating cycles",
    "age_days": "Elapsed operating time (days)",
    "voltage_v": "End-of-charge open-circuit voltage (V)",
    "temp_c": "End-of-charge cell temperature (°C)",
    "r_ref_10ms_mOhm": "10 ms pulse resistance (mΩ)",
    "r_ref_1s_mOhm": "1 s pulse resistance (mΩ)",
    "t_avg_degC": "Reference pulse temperature (°C)",
    "resistance_growth_pct": "1 s resistance growth (%)",
    "age_chg_rate": "Charge rate (C)",
    "age_dischg_rate": "Discharge rate (C)",
    "profile_cycling": "Dynamic load profile (0/1)",
    "r0_mohm": "Initial 1 s pulse resistance (mΩ)",
    "initial_voltage_v": "Initial end-of-charge voltage (V)",
    "voltage_delta_v": "End-of-charge voltage change from baseline (V)",
    "initial_temp_c": "Initial mean charge temperature (°C)",
    "resistance_ratio": "1 s resistance / initial resistance",
    "resistance_delta_mohm": "1 s resistance increase (mΩ)",
    "resistance_slope_50": "1 s resistance change per 50 cycles (mΩ)",
    "discharge_voltage_drop_v": "Latest discharge open-circuit voltage drop (V)",
    "discharge_drop_delta_v": "Discharge voltage drop change from baseline (V)",
    "discharge_drop_slope_50": "Discharge voltage drop change per 50 cycles (V)",
    "temperature_delta_c": "Mean charge temperature change from baseline (°C)",
    "temperature_slope_50": "Mean charge temperature change per 50 cycles (°C)",
    "cumulative_rate_cycles": "C-rate weighted operating cycles",
    "cumulative_thermal_stress": "Temperature and C-rate weighted operating cycles",
}
FEATURES = list(LABELS)
TARGETS = ["soh_pct", "rul_cycles"]
PULSE = ["r_ref_10ms_mOhm", "r_ref_1s_mOhm", "t_avg_degC"]
EOC_COLS = ["timestamp_s", "num_cycles_op", "cyc_charged", "cyc_condition",
            "age_type", "age_chg_rate", "age_dischg_rate", "cap_aged_est_Ah",
            "ocv_est_start_V", "ocv_est_end_V", "t_start_degC", "t_end_degC"]


def trailing_slope(cycles, values):
    """Compare with the reading at or before t−50, scaled per 50 cycles."""
    lower = np.maximum(cycles[0], cycles - HISTORY_CYCLES)
    index = np.minimum(np.arange(len(cycles)), np.searchsorted(cycles, lower, side="right") - 1)
    span = cycles - cycles[index]
    return HISTORY_CYCLES * np.divide(
        values - values[index], span, out=np.zeros(len(values)), where=span > 0,
    )


def add_charge_history(eoc):
    # Build histories from telemetry before applying any capacity/label filters.
    regular = eoc.loc[eoc.cyc_condition.eq(1)]
    discharge = regular.loc[regular.cyc_charged.eq(0)]
    drop = (discharge.ocv_est_start_V - discharge.ocv_est_end_V).dropna()
    charges = regular.loc[regular.cyc_charged.eq(1)].copy()
    if charges.empty:
        return charges
    prior_drop = drop.reindex(charges.index, method="ffill")
    charge_span = charges.ocv_est_end_V - charges.ocv_est_start_V
    charges["discharge_voltage_drop_v"] = prior_drop.fillna(charge_span)
    charges = charges.dropna(subset=["discharge_voltage_drop_v", "ocv_est_end_V", "t_start_degC", "t_end_degC"])
    if charges.empty:
        return charges
    cycles = charges.num_cycles_op.to_numpy()
    mean_temp = (charges.t_start_degC + charges.t_end_degC) / 2
    charges["initial_voltage_v"] = charges.ocv_est_end_V.iloc[0]
    charges["voltage_delta_v"] = charges.ocv_est_end_V - charges.initial_voltage_v
    charges["initial_temp_c"] = mean_temp.iloc[0]
    charges["temperature_delta_c"] = mean_temp - mean_temp.iloc[0]
    charges["discharge_drop_delta_v"] = charges.discharge_voltage_drop_v - charges.discharge_voltage_drop_v.iloc[0]

    charges["temperature_slope_50"] = trailing_slope(cycles, mean_temp.to_numpy())
    charges["discharge_drop_slope_50"] = trailing_slope(cycles, charges.discharge_voltage_drop_v.to_numpy())

    # Integrate elapsed operating cycles using the prior observation's conditions.
    # Dynamic profiles report zero nominal C-rate, so each cycle still counts once.
    delta = np.diff(cycles, prepend=cycles[0])
    rate = np.maximum(1, (charges.age_chg_rate.abs() + charges.age_dischg_rate.abs()) / 2)
    charges["cumulative_rate_cycles"] = (delta * rate.shift(fill_value=0)).cumsum()
    stress = rate * np.exp2((mean_temp - 25) / 10)
    charges["cumulative_thermal_stress"] = (delta * stress.shift(fill_value=0)).cumsum()
    return charges


def cell_trajectory(eoc, pulse):
    # Normalize like-for-like capacity estimates under this cell's operating protocol.
    eoc = eoc.sort_values("timestamp_s", kind="stable").reset_index(drop=True)
    if not eoc.num_cycles_op.is_monotonic_increasing:
        raise ValueError("Operating cycle counter moved backwards")
    operating = eoc.loc[
        eoc.cyc_condition.eq(1) & eoc.cyc_charged.eq(1) & eoc.cap_aged_est_Ah.gt(0)
    ].drop_duplicates("num_cycles_op").rename(columns={
        "num_cycles_op": "cycle", "cap_aged_est_Ah": "capacity_ah",
        "ocv_est_end_V": "voltage_v", "t_end_degC": "temp_c",
    }).copy()
    if operating.empty:
        return operating
    operating["soh_pct"] = (100 * operating.capacity_ah / operating.capacity_ah.iloc[0]).clip(upper=100)
    crossings = operating.loc[operating.soh_pct.le(EOL), "cycle"]
    operating["rul_cycles"] = (crossings.iloc[0] - operating.cycle).clip(lower=0) if len(crossings) else np.nan
    operating["age_days"] = (operating.timestamp_s - operating.timestamp_s.iloc[0]) / 86400
    operating["profile_cycling"] = operating.age_type.eq(3).astype(int)
    charge_history = add_charge_history(eoc)
    history_features = ["initial_voltage_v", "voltage_delta_v", "initial_temp_c", "discharge_voltage_drop_v",
                        "discharge_drop_delta_v", "discharge_drop_slope_50", "temperature_delta_c",
                        "temperature_slope_50", "cumulative_rate_cycles", "cumulative_thermal_stress"]
    if charge_history.empty:
        return operating.iloc[:0]
    operating = operating.join(charge_history[history_features])

    # Each KIT pulse repeats its calculated measurements on 61 waveform samples.
    # Use its final record, at a common SoC and room temperature for all cells.
    selected = pulse.loc[
        pulse.seq_nr.eq(60) & pulse.soc_nom.eq(50) & pulse.is_rt.eq(1)
        & pulse.r_ref_10ms_mOhm.gt(0) & pulse.r_ref_1s_mOhm.gt(0),
        ["timestamp_s", *PULSE],
    ].dropna().sort_values("timestamp_s")
    if selected.empty:
        return operating.iloc[:0]
    clock = eoc[["timestamp_s", "num_cycles_op"]].rename(columns={"num_cycles_op": "pulse_cycle"})
    selected = pd.merge_asof(selected, clock, on="timestamp_s", direction="backward").dropna()
    selected = selected.rename(columns={"timestamp_s": "pulse_time"})
    if selected.empty:
        return operating.iloc[:0]
    # A trailing lookup by (cycle, timestamp) inside this physical cell. Time
    # breaks ties within a cycle so an earlier charge cannot see a later pulse.
    keys = ["pulse_cycle", "pulse_time"]
    history = selected.drop_duplicates(keys, keep="last").set_index(keys, drop=False)
    queries = pd.MultiIndex.from_frame(operating[["cycle", "timestamp_s"]], names=keys)
    prior = history.reindex(queries, method="ffill").reset_index(drop=True)
    merged = pd.concat([operating.reset_index(drop=True), prior], axis=1)
    merged = merged.dropna(subset=PULSE).copy()
    merged["r0_mohm"] = selected.r_ref_1s_mOhm.iloc[0]
    merged["resistance_ratio"] = merged.r_ref_1s_mOhm / merged.r0_mohm
    merged["resistance_delta_mohm"] = merged.r_ref_1s_mOhm - merged.r0_mohm
    merged["resistance_growth_pct"] = 100 * (merged.resistance_ratio - 1)
    # Compare the current carried-forward pulse with the pulse then available.
    # Use the first pulse as the reference if the period starts before it.
    cycles = merged.cycle.to_numpy()
    pulse_cycles = selected.pulse_cycle.to_numpy()
    lag = np.maximum(0, np.searchsorted(pulse_cycles, cycles - HISTORY_CYCLES, side="right") - 1)
    elapsed = np.minimum(HISTORY_CYCLES, cycles - pulse_cycles[0])
    change = merged.r_ref_1s_mOhm.to_numpy() - selected.r_ref_1s_mOhm.to_numpy()[lag]
    merged["resistance_slope_50"] = HISTORY_CYCLES * np.divide(
        change, elapsed, out=np.zeros(len(merged)), where=elapsed > 0,
    )
    merged = merged.replace([np.inf, -np.inf], np.nan).dropna(subset=FEATURES)
    if (merged.pulse_cycle > merged.cycle).any() or (merged.pulse_time > merged.timestamp_s).any():
        raise ValueError("Noncausal pulse assignment")
    return merged


def load_data(directory):
    frames = []
    with ZipFile(directory / "cell_eocv2.zip") as ze, ZipFile(directory / "cell_plsv2.zip") as zp:
        eocs, pulses = csv_members(ze, "eocv2"), csv_members(zp, "plsv2")
        stats = dict(eoc_files=len(eocs), pulse_files=len(pulses), eoc_rows=0, pulse_rows=0)
        for cell, member in eocs.items():
            with ze.open(member) as stream:
                eoc = pd.read_csv(stream, sep=";", usecols=EOC_COLS)
            stats["eoc_rows"] += len(eoc)
            if cell not in pulses:
                if not eoc.empty and eoc.cyc_condition.eq(1).any():
                    raise ValueError(f"Missing pulse member for cycling cell {cell}")
                continue
            with zp.open(pulses[cell]) as stream:
                pulse = pd.read_csv(stream, sep=";", usecols=["timestamp_s", "seq_nr", "soc_nom", "is_rt", *PULSE])
            stats["pulse_rows"] += len(pulse)
            frame = cell_trajectory(eoc, pulse)
            if len(frame) >= 2:
                frames.append(frame.assign(cell_id=cell))
    return pd.concat(frames, ignore_index=True), stats


def neural_benchmark(train, test):
    """Fit scalers only on training cells and mask unknown RUL in the GRU loss."""
    x_scale = StandardScaler().fit(train[FEATURES])
    y_scale = StandardScaler().fit(train[TARGETS])
    x_train, x_test = (x_scale.transform(df[FEATURES]).astype("float32") for df in (train, test))
    y = y_scale.transform(train[TARGETS]).astype("float32")
    try:
        import torch
    except ModuleNotFoundError as exc:
        if exc.name != "torch":
            raise
        predictions = []
        for column in y.T:
            known = np.isfinite(column)
            mlp = MLPRegressor(hidden_layer_sizes=(32, 16), max_iter=60, random_state=SEED)
            mlp.fit(x_train[known], column[known])
            predictions.append(mlp.predict(x_test))
        return "MLPRegressor", y_scale.inverse_transform(np.column_stack(predictions))

    torch.manual_seed(SEED)
    torch.set_num_threads(4)
    # Left-pad only with the same cell's first available observation.
    def histories(frame):
        indices = np.arange(len(frame))
        starts = indices - frame.groupby("cell_id", sort=False).cumcount().to_numpy()
        return torch.from_numpy(np.maximum(indices[:, None] - np.arange(5, -1, -1), starts[:, None]))

    tr, te = histories(train), histories(test)
    x_train, x_test, y = map(torch.from_numpy, (x_train, x_test, y))
    gru = torch.nn.GRU(len(FEATURES), 24, batch_first=True)
    head = torch.nn.Linear(24, 2)
    optimizer = torch.optim.Adam([*gru.parameters(), *head.parameters()], lr=0.003)

    def predict(x):
        _, state = gru(x)
        return head(state[-1])

    for _ in range(8):
        for batch in torch.randperm(len(y)).split(1024):
            target = y[batch]
            valid = torch.isfinite(target)
            loss = (predict(x_train[tr[batch]])[valid] - target[valid]).square().mean()
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
    with torch.no_grad():
        pred = torch.cat([predict(x_test[batch]) for batch in te.split(2048)])
    return "GRU", y_scale.inverse_transform(pred.numpy())


def scores(actual, predicted):
    return dict(rmse=float(root_mean_squared_error(actual, predicted)),
                mae=float(mean_absolute_error(actual, predicted)), r2=float(r2_score(actual, predicted)))


def bounded_lightgbm(*, trees, leaves, feature_fraction):
    # Full uniform DART dropout and a unit learning rate fit each tree to
    # the original target, then store the arithmetic mean of their outputs.
    return LGBMRegressor(boosting_type="dart", n_estimators=trees, num_leaves=leaves,
                         learning_rate=1.0, drop_rate=1.0, skip_drop=0.0,
                         uniform_drop=True, max_drop=trees, boost_from_average=False,
                         subsample=0.8, subsample_freq=1, colsample_bytree=feature_fraction,
                         n_jobs=4, random_state=SEED, verbosity=-1)


def fit_rul(rows, target_scale):
    model = bounded_lightgbm(trees=24, leaves=255, feature_fraction=0.95)
    y = rows.rul_cycles
    weights = np.where(rows.soh_pct.between(70, 90), 2.0, 1.0)
    model.fit(rows[FEATURES], np.log1p(y) if target_scale == "log1p" else y,
              sample_weight=weights)
    if target_scale == "log1p":
        # Decode each tree to cycles before averaging. The booster itself
        # returns cycles, so TreeSHAP can exactly explain its native output.
        booster = model.booster_
        tree_count = booster.num_trees()
        nodes = booster.trees_to_dataframe()
        for leaf in nodes.loc[nodes.left_child.isna()].itertuples():
            leaf_index = int(leaf.node_index.split("L")[1])
            cycles = np.expm1(max(0.0, leaf.value * tree_count))
            booster.set_leaf_output(leaf.tree_index, leaf_index, cycles / tree_count)
    return model


def post_eol_scores(rows, predictions):
    mask = rows.rul_cycles.eq(0) & rows.soh_pct.between(70, EOL)
    post_eol = predictions[mask]
    return dict(rows=len(post_eol), mae_cycles=float(np.abs(post_eol).mean()),
                fraction_within_20_cycles=float((np.abs(post_eol) <= 20).mean()))


def select_rul(train):
    # Never use the outer held-out cells or an individual pack cell to pick a model.
    split = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=SEED + 1)
    ti, vi = next(split.split(train, groups=train.cell_id))
    fitting, validation = (train.iloc[idx].dropna(subset=["rul_cycles"]) for idx in (ti, vi))
    results = {}
    for scale in ("raw", "log1p"):
        model = fit_rul(fitting, scale)
        predictions = model.predict(validation[FEATURES])
        results[scale] = dict(mae_cycles=float(mean_absolute_error(validation.rul_cycles, predictions)),
                              post_eol=post_eol_scores(validation, predictions))
    # The primary requirement is accuracy below EOL, with overall MAE breaking ties.
    chosen = min(results, key=lambda scale: (-results[scale]["post_eol"]["fraction_within_20_cycles"],
                                             results[scale]["mae_cycles"]))
    print(f"RUL inner validation: {results}; selected {chosen}", flush=True)
    return chosen, results


def train_models(train, test):
    models, comparisons, predictions, importance = {}, [], {}, {}
    rul_scale, rul_validation = select_rul(train)
    for name in ("LightGBM", "RandomForest"):
        row = {"model": name}
        for target in TARGETS:
            known = train.dropna(subset=[target])
            if name == "LightGBM" and target == "rul_cycles":
                model = fit_rul(known, rul_scale)
            else:
                model = (bounded_lightgbm(trees=32, leaves=127, feature_fraction=0.85)
                         if name == "LightGBM" else
                         RandomForestRegressor(n_estimators=40, max_depth=16, min_samples_leaf=8,
                                               n_jobs=4, random_state=SEED))
                model.fit(known[FEATURES], known[target])
            pred = model.predict(test[FEATURES])
            valid = test[target].notna()
            row[target] = scores(test.loc[valid, target], pred[valid])
            if name == "LightGBM":
                models[target], predictions[target] = model, pred
                # Explain all test feature rows, including cells with censored RUL.
                explainer = shap.TreeExplainer(model)
                total = np.zeros(len(FEATURES))
                for start in range(0, len(test), 4096):
                    values = explainer.shap_values(test[FEATURES].iloc[start:start + 4096])
                    total += np.abs(values).sum(axis=0)
                importance[target] = sorted(
                    [dict(feature=k, label=LABELS[k], mean_abs_shap=float(v / len(test)))
                     for k, v in zip(FEATURES, total)], key=lambda item: -item["mean_abs_shap"])
            print(name, target, row[target], flush=True)
        comparisons.append(row)
    name, pred = neural_benchmark(train, test)
    row = {"model": name}
    for i, target in enumerate(TARGETS):
        valid = test[target].notna()
        row[target] = scores(test.loc[valid, target], pred[valid, i])
    comparisons.append(row)
    print(row, flush=True)
    rul_diagnostics = dict(target_scale=rul_scale, inner_validation=rul_validation,
                           held_out_post_eol=post_eol_scores(test, predictions["rul_cycles"]))
    return models, comparisons, predictions, importance, rul_diagnostics


def make_pack(train):
    # Choose by measured fade on training cells only. Ranking never uses model output.
    horizon = 500
    candidates = {}
    for cell, rows in train.groupby("cell_id"):
        rows = rows.set_index("cycle", drop=False)
        if (0 in rows.index and rows.loc[0, "age_days"] == 0 and horizon in rows.index
                and rows.profile_cycling.iloc[0] == 0 and rows.rul_cycles.notna().all()):
            candidates[cell] = rows.loc[:horizon]
    final = pd.Series({k: v.soh_pct.iloc[-1] for k, v in candidates.items()})
    nominal = (final[final >= 90] - 94).abs().nsmallest(10).index.tolist()
    moderate = (final[(final > 80) & (final < 90)] - 85).abs().nsmallest(1).index.tolist()
    fast = (final[final <= 80] - 76).abs().nsmallest(1).index.tolist()
    cells = nominal + moderate + fast
    if len(cells) != 12:
        raise ValueError(f"Insufficient pack candidates: {final.describe()}")
    cycles = sorted(set.intersection(*(set(candidates[k].index) for k in cells)))
    if len(cycles) < 101:
        raise ValueError("Too few common observed cycles")
    steps = []
    for step, idx in enumerate(np.rint(np.linspace(0, len(cycles) - 1, 101)).astype(int)):
        cycle = int(cycles[idx])
        samples = []
        for i, cell in enumerate(cells, 1):
            r = candidates[cell].loc[cycle]
            samples.append(dict(cell_id=f"C{i}", source_cell=cell, cycle=cycle,
                                voltage_v=float(r.voltage_v), temp_c=float(r.temp_c),
                                resistance_mohm=float(r.r_ref_1s_mOhm),
                                resistance_growth_pct=float(r.resistance_growth_pct),
                                capacity_ah=float(r.capacity_ah), true_soh_pct=float(r.soh_pct),
                                true_rul_cycles=int(r.rul_cycles),
                                features={k: float(r[k]) for k in FEATURES}))
        steps.append(dict(step=step, pack_cycle=cycle, cells=samples))
    return steps


def held_out_curves(test, predictions):
    curves = []
    frame = test.assign(predicted_soh_pct=predictions["soh_pct"], predicted_rul_cycles=predictions["rul_cycles"])
    for cell, rows in frame.dropna(subset=["rul_cycles"]).groupby("cell_id", sort=True):
        # Stable cell IDs chosen without referencing model errors.
        points = rows.iloc[np.linspace(0, len(rows) - 1, min(101, len(rows)), dtype=int)]
        fields = ["cycle", *TARGETS, "predicted_soh_pct", "predicted_rul_cycles"]
        points = points[fields].rename(columns={k: f"actual_{k}" for k in TARGETS})
        curves.append(dict(cell_id=cell, points=points.to_dict("records")))
        if len(curves) == 2:
            break
    if len(curves) != 2:
        raise ValueError("Need two held-out cells with observed EOL")
    return curves


def main(directory, output):
    frame, stats = load_data(directory)
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=SEED)
    tr, te = next(splitter.split(frame, groups=frame.cell_id))
    train, test = (frame.iloc[idx].reset_index(drop=True) for idx in (tr, te))
    train_ids, test_ids = (sorted(df.cell_id.unique().tolist()) for df in (train, test))
    if set(train_ids) & set(test_ids):
        raise ValueError("Cell leakage across train and test")
    stats.update(cell_count=frame.cell_id.nunique(), rows=len(frame), train_rows=len(train), test_rows=len(test),
                 train_cells=train_ids, test_cells=test_ids, split_seed=SEED, split_method="GroupShuffleSplit",
                 right_censored_cells=sorted(frame.loc[frame.rul_cycles.isna(), "cell_id"].unique().tolist()),
                 rul_train_rows=int(train.rul_cycles.notna().sum()), rul_test_rows=int(test.rul_cycles.notna().sum()))
    print(f"{len(train_ids)} training cells, {len(test_ids)} test cells, {len(frame)} rows", flush=True)
    pack = make_pack(train)
    models, comparison, predictions, importance, rul_diagnostics = train_models(train, test)
    c12 = pack[-1]["cells"][-1]
    x_c12 = pd.DataFrame([c12["features"]], columns=FEATURES)
    rul_diagnostics["pack_c12"] = dict(
        source_cell=c12["source_cell"], cycle=c12["cycle"], true_soh_pct=c12["true_soh_pct"],
        true_rul_cycles=c12["true_rul_cycles"],
        predicted_rul_cycles=float(models["rul_cycles"].predict(x_c12)[0]),
    )
    metadata = dict(feature_names=FEATURES, feature_labels=LABELS, eol_soh_threshold_pct=EOL,
                    baseline_resistance_mohm=float(train.groupby("cell_id").r_ref_1s_mOhm.first().median()))
    report = dict(dataset=stats, model_comparison=comparison, global_shap_importance=importance["rul_cycles"],
                  global_shap_target="rul_cycles", global_shap_by_target=importance, shap_rows=len(test),
                  actual_vs_predicted=held_out_curves(test, predictions), rul_diagnostics=rul_diagnostics,
                  methodology={
                      "population": "Cells with multiple valid regular operating charge capacities and a completed reference pulse. Calendar-only and empty calibration cells have no operating-cycle trajectory.",
                      "soh_pct": "100 times KIT cap_aged_est_Ah divided by the first valid operating-charge capacity of that cell, capped at 100%. One first valid charge per operating cycle.",
                      "rul_cycles": "Cycles to the first observed operating-charge capacity at or below 80% of the initial value. Retain zero labels for all subsequent observations, including below 70%. Cells without a crossing contribute only to SoH supervision.",
                      "pulse_join": "Per physical cell, assign completed 50% SoC room-temperature pulses the last recorded EOC operating cycle, and use the latest available pulse at or before each charge timestamp. Exclude observations before the first usable pulse.",
                      "history_features": "First available pulse and charge telemetry set the per-cell baselines. Voltage and temperature slopes compare the present observation to earlier telemetry. Resistance slope uses pulse measurements available by each endpoint. The thermal stress proxy accumulates cycles weighted by prior mean charge temperature and C-rate, with temperature weight doubling per 10 °C above 25 °C.",
                      "evaluation": "The RUL target scale is selected on an inner training-cell split by the fraction of post-EOL validation predictions within 20 cycles and overall validation MAE for ties. Row-weighted outer metrics use all eligible held-out rows. GRU uses the six most recent observations within each cell, including the current observation.",
                      "lightgbm": "Uniform full-dropout DART with unit learning rate averages subsampled leaf-wise trees. Weight RUL training observations between 70% and 90% SoH by two. For the log1p variant, decode each tree's leaves to cycles before averaging so native predictions and TreeSHAP contributions are in cycles.",
                      "pack": "Twelve training trajectories with known threshold cycles, sampled at the same 101 observed cycles from 0 to 500. At cycle 500, select ten cells closest to 94% among those at or above 90%, one closest to 85% between 80% and 90%, and one closest to 76% at or below 80%.",
                  })
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp)
        for target, name in zip(TARGETS, ["soh_model.joblib", "rul_model.joblib"]):
            joblib.dump(models[target], staging / name, compress=3)
        for name, payload in [("feature_metadata", metadata), ("model_report", report), ("pack_trajectories", pack)]:
            (staging / f"{name}.json").write_text(json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8")
        for path in staging.iterdir():
            path.replace(output / path.name)
    print(f"Exported models and reports to {output}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--artifacts", type=Path, default=ARTIFACTS)
    args = parser.parse_args()
    main(args.data_dir, args.artifacts)
