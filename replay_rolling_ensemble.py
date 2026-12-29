"""Replay the shipped persistence and 30-calendar-day blend on matched dates."""

import argparse
from bisect import bisect_left, bisect_right
from contextlib import nullcontext
from datetime import date, timedelta
from hashlib import sha256
import json
from math import fsum, isfinite, log
from pathlib import Path
from typing import NamedTuple
from unittest.mock import patch

import ensemble_weekly
import serve_weekly


CUTOFF = date(2025, 8, 4)
DAY = timedelta(days=1)
LEADS = tuple(range(1, 8))
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
EXPECTED_FOLD_COUNTS = (286, 337, 351, 346, 286, 313)
EXPECTED_ISSUE_DATE_SHA256 = "a90f9788edfd5c32f994c1acac6e0ca13046c2493ea17aff79b3492bc6dba136"
EXPECTED_MATCHED_COUNTS = (284, 337, 351, 346, 286, 311)
EXPECTED_MATCHED_SHA256 = "f2938985e78261947aeda51853e53dbf7b8cd2a13cd703b6ffbf021ab30fbd3b"
LEVEL_RATIOS = (0.01, 0.1, 1.0, 10.0)
HISTORY_DAYS = 30


class ScoredIssue(NamedTuple):
    date: date
    report_age_days: int
    used_fallback: bool
    errors: tuple[float, ...]


class KalmanState(NamedTuple):
    level: float
    slope: float
    level_variance: float
    cross_covariance: float
    slope_variance: float


class Parameters(NamedTuple):
    level_ratio: float
    slope_ratio: float
    damping: float


def read_settings(settings):
    if not isinstance(settings, dict):
        raise ValueError("settings must be an object")
    method = settings.get("method")
    if method in ("persistence", "ensemble") and settings.keys() == {"method"}:
        return method
    raise ValueError("Unsupported method or invalid method settings")


def read_development(development):
    if development.get("reserve") != CUTOFF.isoformat():
        raise ValueError(f"Expected a development cutoff of {CUTOFF}")
    readings = {}
    previous_day = date.min
    for iso_day, kw in development["readings"]:
        day = date.fromisoformat(iso_day)
        if day.isoformat() != iso_day or not previous_day < day < CUTOFF:
            raise ValueError("Expected sorted, unique ISO dates strictly before the cutoff")
        if type(kw) not in (int, float) or not 0 <= kw <= 20000:
            raise ValueError(f"Invalid screened reading on {day}")
        readings[day] = kw
        previous_day = day
    if not readings:
        raise ValueError("Expected development readings")
    return readings


def predict(state, parameters):
    level, slope, level_variance, cross_covariance, slope_variance = state
    level_ratio, slope_ratio, damping = parameters
    propagated_slope_variance = damping**2 * slope_variance
    return KalmanState(
        level + damping * slope,
        damping * slope,
        level_variance + 2 * damping * cross_covariance + propagated_slope_variance + level_ratio,
        damping * cross_covariance + propagated_slope_variance,
        propagated_slope_variance + slope_ratio,
    )


def update(state, observed):
    level, slope, level_variance, cross_covariance, slope_variance = state
    innovation = observed - level
    innovation_variance = level_variance + 1.0
    normalized_cross = cross_covariance / innovation_variance
    posterior = KalmanState(
        level + level_variance / innovation_variance * innovation,
        slope + normalized_cross * innovation,
        level_variance / innovation_variance,
        normalized_cross,
        slope_variance - normalized_cross * cross_covariance,
    )
    return posterior, innovation, innovation_variance


def training_filter(parameters, training_days):
    # Seed from the first observation and exclude it from the conditional likelihood.
    state = KalmanState(training_days[0], 0.0, 1.0, 0.0, float(parameters.slope_ratio > 0))
    normalized_squared_errors = []
    log_variances = []
    for observed in training_days[1:]:
        state = predict(state, parameters)
        if observed is not None:
            state, innovation, variance = update(state, observed)
            normalized_squared_errors.append(innovation**2 / variance)
            log_variances.append(log(variance))
    count = len(log_variances)
    observation_variance = max(fsum(normalized_squared_errors) / count, 1e-12)
    # Twice the conditional negative log likelihood, omitting the common n*log(2*pi).
    loss = count * log(observation_variance) + fsum(log_variances) + fsum(normalized_squared_errors) / observation_variance
    return loss, state, observation_variance


