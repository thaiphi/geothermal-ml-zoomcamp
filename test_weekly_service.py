import unittest
from datetime import date, timedelta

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


if __name__ == "__main__":
    unittest.main()
