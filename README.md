# Lightning Dock seven-day geothermal generation outlook

## Problem statement

Can historical power and plant measurements improve a seven-day outlook for reported net electricity export at the Lightning Dock geothermal plant in New Mexico? Each Sunday, the proposed system estimates one value in kW for each day of the following Monday through Sunday. A production analyst could use the outlook to choose which day to review first for unusually low output.

Compare Ridge regression, boosted trees, and a small neural network with persistence, which repeats the latest eligible export reading for all seven days. Test the added value of a brine heat-transfer proxy. Measure forecast error in kW and how close the selected day's actual export is to that week's minimum.

This is a retrospective study using public DOE data. The archive gives operating dates, while the report release and revision times remain unknown. Evaluate a Saturday cutoff to see how a reporting delay changes the results. The proposed review workflow at Lightning Dock and its operational impact remain unverified.

## Development findings

| Question | Development result |
|---|---|
| Which model had the lowest pooled forecast error with Sunday data? | Sunday persistence at **728 kW MAE** on 275 weeks. The closest learned model was raw boosted trees at **741 kW**. |
| Did the heat proxy consistently help? | Its effect varied by model and metric. |
| Did switching on prior-week volatility improve the Sunday forecast? | An exploratory chronological comparison improved MAE from **683 to 671 kW** across 233 weeks. |
| Did the gain survive a one-day reporting delay? | On 230 later weeks, the Saturday-cutoff rule raised MAE from **792 to 816 kW** against Saturday persistence. |

Use the latest eligible reading as the persistence forecast across all seven days. Treat model challengers and the switching rule as development results. The reserved period begins August 4, 2025. Reserve scoring is paused.

## Rolling persistence by issue weekday

Across 1,919 seven-day forecasts, rolling persistence missed reported net export by **743 kW per day on average**. We used development validation records from August 4, 2019 through August 3, 2025.

| Issue weekday | Forecasts scored | Average daily miss |
|---|---:|---:|
| Monday | 272 | 708 kW |
| Tuesday | 273 | 733 kW |
| Wednesday | 274 | 817 kW |
| Thursday | 273 | 704 kW |
| Friday | 275 | 708 kW |
| Saturday | 276 | 792 kW |
| Sunday | 276 | 738 kW |
| **All days** | **1,919** | **743 kW** |

For each issue date, the service repeated the latest eligible reading for the next seven days. We used the original six validation blocks and required all seven target readings within the same block. All 15 forecasts that used an older report are included.

The seven-day windows overlap. The archive gives report dates without release or revision times, so we assumed readings were available by their report dates. Reserve scoring remains paused.


## Rolling ensemble results

**The fixed 50/50 blend had the lowest error in both later development blocks.** It averaged 691.48 kW of error per forecast day, 3.32 kW less than the tuned forecast.

| Development period | Persistence | Local level | Fixed 50/50 | Tuned weight |
|---|---:|---:|---:|---:|
| 2023-24 block | 544.58 kW | 547.01 kW | 541.38 kW | 547.01 kW |
| 2024-25 block | 846.35 kW | 829.83 kW | 828.63 kW | 829.83 kW |
| Two later blocks (599 forecasts) | 702.27 kW | 694.79 kW | 691.48 kW | 694.79 kW |
| All six blocks (1,919 forecasts) | 743.01 kW | 713.02 kW | 722.07 kW | 713.02 kW |

The fixed blend averages the persistence and fitted local-level forecasts for each day before measuring error. Local level estimates the current output from the latest reading and its past estimate. We tested 21 persistence weights from 0% to 100% in five-point steps on the first four development blocks, with the rest of the weight going to local level. We froze the weight before comparing the forecasts on the last two blocks.

The earlier blocks selected 0% persistence, so the tuned forecast was identical to local level. Local level still had the lowest error across all six blocks, which include the dates used for tuning.

These were matched development forecasts. The later blocks had already been inspected, the seven-day windows overlap, and the archive lacks release timestamps. Persistence remains the service default. Reserve scoring remains paused.


