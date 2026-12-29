"""Replay the original full-history Lightning Dock ensemble weight sweep."""

import argparse
from bisect import bisect_right
from datetime import date
from hashlib import sha256
import json
from math import fsum
from pathlib import Path
from typing import NamedTuple

from replay_rolling_ensemble import (
    CUTOFF,
    DAY,
    EXPECTED_FOLD_COUNTS,
    EXPECTED_ISSUE_DATE_SHA256,
    LEADS,
    ScoredIssue,
    fit_local_level,
    issue_date_digest,
    predict,
    read_development,
    summarize,
    summarize_groups,
    update,
)


FIRST_COMPARISON_YEAR = 2023
WEIGHT_PERCENTS = tuple(range(0, 101, 5))


class PairedIssue(NamedTuple):
    date: date
    report_age_days: int
    persistence: tuple[float, ...]
    local_level: tuple[float, ...]
    actual: tuple[float, ...]


def predict_horizon(state, parameters):
    predictions = []
    for _ in LEADS:
        state = predict(state, parameters)
        predictions.append(state.level)
    return predictions


def score_issue(issue, age, predictions, actual):
    errors = tuple(abs(prediction - value) for prediction, value in zip(predictions, actual))
    return ScoredIssue(issue, age, False, errors)


def score_blend(pair, persistence_weight_percent):
    weight = persistence_weight_percent / 100
    predictions = tuple(weight * p + (1 - weight) * l for p, l in zip(pair.persistence, pair.local_level))
    return score_issue(pair.date, pair.report_age_days, predictions, pair.actual)


def tune_weight(pairs):
    candidates = []
    for weight_percent in WEIGHT_PERCENTS:
        scored = [score_blend(pair, weight_percent) for pair in pairs]
        candidates.append({"persistenceWeightPercent": weight_percent, **summarize(scored)})
    selected = min(candidates, key=lambda item: (
        item["absoluteErrorSumKw"],
        abs(item["persistenceWeightPercent"] - 50),
        item["persistenceWeightPercent"],
    ))
    return {
        "tuningStartDate": "2019-08-04",
        "tuningEndDate": f"{FIRST_COMPARISON_YEAR}-08-03",
        "comparisonStartDate": f"{FIRST_COMPARISON_YEAR}-08-04",
        "earlyAndPooledScoresIncludeTuning": True,
        "persistenceWeightPercent": selected["persistenceWeightPercent"],
        "candidates": candidates,
    }


def score_fold(start, end, readings, report_days, method, persistence_weight_percent=None):
    entries = []
    state, fitted = None, None
    if method != "persistence":
        parameters, state, fitted = fit_local_level(start, readings, report_days[0])
    issue = start
    while issue + len(LEADS) * DAY < end:
        if state is not None:
            state = predict(state, parameters)
            if issue in readings:
                state, _, _ = update(state, readings[issue])
        target_days = [issue + lead * DAY for lead in LEADS]
        latest_index = bisect_right(report_days, issue) - 1
        if latest_index >= 0 and all(day in readings for day in target_days):
            latest_day = report_days[latest_index]
            age = (issue - latest_day).days
            actual = tuple(readings[day] for day in target_days)
            persistence = (readings[latest_day],) * len(LEADS)
            if state is None:
                predictions = persistence
            else:
                predictions = tuple(predict_horizon(state, parameters))
            if method in ("equal_weight", "tuned_weight"):
                pair = PairedIssue(issue, age, persistence, predictions, actual)
                weight_percent = 50 if method == "equal_weight" else persistence_weight_percent
                entries.append(pair if weight_percent is None else score_blend(pair, weight_percent))
            else:
                entries.append(score_issue(issue, age, predictions, actual))
        issue += DAY
    return entries, fitted


def evaluate(readings, method):
    report_days = list(readings)
    selection = None
    persistence_weight_percent = None
    folds = []
    for year, expected_count in enumerate(EXPECTED_FOLD_COUNTS, 2019):
        if method == "tuned_weight" and year == FIRST_COMPARISON_YEAR:
            selection = tune_weight([pair for _, _, _, fold in folds for pair in fold])
            persistence_weight_percent = selection["persistenceWeightPercent"]
            folds = [
                (start, end, fitted, [score_blend(pair, persistence_weight_percent) for pair in fold])
                for start, end, fitted, fold in folds
            ]
        start = date(year, 8, 4)
        end = date(year + 1, 8, 4)
        fold, fitted = score_fold(start, end, readings, report_days, method, persistence_weight_percent)
        if len(fold) != expected_count:
            raise ValueError(f"Fold starting {start} has {len(fold)} issues, expected {expected_count}")
        folds.append((start, end, fitted, fold))
    entries = [entry for _, _, _, fold in folds for entry in fold]
    if issue_date_digest(entry.date for entry in entries) != EXPECTED_ISSUE_DATE_SHA256:
        raise ValueError("Scored issue dates do not match the established weekday backtest")
    by_fold = [
        {
            "startDate": start.isoformat(),
            "endDate": (end - DAY).isoformat(),
            "fit": fitted,
            **summarize_groups(fold),
        }
        for start, end, fitted, fold in folds
    ]
    result = {"reserve": CUTOFF.isoformat(), **summarize_groups(entries), "byFold": by_fold}
    if selection is not None:
        result["weightSelection"] = selection
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("development", type=Path, help="Screened daily development JSON")
    args = parser.parse_args()
    content = args.development.read_bytes()
    readings = read_development(json.loads(content))

    methods = ("persistence", "local_level", "equal_weight", "tuned_weight")
    results = {method: evaluate(readings, method) for method in methods}
    summary = {}
    for method, result in results.items():
        later = result["byFold"][-2:]
        later_error = fsum(fold["absoluteErrorSumKw"] for fold in later)
        later_count = sum(fold["targetCount"] for fold in later)
        summary[method] = {"allMaeKw": result["maeKw"], "laterMaeKw": later_error / later_count}
    print(json.dumps({
        "developmentSha256": sha256(content).hexdigest(),
        "reserveScored": False,
        "summary": summary,
        "results": results,
    }, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
