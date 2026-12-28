param(
    [string]$Context = 'kind-lightning-dock',
    [string]$Kubeconfig
)
$ErrorActionPreference = 'Stop'
$kubectlOptions = @('--context', $Context)
if ($Kubeconfig) { $kubectlOptions += @('--kubeconfig', $Kubeconfig) }

kubectl @kubectlOptions get deployment,service lightning-dock-weekly
if ($LASTEXITCODE -ne 0) { throw 'Kubernetes resource check failed' }

$examplePath = Join-Path (Split-Path -Parent $PSScriptRoot) 'neural_example.json'
$example = Get-Content -LiteralPath $examplePath -Raw
$fixture = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($example))
$ensemblePath = Join-Path (Split-Path -Parent $PSScriptRoot) 'ensemble_example.json'
$ensemble = Get-Content -LiteralPath $ensemblePath -Raw
$ensembleFixture = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($ensemble))
$check = @'
import base64
from datetime import date, timedelta
import json
import math
import sys
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

base = "http://lightning-dock-weekly:8000"
for attempt in range(20):
    try:
        with urlopen(base + "/health", timeout=2) as response:
            assert json.load(response) == {"status": "ok"}
        break
    except URLError:
        if attempt == 19:
            raise
        time.sleep(1)

def forecast(payload):
    request = Request(base + "/predict", json.dumps(payload).encode(),
                      {"Content-Type": "application/json"})
    with urlopen(request, timeout=10) as response:
        return json.load(response)

monday = dict(issue_date="2025-06-09", latest_report_date="2025-06-09", latest_export_kw=6200)
sunday = json.loads(base64.b64decode(sys.argv[1]))
ensemble = json.loads(base64.b64decode(sys.argv[2]))
tuesday = {**ensemble, "issue_date": "2026-12-22"}
cases = [(monday, "persistence"), (sunday, "neural"), (ensemble, "ensemble"), (tuesday, "ensemble")]
for payload, expected_model in cases:
    result = forecast(payload)
    issue = date.fromisoformat(payload["issue_date"])
    assert result["model"] == expected_model
    assert result["issue_date"] == payload["issue_date"]
    assert result["latest_report_date"] == payload["latest_report_date"]
    points = result["forecast"]
    assert [r["date"] for r in points] == [(issue + timedelta(days=i)).isoformat() for i in range(1, 8)]
    values = [r["net_export_kw"] for r in points]
    assert all(math.isfinite(value) for value in values)
    if expected_model == "persistence":
        assert values == [6200] * 7
    else:
        if expected_model == "neural":
            assert len(set(values)) > 1
        else:
            assert all(math.isclose(value, 6121.428571428571) for value in values)
    print(f"PASS {issue:%A} {expected_model} | issue={issue} | report={result['latest_report_date']}")
    for r in points:
        print(f"  {r['date']}  {r['net_export_kw']:9.2f} kW")
'@
$script = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($check))
kubectl @kubectlOptions exec deployment/lightning-dock-weekly -- python -B -c "import base64;exec(base64.b64decode('$script'))" $fixture $ensembleFixture
if ($LASTEXITCODE -ne 0) { throw 'Kubernetes forecast demo failed' }