## Rolling ensemble with the 30-day serving window

**The 50/50 blend still improved the seven-day forecast with the service's 30-day limit.** In the two later development blocks, the average daily miss fell from 699.04 to 688.32 kW, an improvement of 10.72 kW (1.53%).

| Development period | Matched forecasts | Persistence MAE | 50/50 ensemble MAE |
|---|---:|---:|---:|
| 2023-24 block | 286 | 544.58 kW | 541.38 kW |
| 2024-25 block | 311 | 841.09 kW | 823.45 kW |
| Two later blocks | 597 | 699.04 kW | 688.32 kW |
| All six blocks | 1,915 | 738.08 kW | 717.25 kW |

The replay scored both forecasts on the same 1,915 dates and 13,405 daily predictions. Four of the original 1,919 dates had fewer than two eligible readings in the request window, so both scores exclude those dates.

Across the two later blocks, persistence had the lower day-one error (396.81 vs. 404.95 kW). The blend had lower error on days 2 through 7.

The [replay script](replay_rolling_ensemble.py) fits the local-level parameter before each historical validation block. On each issue date it calls the service's prediction code with reports from the preceding 29 calendar days and the issue day. Forecast windows overlap, the later blocks had already been inspected, and the archive gives report dates without release times.

Persistence remains the service default. Reserve scoring remains paused.

### Export the daily development readings

