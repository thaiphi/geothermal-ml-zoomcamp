"""Local reviewer API for the Lightning Dock seven-day outlook."""

import argparse
from datetime import date, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
FIELDS = {"issue_date", "latest_report_date", "latest_export_kw"}
EXAMPLE = {"issue_date": "2025-06-08", "latest_report_date": "2025-06-07", "latest_export_kw": 6200}
MAX_BODY_BYTES = 4096


def calendar_date(value, name):
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() == value:
                return parsed
        except ValueError:
            pass
    raise ValueError(f"{name} must be a YYYY-MM-DD calendar date")


def forecast(payload):
    if not isinstance(payload, dict) or payload.keys() != FIELDS:
        raise ValueError("Supply exactly issue_date, latest_report_date, and latest_export_kw")
    issue = calendar_date(payload["issue_date"], "issue_date")
    report = calendar_date(payload["latest_report_date"], "latest_report_date")
    power = payload["latest_export_kw"]
    if report > issue:
        raise ValueError("latest_report_date must be on or before issue_date")
    if type(power) not in (float, int) or not 0 <= power <= 20000:
        raise ValueError("latest_export_kw must be a number in the inclusive range 0–20000")
    try:
        days = [(issue + timedelta(days=i)).isoformat() for i in range(1, 8)]
    except OverflowError as error:
        raise ValueError("issue_date must allow seven following calendar days") from error
    return {
        "model": "persistence",
        "issue_date": issue.isoformat(),
        "latest_report_date": report.isoformat(),
        "report_age_days": (issue - report).days,
        "forecast": [{"date": day, "net_export_kw": power} for day in days],
    }


def invoke(payload):
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object")
    model = payload.get("model", "persistence")
    if model == "persistence":
        return forecast({key: value for key, value in payload.items() if key != "model"})
    if model == "ensemble":
        if payload.keys() != FIELDS | {"model", "reports"}:
            raise ValueError("Ensemble forecasts require the forecast fields, model, and reports")
        from ensemble_weekly import predict

        return predict(forecast({key: payload[key] for key in FIELDS}), payload["reports"])
    if model != "neural":
        raise ValueError("model must be persistence, ensemble, or neural")
    if payload.keys() != FIELDS | {"model", "reports"}:
        raise ValueError("Neural forecasts require the forecast fields, model, and reports")
    week = forecast({key: payload[key] for key in FIELDS})
    if date.fromisoformat(week["issue_date"]).weekday() != 6:
        raise ValueError("The neural comparison requires a Sunday issue_date")
    if week["report_age_days"] != 0:
        raise ValueError("The neural comparison requires a Sunday report. Use persistence for older reports.")
    from neural_weekly import predict

    return predict(week, payload["reports"])


def saved_metrics():
    def read(name):
        return json.loads((HERE / name).read_text(encoding="utf-8-sig"))

    ridge = {}
    for alpha in (1, 30, 150):
        pooled = read(f"WEEKLY_PLANT_DEVELOPMENT_ALPHA_{alpha}.json")["pooled"]
        ridge[str(alpha)] = {
            "weeks": pooled["weeks"],
            "mae_kw": {key: pooled[key]["mae"] for key in ("persistence", "raw", "augmented")},
        }
    nonlinear = read("WEEKLY_NONLINEAR_DEVELOPMENT.json")["pooled"]
    saturday = read("WEEKLY_SATURDAY_DEVELOPMENT.json")["chronological_test"]
    return {
        "evaluation": "saved developmental comparisons",
        "reserve_scored": False,
        "sunday": {
            "plant_only_ridge_by_alpha": ridge,
            "nonlinear": {
                "weeks": nonlinear["weeks"],
                "mae_kw": {
                    key: nonlinear[key]["mae_kw"]
                    for key in ("persistence", "tree_raw", "tree_heat", "mlp_raw", "mlp_heat")
                },
            },
        },
        "saturday": {
            "weeks": saturday["weeks"],
            "switches": saturday["switches"],
            "mae_kw": {
                key: saturday[key]["mae_kw"]
                for key in ("persistence", "tree_raw", "chronological_policy")
            },
        },
    }


class ReviewHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def respond(self, status, payload):
        body = json.dumps(payload, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self.respond(HTTPStatus.OK, {"status": "ok"})
        elif self.path == "/comparisons":
            self.respond(HTTPStatus.OK, self.server.comparisons)
        elif self.path == "/":
            self.respond(HTTPStatus.OK, {
                "service": "Lightning Dock weekly outlook",
                "predict": "POST /predict",
                "comparisons": "GET /comparisons",
                "example_request": EXAMPLE,
                "models": ["persistence", "neural", "ensemble"],
            })
        else:
            self.respond(HTTPStatus.NOT_FOUND, {"error": "Unknown route"})

    def do_POST(self):
        if self.path != "/predict":
            self.respond(HTTPStatus.NOT_FOUND, {"error": "Unknown route"})
            return
        if self.headers.get_content_type() != "application/json":
            self.respond(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Expected application/json"})
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = 0
        if length <= 0 or self.headers.get("Transfer-Encoding"):
            self.respond(HTTPStatus.LENGTH_REQUIRED, {"error": "Expected a positive Content-Length"})
            return
        if length > MAX_BODY_BYTES:
            self.respond(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Request body exceeds 4096 bytes"})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, RecursionError):
            self.respond(HTTPStatus.BAD_REQUEST, {"error": "Expected a valid UTF-8 JSON body"})
            return
        except TimeoutError:
            self.respond(HTTPStatus.REQUEST_TIMEOUT, {"error": "Timed out reading the request body"})
            return
        try:
            result = invoke(payload)
        except ValueError as error:
            self.respond(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            return
        except (ImportError, OSError, RuntimeError):
            self.respond(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Model runtime or artifact unavailable"})
            return
        self.respond(HTTPStatus.OK, result)


def make_server(host, port):
    comparisons = saved_metrics()
    server = ThreadingHTTPServer((host, port), ReviewHandler)
    server.comparisons = comparisons
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8000, type=int)
    args = parser.parse_args()
    with make_server(args.host, args.port) as server:
        print(f"Serving at http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
