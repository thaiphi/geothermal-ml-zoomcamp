# Lightning Dock evaluation protocol v1

**Status** · Astra reviewed. Thai’s sign-off is pending. Training and reserve scoring are paused.

## Question and information cutoff

Does individual well-flow history improve prediction of reported net electricity export over power history and simpler baselines? For each calendar origin date `t`, predict screened `net_to_grid_kw` in kW for the next calendar date `t+1`.

This is a retrospective study. It assumes the archived reports dated through `t` are available at that origin, including the measurements dated `t`. Calendar dates identify the reported operating day. Release timestamps and revision order are unavailable, so the archive cannot establish an operational day-ahead information cutoff. Every arm uses the same assumed cutoff. Energy-Arena’s common information sets and submission cutoffs motivate that comparison. [Data readiness](DATA_READINESS.md) · [Energy-Arena on alphaXiv](https://www.alphaxiv.org/abs/2604.24705)

## Daily measurements and eligible pairs

1. Keep source rows with an empty `error` field and a valid ISO calendar `date`. Treat empty measurements as missing. Require finite numeric values for populated measurement fields and surface parsing failures for review.
2. For each date and measurement column, accept the value when all nonempty reports agree exactly after numeric parsing. Treat conflicts and entirely unreported cells as missing. Preserve source rows and values, including negatives.
3. Screen consolidated `net_to_grid_kw` to the inclusive range 0–20,000 kW at the target, the origin, and each power-history date. This is the existing audit’s coverage screen. Physical validity remains unverified.
4. Use each of the 14 `well::*::flow` columns individually. Accept a finite nonnegative consensus flow. Conflicting, negative, and unreported flows are missing. Measured zero is available. Exclude field totals and plant flow as substitutes for missing well flow.
5. A pair requires screened net power on both `t` and `t+1`. Every arm uses the identical eligible pairs. Missing power or flow at older lags does not remove a pair. Use exact calendar dates throughout and leave gaps missing.

## Four comparison arms

Use exact feature dates `t`, `t-1`, and `t-6`. Only columns listed below enter the models. The binary flow indicators mark whether that well’s consolidated, screened flow is available at each feature date.

| Arm | Prediction or inputs |
| --- | --- |
| Persistence | Predict `net_to_grid_kw` at `t`. |
| Ridge power-only | Screened net power at the three feature dates with a missingness indicator for each date. |
| Ridge power + flow availability | The same power inputs plus the 14 wells’ binary availability indicators at each feature date. This is diagnostic only. |
| Ridge power + full flow | The same power inputs, the same flow availability indicators, and the 14 wells’ individual flow readings at each feature date. |

All Ridge arms use an intercept and fixed `alpha=1`. In each fit, construct indicators from availability before imputing. Drop numeric columns empty in the training rows, impute missing numeric values using their respective training medians, and drop predictors constant on the resulting training rows. Evaluate indicator columns independently of their associated value columns so that separately varying indicators remain eligible. Standardize every retained predictor with its training mean and standard deviation, and reuse the fitted preprocessing for validation or reserve rows. Keep the target in kW. The trial budget is these four arms with fixed specifications. Use raw predictions for scoring and omit tuning and post-hoc clipping.

## Development folds

Use six expanding annual folds. Each training set contains all eligible development pairs whose target date is strictly earlier than the validation start. The validation origin and target must both fall within the listed inclusive dates. Historical features can use calendar dates before the validation start and stop at each row’s origin. Fit models and preprocessing once per fold and hold them fixed throughout that validation window.

| Validation start | Validation end | Training pairs | Validation pairs |
| --- | --- | ---: | ---: |
| 2019-08-04 | 2020-08-03 | 1,112 | 305 |
| 2020-08-04 | 2021-08-03 | 1,418 | 357 |
| 2021-08-04 | 2022-08-03 | 1,775 | 362 |
| 2022-08-04 | 2023-08-03 | 2,138 | 357 |
| 2023-08-04 | 2024-08-03 | 2,496 | 322 |
| 2024-08-04 | 2025-08-03 | 2,819 | 324 |

## Scoring and selection

Report paired mean absolute error in kW and pair counts per fold and pooled across all validation pairs. Compute pooled MAE from the individual absolute errors so each pair has equal weight. For a comparison, improvement is comparator MAE minus candidate MAE on the same pairs. A fold win requires strictly lower MAE. Ties earn zero wins.

- Evidence for a consistent contribution from measured flow requires the full-flow arm to have lower pooled MAE than both power-only and flow availability, with wins in at least four of six folds against each comparator.
- Promote full flow only if it meets that evidence rule and also has lower pooled MAE than persistence. Otherwise select power-only if its pooled MAE is lower than persistence’s. Select persistence in the remaining cases. The flow availability arm serves solely as a diagnostic.

## Prespecified sensitivity and descriptive slices

Repeat the comparison with exactly one valid report required per date. A pair is eligible only when both origin and target satisfy that rule and have screened net power. At history dates with multiple valid reports, mark measurements unavailable. Apply the same fold dates and preprocessing and report the reduced pair counts alongside the errors. Coverage is 2,588 development pairs and 356 reserve pairs, with one boundary-crossing pair excluded. Reserve sensitivity requires the same authorization and isolated run as the primary reserve comparison.

Report a descriptive validation slice for eligible target dates in the 2019 portion of the first fold, where brine feature coverage is sparse. After reserve authorization, report April 2026 onward by target date as a descriptive window for the capacity change. The exact change date is unverified. Well 44-7 has recorded flow on 82 eligible development origins, all in the last validation year. The earlier folds have no training coverage to learn a 44-7 flow effect. Sensitivity and slice results are excluded from selection.

## Reserve evaluation and reproducibility

The reserve starts on 2025-08-04. It has 358 eligible primary pairs with both origin and target in the reserve. Exclude the one eligible pair crossing the boundary. Provide a development-only input to experiment code and keep reserve labels, rows, and scores outside that input and the selection process.

After Thai’s approval and the development-only freeze of the selection, comparison arms, preprocessing rules, and evaluator, refit the Ridge arms on all 3,144 development pairs. Use the corresponding 2,588 development pairs for the frozen one-report sensitivity. Then run one isolated reserve evaluation of the frozen comparison arms, including the predeclared sensitivity and descriptive window. Supply historical inputs sequentially through `t`, allowing previously dated reports under the study assumption. Keep the fits fixed throughout the run. Reserve scores are final estimates and play no part in updating, tuning, or changing the selected arm.

Keep source hashes, the eligible-date and fold manifests, fixed arm definitions, fitted training transformations, software versions, run records, per-fold results and final reserve results. Record protocol approval, the frozen selection and evaluator, and reserve access. [Data provenance and audited pair counts](DATA_READINESS.md)
