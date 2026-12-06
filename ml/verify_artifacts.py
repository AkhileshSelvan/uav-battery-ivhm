"""Verify the five-file contract, pack provenance, held-out split and live TreeSHAP."""

import argparse
import json
import math
from pathlib import Path
from zipfile import ZipFile

import joblib
from lightgbm import LGBMRegressor
import numpy as np
import pandas as pd
import shap
from sklearn.model_selection import GroupShuffleSplit

from inspect_data import csv_members
from train_pipeline import FEATURES, cell_trajectory


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_sources(directory, pack):
    """Independent exact-cycle lookup from the raw EOC rows and prior pulse records."""
    with ZipFile(directory / "cell_eocv2.zip") as ze, ZipFile(directory / "cell_plsv2.zip") as zp:
        eocs, pulses = csv_members(ze, "eocv2"), csv_members(zp, "plsv2")
        for position, initial in enumerate(pack[0]["cells"]):
            cell = initial["source_cell"]
            with ze.open(eocs[cell]) as stream:
                eoc = pd.read_csv(stream, sep=";").sort_values("timestamp_s", kind="stable")
            with zp.open(pulses[cell]) as stream:
                pulse = pd.read_csv(stream, sep=";").sort_values("timestamp_s", kind="stable")
            full = cell_trajectory(eoc, pulse).set_index("cycle", drop=False)
            # Keep the sample mask but change capacity-derived labels. Then
            # remove future raw telemetry to exercise the causal feature contract.
            modified = eoc.copy()
            valid_capacity = modified.cap_aged_est_Ah.gt(0)
            modified.loc[valid_capacity, "cap_aged_est_Ah"] *= np.linspace(1, 0.5, valid_capacity.sum())
            charges = eoc.query("cyc_condition == 1 and cyc_charged == 1 and cap_aged_est_Ah > 0")
            charges = charges.drop_duplicates("num_cycles_op").set_index("num_cycles_op")
            ratios = charges.cap_aged_est_Ah / charges.cap_aged_est_Ah.iloc[0]
            eol = ratios[ratios <= 0.8].index[0]
            ref_pulses = pulse.query("seq_nr == 60 and is_rt == 1 and soc_nom == 50 and r_ref_1s_mOhm > 0 and r_ref_10ms_mOhm > 0").dropna(subset=["t_avg_degC"])
            for step in (pack[0], pack[25], pack[75], pack[-1]):
                end = charges.loc[step["pack_cycle"], "timestamp_s"]
                prefix = cell_trajectory(modified.loc[modified.timestamp_s <= end],
                                         pulse.loc[pulse.timestamp_s <= end])
                pd.testing.assert_frame_equal(full.loc[prefix.cycle, FEATURES].reset_index(drop=True),
                                              prefix[FEATURES].reset_index(drop=True),
                                              check_dtype=False)
            for step in pack:
                observation = step["cells"][position]
                cycle = observation["cycle"]
                ref = charges.loc[cycle]
                last = ref_pulses.loc[ref_pulses.timestamp_s <= ref.timestamp_s].iloc[-1]
                features = observation["features"]
                np.testing.assert_allclose(list(features.values()), full.loc[cycle, FEATURES].to_numpy(),
                                           err_msg=f"Causal history for {cell} at cycle {cycle}")
                np.testing.assert_allclose(
                    [observation["capacity_ah"], observation["true_soh_pct"], observation["true_rul_cycles"],
                     observation["voltage_v"], observation["temp_c"], observation["resistance_mohm"],
                     features["r_ref_10ms_mOhm"], features["t_avg_degC"], features["resistance_growth_pct"]],
                    [ref.cap_aged_est_Ah, min(100, 100 * ratios.loc[cycle]), max(0, eol - cycle),
                     ref.ocv_est_end_V, ref.t_end_degC, last.r_ref_1s_mOhm, last.r_ref_10ms_mOhm,
                     last.t_avg_degC, 100 * (last.r_ref_1s_mOhm / ref_pulses.r_ref_1s_mOhm.iloc[0] - 1)],
                    err_msg=f"{cell} at cycle {cycle}")


