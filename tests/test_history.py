import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from database.db import init_db, query_history
from database.repository import save_result


class HistoryQueryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        environment = patch.dict(os.environ, {"DATABASE_PATH": str(Path(directory.name) / "history.db")})
        environment.start()
        self.addCleanup(environment.stop)
        init_db()
        self.day = date(2026, 12, 4)

    def add(self, checked_at, name="Website A", message="OK", status="ONLINE"):
        save_result({
            "website_id": name, "website_name": name,
            "checked_at": checked_at, "status": status, "message": message,
        })

    def test_jakarta_date_boundaries_include_end_day_and_respect_offsets(self):
        self.add("2026-12-03T23:59:59+07:00")
        self.add("2026-12-03T17:00:00Z")  # Midnight Jakarta, December 4.
        self.add("2026-12-04T23:59:59+07:00")
        self.add("2026-12-05T00:00:00+07:00")
        rows, total = query_history(self.day, self.day)
        self.assertEqual(total, 2)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["checked_at"], "2026-12-04T23:59:59+07:00")

    def test_filters_are_applied_before_limit_and_matching_count_is_not_limited(self):
        for minute in range(30):
            self.add(f"2026-12-04T12:{minute:02d}:00+07:00", message="Target error", status="ERROR")
        for minute in range(30, 40):
            self.add(f"2026-12-04T12:{minute:02d}:00+07:00", name="Website B")
        rows, total = query_history(self.day, self.day, limit=25, website_name="Website A", search="error")
        self.assertEqual(total, 30)
        self.assertEqual(len(rows), 25)
        self.assertEqual(rows[0]["checked_at"], "2026-12-04T12:29:00+07:00")
        self.assertTrue(all(row["website_name"] == "Website A" for row in rows))

    def test_search_is_literal_not_regex_or_sql_wildcard(self):
        self.add("2026-12-04T12:00:00+07:00", message="100%_done [OK]")
        self.add("2026-12-04T12:01:00+07:00", message="100 percent done")
        for search in ["%_", "[OK]", "100%_done"]:
            rows, total = query_history(self.day, self.day, search=search)
            self.assertEqual(total, 1, search)
            self.assertEqual(rows[0]["message"], "100%_done [OK]")

    def test_naive_timestamps_use_jakarta_and_order_uses_time_not_insert_id(self):
        self.add("2026-12-04T23:59:00")
        self.add("2026-12-04T00:00:00")
        rows, total = query_history(self.day, self.day)
        self.assertEqual(total, 2)
        self.assertEqual(rows[0]["checked_at"], "2026-12-04T23:59:00")

    def test_empty_range_and_invalid_settings(self):
        self.assertEqual(query_history(self.day, self.day), ([], 0))
        with self.assertRaises(ValueError):
            query_history(date(2026, 12, 5), self.day)
        with self.assertRaises(ValueError):
            query_history(self.day, self.day, limit=10000)


if __name__ == "__main__":
    unittest.main()