def fit_local_level(start, readings, first_day):
    if first_day >= start:
        raise ValueError(f"Insufficient training history before {start}")
    training_days = [readings.get(first_day + offset * DAY) for offset in range((start - first_day).days)]
    observation_count = sum(value is not None for value in training_days)
    if observation_count < 2:
        raise ValueError(f"At least two training observations are required before {start}")
    grid = [Parameters(ratio, 0.0, 0.0) for ratio in LEVEL_RATIOS]

    # min preserves grid order for an exact tie.
    candidates = [(parameters, training_filter(parameters, training_days)) for parameters in grid]
    parameters, (loss, state, observation_variance) = min(candidates, key=lambda item: item[1][0])
    return parameters, state, {
        "trainingStartDate": first_day.isoformat(),
        "trainingEndDate": (start - DAY).isoformat(),
        "trainingObservationCount": observation_count,
        "trainingMissingDayCount": len(training_days) - observation_count,
        "likelihoodInnovationCount": observation_count - 1,
        "gridCandidateCount": len(grid),
        "levelVarianceRatio": parameters.level_ratio,
        "slopeVarianceRatio": parameters.slope_ratio,
        "damping": parameters.damping,
        "observationVarianceKw2": observation_variance,
        "trainingLikelihoodLoss": loss,
    }


def request_history(issue, readings, report_days, stop):
    start = bisect_left(report_days, issue - (HISTORY_DAYS - 1) * DAY, hi=stop)
    return [
        {"date": day.isoformat(), "net_export_kw": readings[day]}
        for day in report_days[start:stop]
    ]


def score_request(method, issue, targets, latest, history, readings):
    if history[-1] != {"date": latest.isoformat(), "net_export_kw": readings[latest]}:
        raise ValueError("History does not end at the latest eligible report")
    payload = {
        "model": method,
        "issue_date": issue.isoformat(),
        "latest_report_date": latest.isoformat(),
        "latest_export_kw": readings[latest],
    }
    if method == "ensemble":
        payload["reports"] = history
    body = json.dumps(payload)
    if len(body.encode("utf-8")) > serve_weekly.MAX_BODY_BYTES:
        raise ValueError("Replay payload exceeds serving request limit")
    response = serve_weekly.invoke(json.loads(body))
    age = (issue - latest).days
    if (response["model"], response["issue_date"], response["latest_report_date"], response["report_age_days"]) != (
        method, issue.isoformat(), latest.isoformat(), age
    ):
        raise ValueError("Serving response does not match the replay request")
    points = response["forecast"]
    if [point["date"] for point in points] != [day.isoformat() for day in targets]:
        raise ValueError("Serving response did not forecast the exact seven target dates")
    predictions = [point["net_export_kw"] for point in points]
    if any(type(value) not in (float, int) or not isfinite(value) for value in predictions):
        raise ValueError("Serving response has an invalid forecast")
    errors = tuple(abs(value - readings[day]) for value, day in zip(predictions, targets))
    return ScoredIssue(issue, age, False, errors)


def fold_requests(start, end, readings, report_days):
    issue = start
    while issue + len(LEADS) * DAY < end:
        target_days = [issue + lead * DAY for lead in LEADS]
        stop = bisect_right(report_days, issue)
        if stop and all(day in readings for day in target_days):
            yield issue, target_days, report_days[stop - 1], request_history(issue, readings, report_days, stop)
        issue += DAY


