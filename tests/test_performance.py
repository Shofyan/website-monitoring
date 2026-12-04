import unittest
from unittest.mock import Mock, patch

import requests

from monitoring.performance import execute_http_load, valid_performance_url


class PerformanceTests(unittest.TestCase):
    def test_real_website_urls_are_accepted_and_invalid_urls_rejected(self):
        for url in ["https://dprd.kotabogor.go.id/", "https://skm.go.id/share/survey", "http://127.0.0.1:8501"]:
            self.assertTrue(valid_performance_url(url), url)
        for url in ["file:///tmp/test", "https://", "https://site.test:wrong", "https://user:pass@site.test", "https://bad host.test/"]:
            self.assertFalse(valid_performance_url(url), url)

    @patch("monitoring.performance.requests.get")
    def test_requests_and_export_metadata_use_the_actual_target(self, get):
        get.return_value = Mock(status_code=200)
        url = "https://dprd.kotabogor.go.id/"
        summary, details = execute_http_load(url, 2, 2)
        self.assertEqual(get.call_count, 4)
        self.assertTrue(all(call.args[0] == url for call in get.call_args_list))
        self.assertEqual(summary["URL Target"], url)
        self.assertEqual(summary["Total Request"], 4)
        self.assertEqual(summary["Berhasil"], 4)
        self.assertEqual(summary["Error Rate (%)"], 0)
        self.assertNotIn("CPU (%)", summary)
        self.assertNotIn("RAM (%)", summary)
        self.assertTrue(all(row["URL Target"] == url for row in details))

    @patch("monitoring.performance.requests.get")
    def test_http_failure_and_timeout_are_reported_as_failed_requests(self, get):
        get.side_effect = [Mock(status_code=500), requests.Timeout("Timed out")]
        summary, details = execute_http_load("https://example.org/", 1, 2)
        self.assertEqual(summary["Gagal"], 2)
        self.assertEqual(summary["Error Rate (%)"], 100)
        self.assertEqual(details[0]["error"], "HTTP 500")
        self.assertEqual(details[1]["error"], "Timed out")


if __name__ == "__main__":
    unittest.main()
