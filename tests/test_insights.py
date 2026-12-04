import unittest
from datetime import datetime, timedelta

from analytics.insights import JAKARTA, build_insights


class MonitoringInsightsTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 4, 20, 0, tzinfo=JAKARTA)
        self.sites = [
            {"id": "a", "name": "Website A", "enabled": True},
            {"id": "b", "name": "Website B", "enabled": True},
        ]

    def row(self, site="a", minutes=1, status="ONLINE", workflow="PASS", **extra):
        return {
            "website_id": site,
            "checked_at": (self.now - timedelta(minutes=minutes)).isoformat(),
            "status": status,
            "http_status": 500 if status == "ERROR" else 200,
            "workflow_status": workflow,
            "response_time": 0.5,
            "message": "Actual check",
            **extra,
        }

    def model(self, rows, **kwargs):
        return build_insights(self.sites, rows, now=self.now, **kwargs)

    def test_rates_use_check_counts_not_average_of_site_percentages(self):
        rows = [self.row(minutes=3), self.row(minutes=2, status="ERROR", workflow="FAIL"), self.row(site="b")]
        model = self.model(rows)
        self.assertAlmostEqual(model["metrics"]["access_success_rate"], 66.67)
        self.assertEqual(model["metrics"]["total_checks"], 3)
        self.assertEqual(model["attention_count"], 1)
        self.assertEqual(model["counts"]["Normal"], 1)
        self.assertEqual(model["snapshots"][0]["site"]["id"], "a")
        self.assertIn("HTTP 500", model["snapshots"][0]["recommendation"])

    def test_demo_disabled_deleted_and_invalid_dates_are_excluded(self):
        self.sites.append({"id": "disabled", "name": "Disabled", "enabled": False})
        rows = [
            self.row(),
            self.row(status="ERROR", message="[DEMO] Sample"),
            self.row(site="disabled"),
            self.row(site="deleted"),
            self.row(checked_at="invalid"),
            self.row(minutes=-1),
        ]
        model = self.model(rows)
        self.assertEqual(model["metrics"]["total_checks"], 1)
        self.assertEqual(model["active_count"], 2)
        self.assertEqual(model["invalid_timestamps"], 2)
        self.assertEqual(model["counts"]["Normal"], 1)

    def test_stale_data_does_not_count_as_healthy_or_current_failure(self):
        model = self.model([self.row(minutes=11), self.row(site="b", minutes=12, status="ERROR")])
        self.assertEqual(model["counts"]["Data terlambat"], 2)
        self.assertEqual(model["counts"]["Normal"], 0)
        self.assertEqual(model["attention_count"], 0)

    def test_missing_history_is_unknown_not_zero_percent_success(self):
        model = self.model([])
        self.assertEqual(model["counts"]["Belum diperiksa"], 2)
        self.assertIsNone(model["metrics"]["access_success_rate"])
        self.assertIsNone(model["metrics"]["avg_response"])

    def test_period_boundary_and_previous_period_do_not_overlap(self):
        model = self.model([
            self.row(minutes=59),
            self.row(minutes=60, status="ERROR"),
            self.row(minutes=61),
            self.row(minutes=120, status="ERROR"),
            self.row(minutes=121),
        ], hours=1)
        self.assertEqual(model["metrics"]["total_checks"], 2)
        self.assertEqual(model["previous_metrics"]["total_checks"], 2)
        self.assertEqual(model["metrics"]["access_success_rate"], 50)
        self.assertEqual(model["previous_metrics"]["access_success_rate"], 50)

    def test_current_snapshot_does_not_disappear_with_an_empty_selected_period(self):
        model = self.model([self.row(minutes=90, status="ERROR")], hours=1)
        self.assertEqual(model["metrics"]["total_checks"], 0)
        self.assertIsNotNone(model["snapshots"][0]["latest"])
        self.assertEqual(model["snapshots"][0]["state"], "Data terlambat")

    def test_workflow_failure_is_an_issue_even_when_http_access_succeeds(self):
        model = self.model([self.row(workflow="FAIL")])
        self.assertEqual(model["metrics"]["access_success_rate"], 100)
        self.assertEqual(model["metrics"]["workflow_success_rate"], 0)
        self.assertEqual(model["attention_count"], 1)
        self.assertIn("alur pengguna", model["snapshots"][0]["recommendation"])

    def test_streak_ends_at_recovery_or_long_observation_gap(self):
        rows = [
            self.row(minutes=30, status="ERROR"),
            self.row(minutes=8),
            self.row(minutes=7, status="ERROR"),
            self.row(minutes=2, status="ERROR"),
        ]
        snapshot = self.model(rows)["snapshots"][0]
        self.assertEqual(snapshot["streak_count"], 2)
        self.assertEqual(snapshot["observed_since"], self.now - timedelta(minutes=7))
        rows = [self.row(minutes=30, status="ERROR"), self.row(minutes=2, status="ERROR")]
        self.assertEqual(self.model(rows)["snapshots"][0]["streak_count"], 1)

    def test_duplicate_names_remain_separate_sites(self):
        self.sites[1]["name"] = self.sites[0]["name"]
        model = self.model([self.row(), self.row(site="b", status="ERROR")])
        self.assertEqual(len({item["label"] for item in model["snapshots"]}), 2)
        self.assertEqual(model["metrics"]["total_checks"], 2)

    def test_slow_is_successful_access_and_invalid_response_values_are_not_averaged(self):
        rows = [
            self.row(minutes=1, status="SLOW", response_time=6),
            self.row(minutes=2, response_time=None),
            self.row(minutes=3, response_time=float("nan")),
        ]
        model = self.model(rows)
        self.assertEqual(model["metrics"]["access_success_rate"], 100)
        self.assertEqual(model["metrics"]["avg_response"], 6)
        self.assertEqual(model["snapshots"][0]["state"], "Lambat")

    def test_naive_timestamps_are_interpreted_in_jakarta(self):
        model = self.model([self.row(checked_at="2026-12-04T19:59:00")])
        self.assertEqual(model["counts"]["Normal"], 1)
        snapshot = next(item for item in model["snapshots"] if item["site"]["id"] == "a")
        self.assertEqual(snapshot["age_seconds"], 60)


if __name__ == "__main__":
    unittest.main()
