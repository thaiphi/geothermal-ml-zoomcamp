"""Run the Saturday cutoff sensitivity using the saved weekly tree configuration."""

import argparse
import json
import runpy
import subprocess
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits


HERE = Path(__file__).resolve().parent
CUTOFF = date(2025, 8, 4)
DAY = timedelta(days=1)
WEEK = 7 * DAY
THRESHOLDS = (500, 1000, 1500, 2000, 3000)
MIN_SWITCHES = 10
EXPECTED = [(150, 42), (192, 46), (238, 50), (289, 49), (339, 40), (380, 45)]
ARMS = ("persistence", "tree_raw")


def scores(rows, arms):
    actual = np.array([row["actual"] for row in rows])
    reports = {}
    baseline_errors = np.abs(np.array([row["persistence"] for row in rows]) - actual)
    for arm in arms:
        forecasts = np.array([row[arm] for row in rows])
        if not np.isfinite(forecasts).all():
            raise ValueError(f"Nonfinite forecasts for {arm}")
        errors = np.abs(forecasts - actual)
        delta = (errors - baseline_errors).mean(axis=1)
        reports[arm] = {
            "mae_kw": float(errors.mean()), "delta_vs_persistence_kw": float(delta.mean()),
            "by_lead_kw": errors.mean(axis=0).tolist(),
            "week_wins": int((delta < -1e-9).sum()), "week_losses": int((delta > 1e-9).sum()),
            "negative": int((forecasts < 0).sum()), "above_20000": int((forecasts > 20000).sum()),
        }
    return {"weeks": len(rows), "complete_history": sum(row["spread_kw"] is not None for row in rows), **reports}


def qualifies(row, threshold):
    return threshold is not None and row["spread_kw"] is not None and row["spread_kw"] >= threshold


