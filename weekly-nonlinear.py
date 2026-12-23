"""Run the fixed plant-only weekly development batch and save paired predictions."""

import argparse
import json
import subprocess
import time
import warnings
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.exceptions import ConvergenceWarning
from sklearn.impute import SimpleImputer
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits


HERE = Path(__file__).resolve().parent
CUTOFF = date(2025, 8, 4)
WEEK = timedelta(days=7)
EXPECTED = [(150, 42, 39), (192, 48, 44), (240, 49, 49), (290, 49, 48), (340, 41, 36), (382, 46, 45)]
SEEDS = (13, 29)
TREE = dict(max_depth=2, max_iter=75, learning_rate=0.05, min_samples_leaf=20,
            l2_regularization=1.0, early_stopping=False, random_state=13)
NEURAL = dict(hidden_layer_sizes=(16,), activation="tanh", solver="lbfgs",
              alpha=5.0, max_iter=250, max_fun=3500, tol=1e-4)
ARMS = ["persistence", "tree_raw", "tree_heat", "mlp_raw", "mlp_heat"]


def features(train, validation, key):
    training = np.asarray([r[key] for r in train], dtype=float)
    testing = np.asarray([r[key] for r in validation], dtype=float)
    present = np.isfinite(training).any(axis=0)
    imputer = SimpleImputer(strategy="median")
    filled = imputer.fit_transform(training[:, present])
    test_filled = imputer.transform(testing[:, present])
    scale = StandardScaler().fit(filled)
    useful = scale.var_ > 1e-12
    # Bound standardized inputs with one fixed rule for both arms.
    return [np.clip(scale.transform(x)[:, useful], -5, 5) for x in (filled, test_filled)]


def fit_pair(train, validation, key, neural_config, fit_trees):
    x, xv = features(train, validation, key)
    sunday = np.asarray([r["history"][-1] for r in train], dtype=float)[:, None]
    y = (np.asarray([r["y"] for r in train]) - sunday) / 1000
    tree = None
    if fit_trees:
        tree = np.stack([HistGradientBoostingRegressor(**TREE).fit(x, target).predict(xv)
                         for target in y.T], axis=1)
    seed_predictions = []
    converged = []
    for seed in SEEDS:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ConvergenceWarning)
            model = MLPRegressor(**neural_config, random_state=seed).fit(x, y)
        warning = any(issubclass(item.category, ConvergenceWarning) for item in caught)
        converged.append(dict(seed=seed, iterations=int(model.n_iter_), convergence_warning=warning))
        seed_predictions.append(model.predict(xv))
    return tree, np.stack(seed_predictions), converged


