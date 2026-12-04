import threading
import unittest
from unittest.mock import patch

from monitoring.monitor import check_one_website, run_all_checks, run_single_check


class MonitoringResultTests(unittest.TestCase):
    def setUp(self):
        self.site = {
            "id": "dprd-bogor",
            "name": "Website DPRD Kota Bogor",
            "url": "https://dprd.kotabogor.go.id/",
            "enabled": True,
        }
        self.config = {"telegram_enabled": True}
        patches = {
            "check_http": {
                "status": "ONLINE", "http_status": 200,
                "response_time": 0.4, "message": "OK",
            },
            "run_workflow": {
                "status": "PASS", "duration": 0.8,
                "message": "OK", "steps": [],
            },
            "save_result": None,
            "get_alert_state": None,
            "update_alert_state": None,
            "send_alert": True,
            "load_app_config": self.config,
            "load_websites": [self.site],
        }
        for name, value in patches.items():
            mock = patch(f"monitoring.monitor.{name}", return_value=value)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def test_single_check_returns_the_saved_result_to_dashboard(self):
        result = run_single_check(self.site["id"])
        self.assertIsInstance(result, dict)
        self.assertEqual(result.get("website_name"), self.site["name"])
        self.assertEqual(result["status"], "ONLINE")
        self.save_result.assert_called_once_with(result)
        self.send_alert.assert_not_called()

    def test_result_is_returned_for_alert_and_recovery_paths(self):
        scenarios = [
            ("ERROR", "FAIL", None, True),
            ("ERROR", "FAIL", None, False),
            ("SLOW", "PASS", {"is_alerting": 1}, True),
            ("ONLINE", "PASS", {"is_alerting": 1}, True),
        ]
        for status, workflow_status, state, alert_sent in scenarios:
            with self.subTest(status=status, state=state, alert_sent=alert_sent):
                self.check_http.return_value["status"] = status
                self.run_workflow.return_value["status"] = workflow_status
                self.get_alert_state.return_value = state
                self.send_alert.return_value = alert_sent
                result = check_one_website(self.site, self.config)
                self.assertIsInstance(result, dict)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["workflow_status"], workflow_status)
                self.assertEqual(self.save_result.call_args.args[0], result)

    def test_all_checks_return_results_and_skip_disabled_websites(self):
        self.load_websites.return_value = [self.site, {**self.site, "enabled": False}]
        results = run_all_checks()
        self.assertEqual(len(results), 1)
        self.assertIsInstance(results[0], dict)
        self.assertEqual(results[0]["website_id"], self.site["id"])
        self.save_result.assert_called_once_with(results[0])

    def test_all_checks_stops_early_when_stop_event_is_set(self):
        second_site = {**self.site, "id": "site-2", "name": "Site 2"}
        third_site = {**self.site, "id": "site-3", "name": "Site 3"}
        self.load_websites.return_value = [self.site, second_site, third_site]

        stop_event = threading.Event()
        progress_calls = []

        def on_progress(completed, total, site):
            progress_calls.append((completed, total, site["id"]))
            if completed == 1:
                stop_event.set()

        results = run_all_checks(stop_event=stop_event, progress_callback=on_progress)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["website_id"], self.site["id"])
        self.assertEqual(
            progress_calls,
            [(0, 3, "dprd-bogor"), (1, 3, "dprd-bogor")],
        )


if __name__ == "__main__":
    unittest.main()