def choose_threshold(earlier):
    candidates = []
    for threshold in THRESHOLDS:
        selected = [row for row in earlier if qualifies(row, threshold)]
        if len(selected) >= MIN_SWITCHES:
            earlier_delta = sum(row["tree_delta_kw"] for row in selected) / len(earlier)
            if earlier_delta < 0:
                candidates.append((earlier_delta, threshold))
    return min(candidates, default=(0.0, None))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    started = time.perf_counter()
    sunday_config = runpy.run_path(str(HERE / "weekly-nonlinear.py"))
    tree_config, features = sunday_config["TREE"], sunday_config["features"]
    payload = json.loads(subprocess.check_output(
        ["node", "weekly-ridge.mjs", "--export-saturday-plant-development"], cwd=HERE, encoding="utf-8"
    ))
    if payload["reserve"] != CUTOFF.isoformat() or payload["inputDayOffset"] != -1 or payload["lags"] != [0, 1, 6]:
        raise ValueError("Unexpected export cutoff or lag contract")
    columns = payload["columns"]
    if columns != ["net_to_grid_kw", "geo_supply_temp_f", "geo_exit_temp_f", "geo_exit_flow_gpm", "ambient_temp_f"]:
        raise ValueError("Unexpected plant columns")
    weeks = payload["weeks"]
    if len(weeks) != 426:
        raise ValueError("Unexpected number of Saturday-eligible development weeks")
    for row in weeks:
        row["origin"] = date(1970, 1, 1) + DAY * (row["day"] // 86400000)
        if (row["origin"].weekday() != 6 or row["origin"] + WEEK >= CUTOFF
                or len(row["y"]) != 7 or not all(0 <= y <= 20000 for y in row["y"])
                or len(row["history"]) != 7 or row["history"][-1] is None
                or row["history"][-1] != row["raw"][0] or len(row["raw"]) != 33):
            raise ValueError("Invalid Saturday development week")
    batches = []
    for year, expected in zip(range(2019, 2025), EXPECTED, strict=True):
        first, end = date(year, 8, 4), date(year + 1, 8, 4)
        training = [row for row in weeks if row["origin"] + WEEK < first]
        validation = [row for row in weeks if first <= row["origin"] and row["origin"] + WEEK < end]
        if (len(training), len(validation)) != expected:
            raise ValueError(f"Unexpected development cohort for fold {year}")
        batches.append((year, training, validation))

    predictions, fold_reports = [], []
    fits = 0
    with threadpool_limits(limits=1):
        for year, training, validation in batches:
            fold_started = time.perf_counter()
            training_x, validation_x = features(training, validation, "raw")
            training_saturday = np.array([row["history"][-1] for row in training])[:, None]
            training_y = (np.array([row["y"] for row in training]) - training_saturday) / 1000
            saturday = np.array([row["history"][-1] for row in validation])[:, None]
            leads = []
            for target in training_y.T:
                fits += 1
                leads.append(HistGradientBoostingRegressor(**tree_config).fit(training_x, target).predict(validation_x))
            forecasts = saturday + 1000 * np.stack(leads, axis=1)
            earlier_delta, threshold = choose_threshold(predictions)
            rows = []
            for row, forecast in zip(validation, forecasts, strict=True):
                actual = row["y"]
                history = row["history"]
                input_day = row["origin"] - DAY
                baseline = [history[-1]] * 7
                prediction = {
                    "fold": year, "origin": row["origin"].isoformat(), "input_date": input_day.isoformat(),
                    "feature_dates": [(input_day - lag * DAY).isoformat() for lag in payload["lags"]],
                    "history": history, "spread_kw": None if None in history else max(history) - min(history),
                    "actual": actual, "persistence": baseline, "tree_raw": forecast.tolist(),
                    "tree_delta_kw": float(np.mean(np.abs(forecast - actual) - np.abs(np.array(baseline) - actual))),
                }
                fixed_switch = qualifies(prediction, 2000)
                policy_switch = qualifies(prediction, threshold)
                prediction.update(fixed_switch=fixed_switch, policy_switch=policy_switch,
                                  fixed_2000=prediction["tree_raw"] if fixed_switch else baseline,
                                  chronological_policy=(prediction["tree_raw"] if policy_switch else baseline) if predictions else None)
                rows.append(prediction)
            arms = (*ARMS, "fixed_2000", "chronological_policy") if predictions else (*ARMS, "fixed_2000")
            fold_reports.append({"year": year, "train": len(training), "tree_fits": len(leads),
                                 "timing_s": time.perf_counter() - fold_started,
                                 "earlier_weeks": len(predictions), "selected_threshold_kw": threshold,
                                 "earlier_policy_delta_kw": earlier_delta,
                                 "fixed_switches": sum(row["fixed_switch"] for row in rows),
                                 "chronological_switches": sum(row["policy_switch"] for row in rows),
                                 **scores(rows, arms)})
            predictions.extend(rows)
    if fits != 42 or len(predictions) != 272 or len({row["origin"] for row in predictions}) != 272:
        raise ValueError("Unexpected fit or prediction manifest")

    # The Sunday predictions supply comparison dates and equality checks only, after all fits and policy choices.
    source = json.loads((HERE / "WEEKLY_NONLINEAR_DEVELOPMENT.json").read_text(encoding="utf-8-sig"))
    sunday_targets = {row["origin"]: row["actual"] for row in source["predictions"]}
    matched = [row for row in predictions if row["origin"] in sunday_targets]
    if len(matched) != 271 or any(row["actual"] != sunday_targets[row["origin"]] for row in matched):
        raise ValueError("Unexpected dates or targets on the Sunday overlap")
    later = [row for row in predictions if row["chronological_policy"] is not None]
    switched = [row for row in later if row["policy_switch"]]
    fixed = [row for row in predictions if row["fixed_switch"]]
    result = {
        "cutoff_exclusive": str(CUTOFF), "development_manifest_sha256": payload["developmentManifestSha256"],
        "eligibility": "eligible Saturday net export and all following Monday–Sunday net export targets",
        "issue_assumption": "reports dated through Saturday assumed available; timestamps unknown",
        "feature_lags_from_saturday": payload["lags"], "columns": columns, "tree_config": tree_config,
        "candidate_thresholds_kw": THRESHOLDS, "minimum_earlier_switches": MIN_SWITCHES,
        "scalar_tree_fits": fits, "elapsed_s": time.perf_counter() - started,
        "versions": {"numpy": np.__version__, "sklearn": sklearn.__version__},
        "pooled": scores(predictions, (*ARMS, "fixed_2000")),
        "pooled_fixed_switched": scores(fixed, ARMS) if fixed else None,
        "chronological_test": {"switches": len(switched), **scores(later, (*ARMS, "fixed_2000", "chronological_policy"))},
        "chronological_switched": scores(switched, ARMS) if switched else None,
        "sunday_overlap": scores(matched, (*ARMS, "fixed_2000")),
        "sunday_overlap_chronological_test": scores([row for row in matched if row["chronological_policy"] is not None],
                                                    (*ARMS, "chronological_policy")),
        "folds": fold_reports, "predictions": predictions,
    }
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, allow_nan=False)
        handle.write("\n")
    for name in ("pooled", "chronological_test", "sunday_overlap", "sunday_overlap_chronological_test"):
        group = result[name]
        print(name, group["weeks"], {arm: round(group[arm]["mae_kw"], 2) for arm in group if isinstance(group[arm], dict)})
    print(f"{fits} fits, {len(switched)} chronological switches, {len(fixed)} fixed switches, {result['elapsed_s']:.2f}s")


if __name__ == "__main__":
    main()