def verify(directory, data_dir):
    def read(name):
        return json.loads((directory / name).read_text(encoding="utf-8"))

    meta = read("feature_metadata.json")
    report = read("model_report.json")
    pack = read("pack_trajectories.json")
    features = meta["feature_names"]
    require(len(features) == len(set(features)) and set(features) == set(meta["feature_labels"]), "Feature labels")
    require(meta["baseline_resistance_mohm"] > 0 and meta["eol_soh_threshold_pct"] == 80, "Metadata thresholds")
    stats = report["dataset"]
    train, test = set(stats["train_cells"]), set(stats["test_cells"])
    require(train.isdisjoint(test) and len(train | test) == stats["cell_count"], "Group leakage or cell count")
    ids = np.array(sorted(train | test))
    tr, te = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=stats["split_seed"]).split(ids, groups=ids))
    require(train == set(ids[tr]) and test == set(ids[te]), "Split failed deterministic replay")
    require(stats["train_rows"] + stats["test_rows"] == stats["rows"], "Row counts")
    require(report["shap_rows"] == stats["test_rows"], "Held-out SHAP coverage")
    require([s["step"] for s in pack] == list(range(101)), "Pack steps")
    require(all(np.diff([s["pack_cycle"] for s in pack]) > 0), "Pack cycle order")
    sources = [c["source_cell"] for c in pack[0]["cells"]]
    require(len(set(sources)) == 12 and set(sources) <= train, "Pack sources")
    records = []
    for step in pack:
        cells = step["cells"]
        require([c["source_cell"] for c in cells] == sources, "Pack source order")
        require([c["cell_id"] for c in cells] == [f"C{i}" for i in range(1, 13)], "Pack IDs")
        for initial, cell in zip(pack[0]["cells"], cells):
            require(cell["cycle"] == step["pack_cycle"], "Pack synchronization")
            f = cell["features"]
            require(list(f) == features, "Pack feature order")
            require(0 < cell["true_soh_pct"] <= 100 and cell["true_rul_cycles"] >= 0, "Pack targets")
            require(cell["true_rul_cycles"] == max(0, initial["true_rul_cycles"] - cell["cycle"]), "Pack EOL")
            np.testing.assert_allclose([f["cycle"], f["voltage_v"], f["temp_c"], f["r_ref_1s_mOhm"],
                                        f["resistance_growth_pct"]],
                                       [cell["cycle"], cell["voltage_v"], cell["temp_c"], cell["resistance_mohm"],
                                        cell["resistance_growth_pct"]])
            records.append(f)
    last = [c["true_soh_pct"] for c in pack[-1]["cells"]]
    require(min(last[:10]) >= 90 and 80 < last[10] < 90 and last[11] <= 80, "Pack stress ordering")
    comparison = report["model_comparison"]
    names = {r["model"] for r in comparison}
    require(len(comparison) == 3 and {"LightGBM", "RandomForest"} <= names and bool(names & {"GRU", "MLPRegressor"}), "Benchmarks")
    points = report["actual_vs_predicted"]
    require(len({c["cell_id"] for c in points}) == 2 and all(c["cell_id"] in test and c["points"] for c in points), "Held-out curves")
    x = pd.DataFrame(records, columns=features)
    require(np.isfinite(x).all().all(), "Nonfinite pack features")
    for target, name in [("soh_pct", "soh_model"), ("rul_cycles", "rul_model")]:
        for row in comparison:
            require(all(math.isfinite(row[target][k]) for k in ("rmse", "mae", "r2")), "Benchmark metrics")
        importance = report["global_shap_by_target"][target]
        require({v["feature"] for v in importance} == set(features) and
                all(math.isfinite(v["mean_abs_shap"]) and v["mean_abs_shap"] >= 0 for v in importance), "SHAP importance")
        model = joblib.load(directory / f"{name}.joblib")
        require(isinstance(model, LGBMRegressor) and model.feature_name_ == features, "Model schema")
        # Summing tree-wise extrema bounds even feature combinations absent from the pack.
        nodes = model.booster_.trees_to_dataframe()
        bounds = nodes.loc[nodes.left_child.isna()].groupby("tree_index").value.agg(["min", "max"]).sum()
        require(bounds["min"] >= -1e-8 and (target != "soh_pct" or bounds["max"] <= 100 + 1e-8),
                f"{target} has unphysical leaf bounds {bounds.to_dict()}")
        prediction = model.predict(x, validate_features=True)
        explanation = shap.TreeExplainer(model)(x)
        require(explanation.values.shape == x.shape and np.isfinite(prediction).all(), "Live inference")
        reconstructed = explanation.base_values + explanation.values.sum(axis=1)
        np.testing.assert_allclose(reconstructed, prediction, rtol=1e-8, atol=1e-6)
        if target == "rul_cycles":
            c12 = pack[-1]["cells"][-1]
            diagnostic = report["rul_diagnostics"]["pack_c12"]
            require(c12["cycle"] == diagnostic["cycle"] == 500 and c12["true_rul_cycles"] == 0,
                    "C12 cycle-500 EOL fixture")
            require(0 <= prediction[-1] <= 20, f"C12 cycle 500 predicts {prediction[-1]:.2f} cycles")
            np.testing.assert_allclose(prediction[-1], diagnostic["predicted_rul_cycles"])
            print(f"C12 at cycle 500: {c12['true_soh_pct']:.2f}% measured SoH, {prediction[-1]:.2f} predicted RUL cycles")
        print(f"{target}: {len(x)} live predictions, max SHAP reconstruction error {np.abs(reconstructed - prediction).max():.3g}")
    if data_dir is not None:
        check_sources(data_dir, pack)
        print("All 1,212 pack records match the archives. History features pass prefix and label-invariance checks.")
    print(f"Verified five artifacts, {len(train)}/{len(test)} disjoint cells, 101 synchronized steps and {sorted(names)}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=Path(__file__).resolve().parent / "artifacts")
    parser.add_argument("--data-dir", type=Path, help="Also verify every pack record against the source ZIPs")
    args = parser.parse_args()
    verify(args.artifacts, args.data_dir)