def summarize(rows):
    actual = np.asarray([r["actual"] for r in rows])
    matched = [r for r in rows if r["last_week_day"] is not None]
    result = {"weeks": len(rows), "matched": len(matched)}
    for arm in ARMS:
        prediction = np.asarray([r[arm] for r in rows])
        if not np.isfinite(prediction).all():
            raise ValueError(f"Nonfinite forecast for {arm}")
        err = np.abs(prediction - actual)
        result[arm] = dict(mae_kw=float(err.mean()), by_lead_kw=err.mean(axis=0).tolist(),
                           outside_screen=int(((prediction < 0) | (prediction > 20000)).sum()))
    for arm in ["last_week_day", *ARMS[1:]]:
        gaps = []
        for r in matched:
            day = r["last_week_day"] if arm == "last_week_day" else int(np.argmin(r[arm]))
            gaps.append(r["actual"][day] - min(r["actual"]))
        result.setdefault(arm, {}).update(gap_kw=float(np.mean(gaps)),
                                          minimum_hits=sum(g == 0 for g in gaps))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mlp-followup", type=Path, help="Reuse recorded trees and raise only the neural optimizer cap")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    started = time.perf_counter()
    payload = json.loads(subprocess.check_output(
        ["node", "weekly-ridge.mjs", "--export-plant-development"], cwd=HERE, encoding="utf-8"))
    if payload["reserve"] != CUTOFF.isoformat() or len(payload["weeks"]) != 429:
        raise ValueError("Unexpected development manifest")
    columns = ["net_to_grid_kw", "geo_supply_temp_f", "geo_exit_temp_f",
               "geo_exit_flow_gpm", "ambient_temp_f"]
    if payload["columns"] != columns or payload["lags"] != [0, 1, 6]:
        raise ValueError("Unexpected feature contract")
    weeks = payload["weeks"]
    for week in weeks:
        week["origin"] = date(1970, 1, 1) + timedelta(days=week["day"] // 86400000)
        if week["origin"] + WEEK >= CUTOFF or week["raw"] != week["augmented"][:-3]:
            raise ValueError("Cutoff or paired inputs violated")
    previous = json.loads((HERE / "WEEKLY_PLANT_DEVELOPMENT_ALPHA_1.json").read_text(encoding="utf-8-sig"))
    reference = {r["origin"]: r for r in previous["predictions"]}
    fit_trees = args.mlp_followup is None
    neural_config = NEURAL.copy()
    if not fit_trees:
        initial = json.loads(args.mlp_followup.read_text(encoding="utf-8-sig"))
        if initial["archive_sha256"] != payload["archiveSha256"] or initial["cutoff_exclusive"] != CUTOFF.isoformat():
            raise ValueError("Follow-up inputs differ from initial run")
        reuse = {r["origin"]: r for r in initial["predictions"]}
        neural_config.update(max_iter=750, max_fun=6000)
    scores, predictions, run_log = [], [], []
    with threadpool_limits(limits=1):
        for year, expected in zip(range(2019, 2025), EXPECTED, strict=True):
            first, end = date(year, 8, 4), date(year + 1, 8, 4)
            train = [w for w in weeks if w["origin"] + WEEK < first]
            validation = [w for w in weeks if first <= w["origin"] and w["origin"] + WEEK < end]
            counts = (len(train), len(validation), sum(None not in w["history"] for w in validation))
            if counts != expected:
                raise ValueError(f"Unexpected fold {year}: {counts}")
            fold_started = time.perf_counter()
            sunday = np.asarray([r["history"][-1] for r in validation])[:, None]
            fitted = {}
            for key, label in [("raw", "raw"), ("augmented", "heat")]:
                trees, networks, status = fit_pair(train, validation, key, neural_config, fit_trees)
                if fit_trees:
                    fitted["tree_" + label] = sunday + 1000 * trees
                else:
                    fitted["tree_" + label] = np.asarray([reuse[w["origin"].isoformat()]["tree_" + label]
                                                          for w in validation])
                fitted["mlp_" + label] = sunday + 1000 * networks.mean(axis=0)
                fitted["mlp_" + label + "_seeds"] = sunday[None, :, :] + 1000 * networks
                run_log.append(dict(fold=year, input=label, tree_fits=7 if fit_trees else 0, mlp_fits=2, mlp=status))
            rows = []
            for i, w in enumerate(validation):
                last = int(np.argmin(w["history"])) if None not in w["history"] else None
                r = dict(origin=w["origin"].isoformat(), actual=w["y"], persistence=[float(sunday[i, 0])] * 7,
                         last_week_day=last, origin_heat=w["originHeat"], **{k: fitted[k][i].tolist() for k in ARMS[1:]},
                         **{k: fitted[k][:, i, :].tolist() for k in fitted if k.endswith("_seeds")})
                prior = reference[r["origin"]]
                if (r["actual"], r["persistence"], last) != (prior["actual"], prior["persistence"], prior["lastWeekDay"]):
                    raise ValueError("Baseline or target differs from Ridge experiment")
                rows.append(r)
            predictions.extend(rows)
            scores.append(dict(year=year, train=len(train), elapsed_s=time.perf_counter()-fold_started, **summarize(rows)))
    if len(predictions) != 275 or len({r["origin"] for r in predictions}) != 275:
        raise ValueError("Unexpected prediction manifest")
    pooled = summarize(predictions)
    for arm in ["mlp_raw", "mlp_heat"]:
        pooled[arm]["seed_mae_kw"] = [
            float(np.mean([abs(p - y) for r in predictions
                           for p, y in zip(r[arm + "_seeds"][i], r["actual"], strict=True)]))
            for i in range(len(SEEDS))]
    result = dict(cutoff_exclusive=CUTOFF.isoformat(), archive_sha256=payload["archiveSha256"],
                  library_versions=dict(sklearn=sklearn.__version__, numpy=np.__version__), columns=columns, lags=payload["lags"],
                  tree_config=TREE, mlp_config=neural_config, mlp_seeds=SEEDS, threads=1,
                  tree_prediction_source=str(args.mlp_followup) if not fit_trees else None,
                  scalar_tree_fits=sum(r["tree_fits"] for r in run_log), mlp_fits=sum(r["mlp_fits"] for r in run_log),
                  elapsed_s=time.perf_counter()-started, pooled=pooled, folds=scores, run_log=run_log, predictions=predictions)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, allow_nan=False)
    print(json.dumps({k: v for k, v in result.items() if k in ("elapsed_s", "scalar_tree_fits", "mlp_fits", "pooled")}, indent=2))


if __name__ == "__main__":
    main()
