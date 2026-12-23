"""ONNX inference for the optional weekly neural comparison."""

from datetime import date, timedelta
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import onnxruntime as ort


COLUMNS = ("net_to_grid_kw", "geo_supply_temp_f", "geo_exit_temp_f",
           "geo_exit_flow_gpm", "ambient_temp_f")
LAGS = (0, 1, 6)
REPORT_FIELDS = {"date", *COLUMNS, "heat_triplet_common_report"}
MODEL_FOLDER = Path(__file__).resolve().parent / "models"


@lru_cache(maxsize=1)
def session():
    metadata = json.loads((MODEL_FOLDER / "weekly_neural.json").read_text(encoding="utf-8"))
    artifact = (MODEL_FOLDER / "weekly_neural.onnx").read_bytes()
    if metadata["artifact_sha256"] != hashlib.sha256(artifact).hexdigest():
        raise RuntimeError("Neural model checksum mismatch")
    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    return ort.InferenceSession(artifact, options, providers=["CPUExecutionProvider"])


def feature_row(issue_date, sunday_power, reports):
    from serve_weekly import calendar_date

    issue = date.fromisoformat(issue_date)
    expected = [issue - timedelta(days=lag) for lag in LAGS]
    by_date = {}
    if not isinstance(reports, list) or not 1 <= len(reports) <= len(LAGS):
        raise ValueError("reports must contain the Sunday report and up to two requested lag dates")
    for report in reports:
        if not isinstance(report, dict) or not report.keys() <= REPORT_FIELDS:
            raise ValueError("Each report must use only the documented fields")
        day = calendar_date(report.get("date"), "report date")
        if day not in expected or day in by_date:
            raise ValueError("Report dates must be unique and equal issue_date minus 0, 1, or 6 days")
        flag = report.get("heat_triplet_common_report", False)
        if type(flag) is not bool:
            raise ValueError("heat_triplet_common_report must be a boolean")
        values = []
        for field in COLUMNS:
            value = report.get(field)
            if value is not None and (type(value) not in (int, float)
                                      or not -1e9 <= value <= 1e9 or not math.isfinite(value)):
                raise ValueError(f"{field} must be a finite number or null")
            if field == "net_to_grid_kw" and value is not None and not 0 <= value <= 20000:
                raise ValueError("net_to_grid_kw must be within the 0–20000 kW study screen")
            values.append(value)
        by_date[day] = (values, flag)
    if issue not in by_date or by_date[issue][0][0] != sunday_power:
        raise ValueError("The Sunday report net_to_grid_kw must match latest_export_kw")
    features = []
    for day in expected:
        values, flag = by_date.get(day, ([None] * len(COLUMNS), False))
        _, supply, exit_temp, flow, _ = values
        heat_available = bool(flag and None not in (supply, exit_temp, flow)
                              and 40 <= supply <= 500 and 40 <= exit_temp <= 500
                              and 0 < supply - exit_temp < 200 and 0 < flow < 10000)
        features.extend([*values, *(int(value is None) for value in values), int(not heat_available)])
    return np.asarray([features], dtype=np.float32)


def predict(week, reports):
    inputs = feature_row(week["issue_date"], week["forecast"][0]["net_export_kw"], reports)
    values = session().run(["net_export_kw"], {"plant_inputs": inputs})[0][0]
    if values.shape != (7,) or not np.isfinite(values).all():
        raise RuntimeError("Neural inference returned invalid predictions")
    return {
        **week,
        "model": "neural",
        "forecast": [{"date": day["date"], "net_export_kw": float(value)}
                     for day, value in zip(week["forecast"], values, strict=True)],
    }
