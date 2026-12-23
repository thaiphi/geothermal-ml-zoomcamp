# Lightning Dock weekly nonlinear development batch

Sunday persistence had the lowest pooled forecast error. The raw boosted trees came closest. The heat proxy showed mixed effects across model families and metrics. Reserve scoring remains paused.

## Results

| Method | MAE on 275 weeks, kW | Low-day gap on 261 weeks, kW | Actual minima selected |
|---|---:|---:|---:|
| Sunday persistence | 728.35 | — | — |
| Prior week's lowest weekday | — | 881.62 | 36 |
| Boosted trees, raw | 740.57 | 808.21 | 48 |
| Boosted trees, raw plus heat | 743.56 | 789.81 | 47 |
| Small neural network, raw | 796.12 | 759.66 | 41 |
| Small neural network, raw plus heat | 786.37 | 840.13 | 36 |

The low-day gap measures the actual export on the selected day minus the actual weekly minimum. Lower is better. Each fitted variant beat persistence on MAE in three of six folds. Adding heat improved the tree's MAE in three folds and the neural network's MAE in five folds. The heat addition worsened the neural network's low-day gap by 80.47 kW. The low-day result measures historical selection and does not establish operational benefit.

## Batch decisions

- Fixed shallow histogram boosting and a 16-unit neural network before scoring. Both estimate a correction to Sunday persistence. Compared plant-only features at lags 0, 1 and 6 with the same features plus heat. Both input sets include the heat availability flag. Preprocessing uses training medians and scales within each fold, with standardized inputs bounded at ±5. This differs from the original Ridge pipeline.
- Ran 84 scalar tree fits and 24 neural fits. One tree per forecast lead represents a single tree forecast for each arm and fold. Averaged the two fixed neural seeds. Evaluated on the same dates, targets and persistence predictions as the plant-only Ridge run.
- All 24 initial neural fits produced convergence warnings. Ran one exploratory follow-up with a larger optimizer limit. All 24 fits still warned and every prediction stayed identical. The fits stopped after 40–67 iterations in both runs. The cause of the warnings remains unresolved. Reused the saved tree predictions in the follow-up.
- Both tree arms produced seven negative predictions and no predictions above 20,000 kW. These outputs remain in the scores. No neural forecasts crossed the study screen.
- Stop the batch at 132 fits. Keep Sunday persistence as the leading forecast baseline. Keep the low-day gains as exploratory evidence for a separate objective.

## Reproduction and evidence

The run used one CPU thread, Python 3.12, scikit-learn 1.9.0 and NumPy 2.5.1. The initial run took about 6 seconds and the neural follow-up about 1 second on this host. In an environment with these dependencies and Node available, run the following commands from this folder with the Python 3.12 executable. Substitute a new output name to retain the original artifacts.

```text
weekly-nonlinear.py WEEKLY_NONLINEAR_DEVELOPMENT.json
weekly-nonlinear.py WEEKLY_NONLINEAR_MLP_FOLLOWUP.json --mlp-followup WEEKLY_NONLINEAR_DEVELOPMENT.json
```

[Initial predictions and fold results](WEEKLY_NONLINEAR_DEVELOPMENT.json) · [Neural follow-up](WEEKLY_NONLINEAR_MLP_FOLLOWUP.json) · [Batch runner](weekly-nonlinear.py)
