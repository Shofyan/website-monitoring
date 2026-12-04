import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from analytics.insights import JAKARTA
from analytics.slo import evaluate_slo
from config.slo import DEFAULT_SLO, load_slo_settings, save_slo_settings


class SLOTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 4, 20, tzinfo=JAKARTA)
        self.sites = [{"id": "a", "name": "Website A", "enabled": True}]

    def row(self, status="ONLINE", **extra):
        return {"website_id": "a", "status": status, "workflow_status": "FAIL",
                "checked_at": self.now.isoformat(), "message": "Real", **extra}

    def evaluate(self, rows, **settings):
        return evaluate_slo(self.sites, rows, {**DEFAULT_SLO, "minimum_checks": 1, **settings}, now=self.now)

    def test_target_boundary_and_error_budget(self):
        evaluation = self.evaluate([self.row()] * 99 + [self.row("ERROR")], target_percent=99)
        result = evaluation["results"][0]
        self.assertEqual(result["actual_percent"], 99)
        self.assertEqual(result["status"], "Tercapai")
        self.assertEqual(result["budget_remaining_percent"], 0)
        self.assertEqual(evaluation["met"], 1)

    def test_decision_is_not_made_from_rounded_percentage(self):
        result = self.evaluate([self.row()] * 1999 + [self.row("ERROR")], target_percent=99.951)["results"][0]
        self.assertEqual(result["status"], "Di bawah target")
        self.assertEqual(result["budget_remaining_percent"], 0)

    def test_error_budget_remaining_is_fraction_of_allowed_failures(self):
        result = self.evaluate([self.row()] * 99 + [self.row("ERROR")], target_percent=98)["results"][0]
        self.assertEqual(result["budget_remaining_percent"], 50)

    def test_target_100_percent_handles_zero_allowed_errors(self):
        result = self.evaluate([self.row()], target_percent=100)["results"][0]
        self.assertEqual(result["status"], "Tercapai")
        self.assertEqual(result["budget_remaining_percent"], 100)
        result = self.evaluate([self.row(), self.row("ERROR")], target_percent=100)["results"][0]
        self.assertEqual(result["status"], "Di bawah target")
        self.assertEqual(result["budget_remaining_percent"], 0)

    def test_insufficient_and_missing_samples_are_not_passes(self):
        for rows in ([], [self.row()]):
            result = self.evaluate(rows, minimum_checks=20)["results"][0]
            self.assertEqual(result["status"], "Data belum cukup")
            self.assertIsNone(result["budget_remaining_percent"])

    def test_window_and_source_scope_and_slow_http_success(self):
        self.sites.append({"id": "b", "name": "Disabled", "enabled": False})
        rows = [self.row("SLOW"), self.row("ERROR", message="[DEMO] Simulated"),
                self.row("ERROR", checked_at=(self.now - timedelta(days=2)).isoformat()),
                self.row("ERROR", website_id="b")]
        result = self.evaluate(rows, window_days=1)["results"][0]
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["actual_percent"], 100)

    def test_settings_survive_reload_and_invalid_save_preserves_previous_policy(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "slo.json"
            with patch.dict(os.environ, {"SLO_SETTINGS_FILE": str(path)}):
                self.assertEqual(load_slo_settings(), DEFAULT_SLO)
                policy = save_slo_settings({**DEFAULT_SLO, "target_percent": 98.5, "window_days": 7})
                self.assertEqual(load_slo_settings(), policy)
                for invalid in ({"target_percent": float("nan")}, {"target_percent": 101},
                                {"window_days": 2}, {"minimum_checks": 0}):
                    with self.assertRaises(ValueError):
                        save_slo_settings({**policy, **invalid})
                    self.assertEqual(load_slo_settings(), policy)


if __name__ == "__main__":
    unittest.main()
