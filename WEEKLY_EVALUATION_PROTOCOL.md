# Lightning Dock seven-day evaluation protocol

Draft for review. Training and reserve scoring are paused.

## Question and outcome

At each Sunday origin, predict reported net electricity export in kW separately for the following Monday through Sunday. Freeze all seven predictions at the origin. Test whether the forecast identifies a low-export day for historical review. The public sources establish annual utility planning. The proposed weekly review and any benefit to plant operations remain unverified.

Use the [next-day protocol](EVALUATION_PROTOCOL.md) rules for valid reports, daily consensus and the inclusive 0–20,000 kW screen. Require eligible net kW for the origin and all seven target dates. For the day-selection comparison also require the seven-day history ending at the origin. Treat negative readings separately in a sensitivity analysis. Use reported kW throughout.

## Information cutoff and model comparison

Assume archived reports dated through Sunday are available. Report publication and revision times are unknown. Run a separate Saturday cutoff sensitivity with all inputs and baselines rebuilt for that cutoff. Use calendar lags and preserve missing values. Fit preprocessing on training dates only.

Use Sunday persistence as the accuracy baseline. Compare it with a seven-output Ridge model using lagged power, historical operating measurements and availability indicators. Compare that model with an identical Ridge model adding lagged exit flow multiplied by the brine temperature drop. Compute the feature only from screened readings that appear on a common report. Keep availability indicators and comparison dates identical. This initial design budgets 12 Ridge fits across both input sets and six folds. Later neural and tree comparisons require an explicit weekly budget.

## Chronological splits

Reuse the six next-day fold boundaries. Include a training origin only if its entire horizon ends before validation starts. Require the validation origin and all seven targets in the same validation block. Use earlier records for historical features when available. Keep the period from August 4, 2025 isolated.

| Validation starts | Training weeks | Validation weeks | With complete prior week |
|---|---:|---:|---:|
| 2019-08-04 | 150 | 42 | 39 |
| 2020-08-04 | 192 | 48 | 44 |
| 2021-08-04 | 240 | 49 | 49 |
| 2022-08-04 | 290 | 49 | 48 |
| 2023-08-04 | 340 | 41 | 36 |
| 2024-08-04 | 382 | 46 | 45 |

The six validation blocks contain 275 weeks for forecast accuracy and 261 matched weeks for day selection. The broader development archive has 429 eligible weeks and 409 matched prior and following weeks. The difference reflects early training history and fold boundaries.

## Scoring

- Report MAE in kW for each forecast day, pooled across all seven days, and by fold. Report both Ridge variants against Sunday persistence on identical dates.
- Select the weekday with the lowest prediction. Compare with choosing the weekday that had the lowest reported export the prior week. Break ties by earliest date.
- Report the average difference between actual export on the selected day and the actual weekly minimum, plus the fraction of weeks where this difference is zero. Score both selection methods on the same matched weeks.
- Report forecast accuracy and day selection separately. The selection metric measures how closely the model identifies the historical minimum. The archive does not observe planner decisions or avoided downtime.

## Review before training

Confirm the retrospective objective, the cutoff assumption and the initial fit budget. Freeze the development manifests and scoring rules before modeling. Record any later changes to screening, models or selection as a new protocol version.
