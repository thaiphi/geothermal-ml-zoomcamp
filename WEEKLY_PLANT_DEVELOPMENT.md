# Lightning Dock weekly plant-only development results

At α=1, adding the brine heat proxy lowered pooled forecast MAE by 16.58 kW but increased the mean low-day selection gap by 26.51 kW. Both Ridge arms had higher forecast error than Sunday persistence at all three regularization levels. The raw arm at α=1 had the lowest weekday selection gap in this batch. These results cover development weeks through the exclusive August 4, 2025 cutoff.

## Forecast accuracy and weekday selection

Forecast MAE uses the same 275 weeks across arms, with 1,925 predictions per arm. Weekday selection uses the 261 weeks with complete prior-week history. Gaps are the actual export on the selected day minus that week's observed minimum. A negative heat-minus-raw value favors adding heat.

| Ridge α | Raw MAE, kW | Heat MAE, kW | Heat minus raw, kW | Heat fold wins | Raw weekday gap, kW | Heat weekday gap, kW | Heat minus raw gap, kW |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 900.14 | 883.57 | −16.58 | 2 / 6 | 814.69 | 841.20 | +26.51 |
| 30 | 974.53 | 958.56 | −15.97 | 3 / 6 | 829.27 | 824.22 | −5.06 |
| 150 | 1194.25 | 1163.95 | −30.30 | 3 / 6 | 847.84 | 833.23 | −14.61 |

Sunday persistence MAE was 728.35 kW across all 275 weeks. On the 261 matched weeks, forecast MAE was 720.18 kW for persistence and 849.78 kW for same-weekday prior-week export, compared with 841.78 kW for raw Ridge and 823.15 kW for heat Ridge at α=1. Selecting the prior week's minimum weekday had a mean gap of 881.62 kW and picked an actual minimum in 36 of 261 weeks. At α=1, raw and heat Ridge picked an actual minimum in 49 and 37 weeks, respectively.

| Lag, days | Power observed | Supply temperature observed | Exit temperature observed | Exit flow observed | Ambient observed | Heat observed |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 275 | 241 | 248 | 247 | 270 | 240 |
| 1 | 271 | 241 | 244 | 243 | 266 | 238 |
| 6 | 267 | 239 | 244 | 244 | 268 | 236 |

Coverage counts use the same 275 weeks at all three α values. On the 240 weeks with observed Sunday heat, the α=1 augmented arm had 12.90 kW lower pooled MAE and 30.93 kW higher mean weekday gap than the raw arm. Both Ridge arms had zero forecasts below 0 or above 20,000 kW at every α.

## Configuration and compute

Both arms used past net export, brine supply and exit temperatures, brine exit flow, and ambient temperature at 0, 1, and 6 calendar days before or at each Sunday origin. Both included the same missingness indicators for those measurements and the heat proxy. The augmented arm also used lagged exit flow multiplied by supply-minus-exit temperature where the screened inputs appeared on one report. The run used the same targets, training windows, and validation dates as the [original weekly development run](WEEKLY_DEVELOPMENT_RESULTS.json). Preprocessing used median imputation and standardization fit on each fold's training data. All eligible development weeks were retained regardless of input coverage.

The first 12 fits used α=1. The large initial persistence gap motivated two exploratory regularization checks shared by both arms. The additional 24 fits tested stronger shrinkage at α=30 and α=150, with all other settings held fixed. Each α used one seven-output fit per arm and fold. The batch consumed 36 fits, with no reserve scoring.

| Invocation from repository root | Fits | Elapsed ms | Peak RSS KiB | Detailed output |
| --- | ---: | ---: | ---: | --- |
| `node weekly-ridge.mjs --plant-only 1` | 12 | 147 | 94,472 | [α=1](WEEKLY_PLANT_DEVELOPMENT_ALPHA_1.json) |
| `node weekly-ridge.mjs --plant-only 30` | 12 | 156 | 94,772 | [α=30](WEEKLY_PLANT_DEVELOPMENT_ALPHA_30.json) |
| `node weekly-ridge.mjs --plant-only 150` | 12 | 160 | 94,000 | [α=150](WEEKLY_PLANT_DEVELOPMENT_ALPHA_150.json) |

Independent checks recomputed pooled, per-lead, per-fold and heat-subset statistics from the 825 saved prediction rows and verified matching origins, targets and baseline data against the prior weekly run. The checks also verified the exclusive cutoff for every forecast horizon.