From the repository root, use Node.js, a ZIP-capable `tar` (such as `bsdtar`), and the archive described in [Data and reproduction](#data-and-reproduction). Export the screened readings once. Every emitted date is before August 4, 2025.

```powershell
$fit = New-Item -ItemType Directory -Force -Path '.\data\ensemble-fit'
$development = node weekly-ridge.mjs --export-daily-development
if ($LASTEXITCODE -ne 0) { throw 'Development export failed' }
$inputPath = Join-Path $fit.FullName 'development.json'
[IO.File]::WriteAllText($inputPath, $development, [Text.UTF8Encoding]::new($false))
```

Use the resulting `data/ensemble-fit/development.json` for either replay. If you already have that file, skip the export. Both replay scripts fit the historical validation blocks internally.

### Reproduce the rolling comparisons

Run either command from the repository root with Python 3.12:

```powershell
python replay_rolling_ensemble.py data/ensemble-fit/development.json
python replay_full_history_ensemble.py data/ensemble-fit/development.json
```

- [30-day replay](replay_rolling_ensemble.py) scores persistence and the served blend on 1,915 matched forecasts. Its JSON includes the four exclusions and error by block, weekday, and forecast day.
- [Full-history weight sweep](replay_full_history_ensemble.py) scores all four variants on 1,919 matched forecasts. Its JSON includes all 21 early tuning scores, the selected weight, and the comparison on the two later blocks. The selected weight was 0% persistence and 100% local level.

The replays use historical fits. The separate serving fit below builds the artifact used by the live API.

## Run the prediction service

Use Docker below, or install `requirements-serving.txt` in a Python 3.12 environment and run `python serve_weekly.py` from this folder. The native service binds to `127.0.0.1:8000` by default. Both modes use the bundled ONNX model and saved comparison files. A raw data download is unnecessary for serving.

For Docker, run the following commands from this folder. Stop the native process first if it is using port 8000.

```text
docker build -t lightning-dock-weekly .
docker run --rm -p 127.0.0.1:8000:8000 lightning-dock-weekly
```

Send a prediction request with the latest report that the caller had available. This PowerShell example uses a synthetic reading dated Saturday.

```powershell
$request = @{
    issue_date = '2025-06-08'
    latest_report_date = '2025-06-07'
    latest_export_kw = 6200
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/predict -ContentType application/json -Body $request
```

The response gives seven dated values of 6,200 kW from June 9 through June 15, plus the age of the report. Persistence accepts any issue weekday and forecasts days 1–7 after that date. A Monday issue therefore forecasts Tuesday through the following Monday. The report date must be on or before the issue date. The accepted power range is the study's 0–20,000 kW screen. The caller supplies one consolidated reading and confirms it was available at issue time.

- `GET /` shows the request example and routes.
- `GET /health` checks that the service is responding.
- `GET /comparisons` returns archived development scores for Ridge, boosted trees and the small neural network, alongside their persistence baselines.

To request a fresh forecast from the trained comparison, send the [synthetic neural example](neural_example.json) to `POST /predict`.

```powershell
$neural = Get-Content -LiteralPath '.\neural_example.json' -Raw
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/predict -ContentType application/json -Body $neural
```

The neural option requires a Sunday issue date and the Sunday report, plus optional reports dated one and six days earlier. Use null or omit unavailable measurements. The Sunday report's `net_to_grid_kw` must match `latest_export_kw`. Set `heat_triplet_common_report` to true only when the supply temperature, exit temperature and exit flow came from a common source report. This flag controls a missingness indicator in the raw-input comparison. The model does not use the calculated heat proxy. A caller with only a Saturday report can use the default persistence forecast.

The neural output is a comparison, with raw predictions. The archived scores come from chronological validation. The exported model is a subsequent fit to all development weeks.

### Opt-in rolling ensemble

Send the [synthetic ensemble request](ensemble_example.json) to the same endpoint. Set `model` to `ensemble` on any issue weekday.

```powershell
$ensemble = Get-Content -LiteralPath '.\ensemble_example.json' -Raw
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/predict -ContentType application/json -Body $ensemble
```

Include 2 to 30 eligible readings in the 30 calendar days ending on the issue date. Order `reports` by date, with one reading per date. Supply all eligible readings the caller had available in that window. The last report must match `latest_report_date` and `latest_export_kw`. Use `net_export_kw` in the history. Leave dates with missing reports out of the request.

The service seeds the local-level estimate with the first supplied report and updates it across the observed readings. The 50/50 blend averages that estimate with the latest reading and repeats the value for all seven forecast days. The example returns about 6,121.43 kW for December 22–28. Moving the issue date to December 22 with the same available reports moves the target dates to December 23–29. Use persistence if you have fewer than two eligible readings in the window.

The serving model accepts issue dates on or after August 4, 2025, so its fitted parameters come entirely from earlier records. The full-history comparison and the 30-day replay both refit by validation block. The 30-day replay also uses the same request window as the service. The request uses a 30-day history to keep serving stateless.

To regenerate the [fitted local-level parameters](models/weekly_ensemble.json) used by the service, first [export the daily development readings](#export-the-daily-development-readings). Then run:

```powershell
python train_weekly_ensemble.py data/ensemble-fit/development.json data/ensemble-fit/weekly_ensemble.json
```

The fit selects the local-level variance ratio by likelihood on the screened development readings. It saves the parameters and data hash. Use a fresh output path when rerunning the fit.


### Grafana development replay

From the project folder, regenerate the dashboard from saved predictions and start the local Grafana viewer.

```powershell
node monitoring/build-dashboard.mjs
docker compose -f monitoring/compose.yaml up -d
```

Open [Lightning Dock forecast monitoring](http://127.0.0.1:3307/d/lightning-dock-development). The dashboard compares forecast error by lead, shows one archived outlook alongside actuals, and displays weekly error across 271 matched development weeks. The two persistence series use Saturday and Sunday reports to forecast the same target dates. Neural results use the saved Sunday validation predictions. Archived dates omit report receipt times, and the replay does not record live forecasts or schedule any runs.

Grafana 12.3.0 served all three replay panels in a local test. The queries returned seven lead days, seven archived target dates and 271 dated weekly errors.

Stop this local viewer with `docker compose -f monitoring/compose.yaml down`. The rolling API starts a new seven-day window on request. The published development evaluation stays anchored to the original weekly schedule.

### Local Lambda and Kubernetes

The Lambda handler accepts the same prediction request as a direct JSON event. Its container uses the AWS runtime emulator for local verification.

```text
docker build -f Dockerfile.lambda -t lightning-dock-weekly-lambda .
docker run --rm -p 127.0.0.1:9000:8080 lightning-dock-weekly-lambda
```

Send the JSON example above to the emulator with `Invoke-RestMethod -Method Post -Uri http://127.0.0.1:9000/2015-03-31/functions/function/invocations -ContentType application/json -Body $request`.

For Kubernetes, install [kind](https://kind.sigs.k8s.io/docs/user/quick-start/) and `kubectl`, then build the regular HTTP image as shown above.

```text
kind create cluster --name lightning-dock
kind load docker-image lightning-dock-weekly:latest --name lightning-dock
kubectl --context kind-lightning-dock apply -f kubernetes/weekly.yaml
kubectl --context kind-lightning-dock rollout status deployment/lightning-dock-weekly
kubectl --context kind-lightning-dock port-forward service/lightning-dock-weekly 8000:8000
```

While port forwarding runs, use the same `/predict`, `/health` and `/comparisons` requests as the Docker service. Stop port forwarding before removing the local cluster with `kind delete cluster --name lightning-dock`.

#### Kubernetes demo

The following capture uses actual responses from the local Kubernetes Service with synthetic inputs. Monday persistence returns seven values of 6,200 kW. The opt-in Sunday neural forecast returns seven distinct values. The deployment reached 1/1 ready before both requests ran.

![Kubernetes demo showing a ready deployment and seven forecast dates for each request](docs/kubernetes-demo.png)

[Live command transcript](docs/kubernetes-demo.txt) · [Repeat the demo](kubernetes/demo.ps1)

Run `./kubernetes/demo.ps1` after the local deployment becomes ready. The script runs the original persistence and neural examples plus Monday and Tuesday ensemble requests through the Kubernetes Service from inside the pod. Use `-Context` and `-Kubeconfig` to point it at a different local cluster.

#### Rolling ensemble demo

The updated deployment reached 1/1 ready. Two synthetic ensemble requests used the same reports and returned 6,121.43 kW for each forecast day. The default persistence and Sunday neural examples also passed.

| Request | Seven forecast dates |
|---|---|
| Monday issue, December 21, 2026 | December 22 through December 28 |
| Tuesday issue, December 22, 2026 | December 23 through December 29 |

[Verified Kubernetes transcript](docs/kubernetes-ensemble-demo.txt) · [Ensemble request fixture](ensemble_example.json) · [Repeat the demo](kubernetes/demo.ps1)


## Refit and export the neural comparison

Use Node.js, Docker and the DOE archive at the path below. The exporter includes only development weeks, with every target before August 4, 2025. The training container receives the exported development manifest and an output directory. It runs without network access and without access to the raw archive.

```powershell
$inputDir = New-Item -ItemType Directory -Force -Path '.\data\neural-training'
$manifest = node weekly-ridge.mjs --export-plant-development
if ($LASTEXITCODE -ne 0) { throw 'Development export failed' }
[IO.File]::WriteAllText((Join-Path $inputDir.FullName 'development.json'), $manifest + "`n")
docker build -f Dockerfile.train -t lightning-dock-weekly-train .
$out = New-Item -ItemType Directory -Force -Path '.\data\neural-repro'
docker run --rm --network none --mount "type=bind,source=$($inputDir.FullName),target=/input,readonly" --mount "type=bind,source=$($out.FullName),target=/output" lightning-dock-weekly-train /input/development.json /output
```

The output includes the ONNX graph and a manifest with the source hashes, versions, seeds and optimizer warnings. The graph includes median imputation, feature standardization and bounding, both neural fits, and addition of the Sunday baseline. Export checks compare its predictions with the fitted Python model to 0.02 kW on development inputs. The [serving artifact](models/weekly_neural.onnx) and [its manifest](models/weekly_neural.json) are in `models/`.

### Verification

- A second clean container run produced a byte-identical ONNX file. The maximum Python-to-ONNX difference on the development inputs was 0.0011 kW when rounded up. This check compared implementations and did not evaluate the model against actual future output.
- The API reconstructed the exact training feature vectors on all 429 development inputs. The HTTP container and local AWS Lambda emulator agreed on the seven forecast dates and power values for the synthetic request within 0.02 kW. Both kept persistence as the default.
- On kind 0.33.0 with Kubernetes 1.37.0, the deployment reached 1/1 ready. The Service matched Docker's opt-in ONNX response within 0.02 kW and returned persistence for a request without a model option. The temporary test cluster was removed.

## Data and reproduction

Download the operations archive from the [DOE Lightning Dock release](https://gdr.openei.org/submissions/1856) and place it at `data/raw/04_PRODUCTION_INJECTION_GENERATION.zip`. The project uses the daily production, injection, and generation CSV. [Source checksums and data audit](DATA_READINESS.md)

- [Executed EDA notebook](WEEKLY_SEVEN_DAY_EDA.ipynb) covers report quality, trends, seasonality, model errors, and the Sunday switching test.
- [Weekly protocol](WEEKLY_EVALUATION_PROTOCOL.md) describes the target, six expanding folds, and metrics.
- [Ridge batch](WEEKLY_PLANT_DEVELOPMENT.md) and [nonlinear batch](WEEKLY_NONLINEAR_DEVELOPMENT.md) record the model comparisons.
- [Saturday sensitivity results](WEEKLY_SATURDAY_DEVELOPMENT.json) include the development predictions, threshold choices, and matched scores.

### Re-run the Jupyter notebook

Place the DOE archive at the documented path first. The notebook reads the saved development predictions and builds its feature table with the development-only exporter. It runs without fitting models or scoring the reserve.

The reviewer notebook was executed in a fresh Python 3.12 Jupyter kernel inside the network-isolated notebook container. All nine code cells completed and the notebook contains seven saved plots.

Run these PowerShell commands from the project folder for a clean execution. The container includes Node.js, ZIP-capable `bsdtar`, Python 3.12 and the Jupyter kernel. The project is mounted read-only. The executed copy goes under `data/notebook-repro/`.

```powershell
docker build -f Dockerfile.notebook -t lightning-dock-notebook .
$project = (Get-Location).Path
$out = New-Item -ItemType Directory -Force -Path '.\data\notebook-repro'
docker run --rm --network none --mount "type=bind,source=$project,target=/workspace,readonly" --mount "type=bind,source=$($out.FullName),target=/output" lightning-dock-notebook --to notebook --execute --output-dir /output --ExecutePreprocessor.timeout=120 WEEKLY_SEVEN_DAY_EDA.ipynb
```

For a native environment, install Node.js and a `tar` that can extract ZIP members, then use Python 3.12 with a virtual environment.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-notebook.txt
jupyter nbconvert --to notebook --execute --output-dir data/notebook-repro WEEKLY_SEVEN_DAY_EDA.ipynb
```

The nonlinear and Saturday runs used Node.js and Python 3.12 with NumPy 2.5.1 and scikit-learn 1.9.0. The commands below use the Python executable in that environment. Use fresh output paths to preserve the recorded results. The nonlinear runner checks its cohort against the [plant-only Ridge results](WEEKLY_PLANT_DEVELOPMENT_ALPHA_1.json). The Saturday runner uses the [saved Sunday run](WEEKLY_NONLINEAR_DEVELOPMENT.json) to compare scores on overlapping weeks.

```text
python weekly-nonlinear.py WEEKLY_NONLINEAR_REPRO.json
python weekly-saturday.py WEEKLY_SATURDAY_REPRO.json
```

## Delivery status

Development experiments, EDA, the reviewer service, and a clean refit and ONNX export are complete for the current comparison. The small neural network provides the Module 8 comparison, with its convergence warnings documented as a limitation. The opt-in neural endpoint exercises trained inference for Modules 9–10. See the [independent review](CAPSTONE_REVIEW.md) for the prior rubric assessment and the submission checklist. Report reserve results after separate approval.

AI assistance was used for source research, experiment code, development audits, and documentation.
