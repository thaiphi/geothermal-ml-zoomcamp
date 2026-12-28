import unittest
from datetime import date, timedelta
import json
from pathlib import Path

from serve_weekly import invoke


class ForecastDates(unittest.TestCase):
    def payload(self, issue, latest=None):
        return {
            "issue_date": issue.isoformat(),
            "latest_report_date": (latest or issue).isoformat(),
            "latest_export_kw": 6200,
        }

    def test_persistence_accepts_every_issue_weekday(self):
        for offset in range(7):
            with self.subTest(offset=offset):
                issue = date(2025, 6, 8) + timedelta(days=offset)
                result = invoke(self.payload(issue))
                self.assertEqual(result["model"], "persistence")
                self.assertEqual(result["forecast"], [
                    {"date": (issue + timedelta(days=lead)).isoformat(), "net_export_kw": 6200}
                    for lead in range(1, 8)
                ])

    def test_persistence_reports_age_across_calendar_year(self):
        result = invoke(self.payload(date(2025, 1, 1), date(2024, 12, 31)))
        self.assertEqual(result["report_age_days"], 1)
        self.assertEqual(result["forecast"][0]["date"], "2025-01-02")

    def test_persistence_rejects_future_report(self):
        with self.assertRaisesRegex(ValueError, "on or before"):
            invoke(self.payload(date(2025, 6, 9), date(2025, 6, 10)))

    def test_neural_rejects_monday_even_with_monday_report(self):
        with self.assertRaisesRegex(ValueError, "Sunday issue_date"):
            invoke({**self.payload(date(2025, 6, 9)), "model": "neural", "reports": []})

    def test_neural_rejects_saturday_information_cutoff(self):
        with self.assertRaisesRegex(ValueError, "requires a Sunday report"):
            invoke({**self.payload(date(2025, 6, 8), date(2025, 6, 7)), "model": "neural", "reports": []})


class EnsembleForecast(unittest.TestCase):
    def fixture(self):
        return json.loads(Path(__file__).with_name("ensemble_example.json").read_text())

    def test_ensemble_blends_on_every_weekday(self):
        base = self.fixture()
        for offset in range(7):
            with self.subTest(offset=offset):
                def shift(day):
                    return (date.fromisoformat(day) + timedelta(days=offset)).isoformat()

                payload = {
                    **base,
                    "issue_date": shift(base["issue_date"]),
                    "latest_report_date": shift(base["latest_report_date"]),
                    "reports": [{**row, "date": shift(row["date"])} for row in base["reports"]],
                }
                result = invoke(payload)
                self.assertEqual(result["model"], "ensemble")
                self.assertEqual(result["report_age_days"], 0)
                self.assertEqual(len(result["forecast"]), 7)
                for lead, point in enumerate(result["forecast"], 1):
                    issue = date.fromisoformat(payload["issue_date"])
                    self.assertEqual(point["date"], (issue + timedelta(days=lead)).isoformat())
                    self.assertAlmostEqual(point["net_export_kw"], 6121.428571428571)

    def test_ensemble_rolls_with_an_older_reading(self):
        payload = {**self.fixture(), "issue_date": "2026-12-22"}
        result = invoke(payload)
        self.assertEqual(result["report_age_days"], 1)
        self.assertEqual(result["forecast"][0]["date"], "2026-12-23")
        self.assertAlmostEqual(result["forecast"][0]["net_export_kw"], 6121.428571428571)

    def test_ensemble_rejects_temporal_leakage_and_missing_history(self):
        payload = self.fixture()
        reports = payload["reports"]
        for changed, message in [
            ({"reports": reports[-1:]}, "2 to 30"),
            ({"reports": [reports[0], *reports]}, "ascending"),
            ({"reports": [*reports, {"date": "2026-12-22", "net_export_kw": 6400}]}, "30 days"),
            ({"reports": [{"date": "2026-11-01", "net_export_kw": 5200}, *reports]}, "30 days"),
            ({"latest_export_kw": 6250}, "must match"),
            ({"issue_date": "2025-08-03", "latest_report_date": "2025-08-03"}, "on or after 2025-08-04"),
        ]:
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, message):
                invoke({**payload, **changed})


if __name__ == "__main__":
    unittest.main()
