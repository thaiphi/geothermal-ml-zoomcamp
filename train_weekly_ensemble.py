"""Fit the rolling ensemble's local-level component on screened development reports."""

import argparse
from datetime import date
from hashlib import sha256
import json
from math import fsum, log
from pathlib import Path

from ensemble_weekly import update_level, usable_kw

CUTOFF = date(2025, 8, 4)
LEVEL_RATIOS = (0.01, 0.1, 1.0, 10.0)


def fit_loss(readings, ratio):
    prior_day, level = readings[0]
    variance = 1.0
    squared, log_variances = [], []
    for day, value in readings[1:]:
        level, variance, innovation, innovation_variance = update_level(
            level, variance, value, (day - prior_day).days, ratio,
        )
        squared.append(innovation**2 / innovation_variance)
        log_variances.append(log(innovation_variance))
        prior_day = day
    total = fsum(squared)
    scale = max(total / len(squared), 1e-12)
    return len(squared) * log(scale) + fsum(log_variances) + total / scale


def train(source):
    content = source.read_bytes()
    data = json.loads(content)
    if data["reserve"] != CUTOFF.isoformat():
        raise ValueError("Expected the Lightning Dock development cutoff")
    readings = []
    for key, power in data["readings"]:
        day = date.fromisoformat(key)
        if (day.isoformat() != key or day >= CUTOFF or not usable_kw(power)
                or (readings and day <= readings[-1][0])):
            raise ValueError("Expected sorted, eligible readings strictly before the cutoff")
        readings.append((day, power))
    if len(readings) < 2:
        raise ValueError("Training requires at least two development readings")
    ratio = min(LEVEL_RATIOS, key=lambda candidate: fit_loss(readings, candidate))
    return {
        "version": 1,
        "level_variance_ratio": ratio,
        "level_variance_ratio_grid": LEVEL_RATIOS,
        "first_issue_date": CUTOFF.isoformat(),
        "last_training_report_date": readings[-1][0].isoformat(),
        "training_readings": len(readings),
        "development_sha256": sha256(content).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("development", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    artifact = train(args.development)
    with args.output.open("x", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(artifact, indent=2) + "\n")


if __name__ == "__main__":
    main()