def score_fold(start, end, readings, report_days, method):
    fitted = None
    fit_override = nullcontext()
    if method == "ensemble":
        parameters, _, fitted = fit_local_level(start, readings, report_days[0])
        fit_override = patch.object(ensemble_weekly, "load_fit", return_value=(parameters.level_ratio, start))
    entries, original, exclusions = [], [], []
    with fit_override:
        for issue, targets, latest, history in fold_requests(start, end, readings, report_days):
            original.append(issue)
            if len(history) < 2:
                exclusions.append({"issueDate": issue.isoformat(), "historyReportCount": len(history)})
                continue
            entries.append(score_request(method, issue, targets, latest, history, readings))
    return entries, original, exclusions, fitted


def summarize(entries):
    issue_count = len(entries)
    target_count = issue_count * len(LEADS)
    absolute_error = fsum(error for entry in entries for error in entry.errors)
    return {
        "issueCount": issue_count,
        "targetCount": target_count,
        "absoluteErrorSumKw": absolute_error,
        "maeKw": absolute_error / target_count if target_count else None,
        "fallbackIssueCount": sum(entry.used_fallback for entry in entries),
        "olderReportIssueCount": sum(entry.report_age_days > 0 for entry in entries),
        "maxReportAgeDays": max((entry.report_age_days for entry in entries), default=0),
    }


def issue_date_digest(days):
    canonical_dates = "".join(f"{day.isoformat()}\n" for day in days)
    return sha256(canonical_dates.encode("ascii")).hexdigest()


def summarize_groups(entries):
    return {
        **summarize(entries),
        "issueDateSha256": issue_date_digest(entry.date for entry in entries),
        "byWeekday": {
            name: summarize([entry for entry in entries if entry.date.weekday() == weekday])
            for weekday, name in enumerate(WEEKDAYS)
        },
        "byLead": [
            {
                "leadDays": lead,
                "targetCount": len(entries),
                "maeKw": fsum(entry.errors[lead - 1] for entry in entries) / len(entries),
            }
            for lead in LEADS
        ],
    }


def evaluate(payload):
    method = read_settings(payload["settings"])
    readings = read_development(payload["development"])
    report_days = list(readings)
    if ensemble_weekly.HISTORY_DAYS != HISTORY_DAYS:
        raise ValueError("Serving history window differs from the approved replay")
    entries, original_dates, all_exclusions, folds = [], [], [], []
    for index, (expected_original, expected_matched) in enumerate(zip(EXPECTED_FOLD_COUNTS, EXPECTED_MATCHED_COUNTS)):
        year = 2019 + index
        start = date(year, 8, 4)
        end = date(year + 1, 8, 4)
        fold, original, exclusions, fitted = score_fold(start, end, readings, report_days, method)
        if len(original) != expected_original:
            raise ValueError(f"Fold starting {start} has {len(original)} original issues, expected {expected_original}")
        if len(fold) != expected_matched:
            raise ValueError(f"Fold starting {start} has {len(fold)} matched issues, expected {expected_matched}")
        entries.extend(fold)
        original_dates.extend(original)
        all_exclusions.extend(exclusions)
        folds.append({
            "startDate": start.isoformat(),
            "endDate": (end - DAY).isoformat(),
            "fit": fitted,
            **coverage(original, exclusions),
            **summarize_groups(fold),
        })
    if issue_date_digest(original_dates) != EXPECTED_ISSUE_DATE_SHA256:
        raise ValueError("Original issue dates do not match the established weekday backtest")
    if issue_date_digest(entry.date for entry in entries) != EXPECTED_MATCHED_SHA256:
        raise ValueError("Matched issue dates do not match the approved two-report cohort")
    return {
        "reserve": CUTOFF.isoformat(),
        "historyCalendarDays": HISTORY_DAYS,
        **coverage(original_dates, all_exclusions),
        **summarize_groups(entries),
        "byFold": folds,
    }


def coverage(original, exclusions):
    return {
        "originalIssueCount": len(original),
        "originalIssueDateSha256": issue_date_digest(original),
        "excludedIssueCount": len(exclusions),
        "exclusions": exclusions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("development", type=Path, help="Screened daily development JSON")
    args = parser.parse_args()
    content = args.development.read_bytes()
    development = json.loads(content)
    results = {
        method: evaluate({"development": development, "settings": {"method": method}})
        for method in ("persistence", "ensemble")
    }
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
