"""Refit the fixed two-seed raw neural comparison and export a self-contained ONNX graph."""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import warnings

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
import onnxruntime as ort
import sklearn
from sklearn.exceptions import ConvergenceWarning
from sklearn.impute import SimpleImputer
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits


SPEC = importlib.util.spec_from_file_location("weekly_experiment", Path(__file__).with_name("weekly-nonlinear.py"))
experiment = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(experiment)

CUTOFF = "2025-08-04"
SOURCE = "bb836eb083ddc22bca405f9c38418156e2015351c6d44b240a2ca57e853870b7"
COLUMNS = ["net_to_grid_kw", "geo_supply_temp_f", "geo_exit_temp_f", "geo_exit_flow_gpm", "ambient_temp_f"]
PARITY_ATOL_KW = 0.02


def graph_for(selected, fill, mean, scale, models):
    nodes, constants = [], []

    def data(name, values, dtype=np.float32):
        constants.append(numpy_helper.from_array(np.asarray(values, dtype=dtype), name))
        return name

    def op(kind, output, *inputs, **attrs):
        nodes.append(helper.make_node(kind, list(inputs), [output], **attrs))
        return output

    kept = op("Gather", "observed", "plant_inputs", data("selected", selected, np.int64), axis=1)
    filled = op("Where", "filled", op("IsNaN", "missing", kept), data("median", fill), kept)
    centered = op("Sub", "centered", filled, data("mean", mean))
    standard = op("Div", "standard", centered, data("scale", scale))
    features = op("Clip", "features", standard, data("min_z", -5), data("max_z", 5))
    outputs = []
    for i, model in enumerate(models):
        hidden = op("MatMul", f"hidden_linear_{i}", features, data(f"hidden_w_{i}", model.coefs_[0]))
        hidden = op("Add", f"hidden_bias_{i}", hidden, data(f"hidden_b_{i}", model.intercepts_[0]))
        hidden = op("Tanh", f"hidden_{i}", hidden)
        output = op("MatMul", f"output_linear_{i}", hidden, data(f"output_w_{i}", model.coefs_[1]))
        outputs.append(op("Add", f"residual_{i}", output, data(f"output_b_{i}", model.intercepts_[1])))
    residual = op("Mean", "mean_residual_mw", *outputs)
    residual_kw = op("Mul", "residual_kw", residual, data("kw_per_mw", 1000))
    baseline = op("Gather", "sunday_kw", "plant_inputs", data("baseline_index", [0], np.int64), axis=1)
    op("Add", "net_export_kw", residual_kw, baseline)
    graph = helper.make_graph(nodes, "lightning_dock_weekly_mlp",
                              [helper.make_tensor_value_info("plant_inputs", TensorProto.FLOAT, [None, 33])],
                              [helper.make_tensor_value_info("net_export_kw", TensorProto.FLOAT, [None, 7])],
                              constants)
    return helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=8,
                             producer_name="lightning-dock-zoomcamp")


def train(manifest_path, output_dir):
    from datetime import date, timedelta

    raw_manifest = manifest_path.read_bytes()
    manifest = json.loads(raw_manifest)
    if (manifest["reserve"] != CUTOFF or manifest["archiveSha256"] != SOURCE
            or manifest["columns"] != COLUMNS or manifest["lags"] != [0, 1, 6]):
        raise ValueError("Unexpected source or training manifest schema")
    weeks = manifest["weeks"]
    origins = [date(1970, 1, 1) + timedelta(days=row["day"] // 86400000) for row in weeks]
    if (len(weeks) != 429 or len(set(origins)) != 429
            or any(d.weekday() != 6 or d + timedelta(days=7) >= date.fromisoformat(CUTOFF) for d in origins)):
        raise ValueError("Expected 429 distinct development Sundays with seven pre-reserve targets each")
    if origins != sorted(origins):
        raise ValueError("Expected chronological input")
    inputs = np.asarray([row["raw"] for row in weeks], dtype=float)
    actual = np.asarray([row["y"] for row in weeks], dtype=float)
    if (inputs.shape != (429, 33) or actual.shape != (429, 7)
            or np.isinf(inputs).any() or not np.isfinite(inputs[:, 0]).all()
            or not np.isfinite(actual).all() or not (((0 <= actual) & (actual <= 20000)).all())):
        raise ValueError("Unexpected training values")
    present = np.isfinite(inputs).any(axis=0)
    imputer = SimpleImputer(strategy="median")
    filled = imputer.fit_transform(inputs[:, present])
    scaler = StandardScaler().fit(filled)
    useful = scaler.var_ > 1e-12
    training = np.clip(scaler.transform(filled)[:, useful], -5, 5)
    y = (actual - inputs[:, :1]) / 1000
    models, fit_log = [], []
    with threadpool_limits(limits=1):
        for seed in experiment.SEEDS:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", ConvergenceWarning)
                model = MLPRegressor(**experiment.NEURAL, random_state=seed).fit(training, y)
            models.append(model)
            fit_log.append({"seed": seed, "iterations": int(model.n_iter_),
                            "warnings": [str(w.message) for w in caught]})
    graph = graph_for(np.flatnonzero(present)[useful], imputer.statistics_[useful],
                      scaler.mean_[useful], scaler.scale_[useful], models)
    onnx.checker.check_model(graph, full_check=True)
    artifact = graph.SerializeToString()
    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    session = ort.InferenceSession(artifact, options, providers=["CPUExecutionProvider"])
    with threadpool_limits(limits=1):
        expected = inputs[:, :1] + 1000 * np.mean([model.predict(training) for model in models], axis=0)
    exported = session.run(["net_export_kw"], {"plant_inputs": inputs.astype(np.float32)})[0]
    np.testing.assert_allclose(exported, expected, atol=PARITY_ATOL_KW, rtol=0)
    metadata = {
        "model": "neural", "artifact_sha256": hashlib.sha256(artifact).hexdigest(),
        "source_archive_sha256": SOURCE, "development_manifest_sha256": hashlib.sha256(raw_manifest).hexdigest(),
        "development_cutoff_exclusive": CUTOFF, "development_weeks": len(weeks),
        "first_origin": min(origins).isoformat(), "last_origin": max(origins).isoformat(),
        "columns": COLUMNS, "lags": [0, 1, 6], "features": 33,
        "nn_config": experiment.NEURAL, "fits": fit_log, "reserve_scored": False,
        "versions": {"numpy": np.__version__, "scikit_learn": sklearn.__version__,
                     "onnx": onnx.__version__, "onnxruntime": ort.__version__},
        "export_parity_max_kw": float(np.max(np.abs(exported - expected))),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "weekly_neural.onnx").write_bytes(artifact)
    (output_dir / "weekly_neural.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    train(args.manifest, args.output_dir)
