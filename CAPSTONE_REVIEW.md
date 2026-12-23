# Independent capstone review

**Provisional score · 13/16.** The independent grader reviewed the local Lightning Dock capstone against the [official 2026 Capstone 1 rubric](https://datatalks.club/courses/ml-zoomcamp/2026/project/capstone1). Official scoring takes place through the course's peer review. The local folder had no Git repository or public submission commit at review time. Reserve scoring remains paused.

## Rubric assessment

| Criterion | Provisional points | Evidence and remaining work |
|---|---:|---|
| Problem description | 2/2 | The [README](README.md#problem-statement) defines the seven-day retrospective forecast, intended analyst, evaluation and limits of the proposed review use case. |
| Exploratory data analysis | 2/2 | The [executed notebook](WEEKLY_SEVEN_DAY_EDA.ipynb) covers missing data, trends, seasonality, plant measurements and chronological errors. Explicitly connecting cleaning, heat ablation and model selection would make the evidence easier to find. |
| Model training and tuning | 3/3 | The [Ridge batch](WEEKLY_PLANT_DEVELOPMENT.md) tested three penalties. The [nonlinear batch](WEEKLY_NONLINEAR_DEVELOPMENT.md) compared boosted trees and a neural network with and without the heat proxy. |
| Training script | 1/1 | [The training entry point](train_weekly_neural.py) refits the neural comparison on development weeks, exports ONNX, and saves model metadata. |
| Reproducibility | 0–1/1 | Raw data acquisition and refit steps are documented. Verify the notebook and training instructions from a clean checkout with all dependencies declared. |
| Model deployment | 1/1 | The [prediction service](serve_weekly.py) uses persistence by default and runs trained ONNX inference on request. |
| Dependency and environment management | 1/2 | Pinned [training](requirements-training.txt) and [serving](requirements-serving.txt) dependencies exist. Add a documented virtual environment and notebook requirements. |
| Containerization | 2/2 | The [Docker image](Dockerfile) and [run instructions](README.md#run-the-prediction-service) are present. |
| Cloud or Kubernetes deployment | 1/2 | The [kind manifests](kubernetes/weekly.yaml) and local verification are documented. Add a reviewer-accessible test URL, screenshot, or video for the second point. |

The 13-point estimate treats clean reproduction as unconfirmed. The review verified six executed notebook cells without saved errors, the ONNX checksum against its manifest, and saved development scores across 275 weeks. The grader did not rerun training, the notebook or the deployments, and did not inspect the reserve.

## Modules 8–10

- **Module 8 · Deep learning.** The trained tabular neural comparison uses a fixed 16-unit hidden layer and two seeds. The [model manifest](models/weekly_neural.json) records unresolved optimizer convergence warnings.
- **Module 9 · Serverless.** The ONNX forecast was tested through the local AWS Lambda emulator. Hosted AWS deployment is outside the recorded verification.
- **Module 10 · Kubernetes.** The local kind Deployment and Service successfully served opt-in neural inference. Capture visible proof for the submission.

## Before submission

- [ ] Document virtual environment creation and activation, notebook dependencies including pandas, Matplotlib and Jupyter, and the ZIP-capable `tar` prerequisite. Verify the notebook and training entry point from a clean checkout.
- [x] Capture the [Kubernetes demo](docs/kubernetes-demo.png) showing the ready deployment, Monday persistence and seven opt-in Sunday neural predictions. See the [command transcript](docs/kubernetes-demo.txt).
- [ ] Publish the capstone to a public GitHub repository and verify the exact commit and reviewer instructions.
- [ ] Submit the repository URL and exact commit by **January 4, 2027 at 23:00 UTC**.
- [ ] Complete the three assigned peer reviews after submission.

The [submission rules](https://datatalks.club/courses/ml-zoomcamp/2026/project/capstone1#submission-details) do not require scoring the reserve. The capstone can proceed with the reported development results while reserve scoring remains paused.
