"""Stateless rolling 50/50 forecast using persistence and a fitted local level."""

from datetime import date
from functools import cache
import json
from math import isfinite
from pathlib import Path


HISTORY_DAYS = 30
ARTIFACT = Path(__file__).resolve().parent / "models" / "weekly_ensemble.json"


def usable_kw(value):
    return type(value) in (int, float) and 0 <= value <= 20000


def update_level(level, variance, observed, gap_days, ratio):
    """Update a random-walk level with observation variance normalized to one."""
    prior = variance + gap_days * ratio
    innovation = observed - level
    innovation_variance = prior + 1.0
    gain = prior / innovation_variance
    return level + gain * innovation, gain, innovation, innovation_variance


@cache
def load_fit():
    try:
        model = json.loads(ARTIFACT.read_text(encoding="utf-8"))
        ratio = model["level_variance_ratio"]
        first_issue = date.fromisoformat(model["first_issue_date"])
        if (model["version"] != 1 or type(ratio) not in (int, float)
                or not isfinite(ratio) or ratio <= 0):
            raise ValueError("Invalid local-level parameters")
    except (TypeError, KeyError, ValueError) as error:
        raise RuntimeError("Invalid rolling ensemble artifact") from error
    return ratio, first_issue


def recent_readings(reports, issue):
    from serve_weekly import calendar_date

    if not isinstance(reports, list) or not 2 <= len(reports) <= HISTORY_DAYS:
        raise ValueError("Ensemble needs 2 to 30 eligible reports from the last 30 calendar days")
    readings = []
    for report in reports:
        if not isinstance(report, dict) or report.keys() != {"date", "net_export_kw"}:
            raise ValueError("Each ensemble report requires date and net_export_kw")
        day = calendar_date(report["date"], "report date")
        if not 0 <= (issue - day).days < HISTORY_DAYS:
            raise ValueError("Ensemble reports must be in the 30 days ending on the issue date")
        power = report["net_export_kw"]
        if not usable_kw(power):
            raise ValueError("Report net_export_kw must be between 0 and 20000")
        if readings and day <= readings[-1][0]:
            raise ValueError("Ensemble reports must have unique dates in ascending order")
        readings.append((day, power))
    return readings


def predict(week, reports):
    ratio, first_issue = load_fit()
    issue = date.fromisoformat(week["issue_date"])
    if issue < first_issue:
        raise ValueError(f"Ensemble issue_date must be on or after {first_issue}")
    readings = recent_readings(reports, issue)
    latest = week["forecast"][0]["net_export_kw"]
    if readings[-1] != (date.fromisoformat(week["latest_report_date"]), latest):
        raise ValueError("Last ensemble report must match latest_report_date and latest_export_kw")
    prior_day, level = readings[0]
    variance = 1.0
    for day, power in readings[1:]:
        level, variance, _, _ = update_level(level, variance, power, (day - prior_day).days, ratio)
        prior_day = day
    # With no new observations, the local-level point forecast stays flat.
    blend = (latest + level) / 2.0
    return {
        **week,
        "model": "ensemble",
        "forecast": [{**point, "net_export_kw": blend} for point in week["forecast"]],
    }
