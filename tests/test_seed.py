import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from config.settings import get_websites_path, load_websites, save_websites
from database.db import get_connection, get_history
from database.repository import save_result
from seed import seed_database, sync_seed_websites


class SeedTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.environment = patch.dict(os.environ, {
            "DATABASE_PATH": str(Path(self.directory.name) / "monitoring.db"),
            "WEBSITES_FILE": str(Path(self.directory.name) / "websites.json"),
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_fresh_database_contains_labeled_history_and_workflow_details(self):
        count = seed_database(include_demo=True)
        sites = load_websites()
        history = get_history()
        self.assertTrue(sites)
        self.assertEqual(count, 24 * len(sites))
        self.assertEqual(len(history), count)
        self.assertEqual({row["status"] for row in history}, {"ONLINE", "SLOW", "ERROR"})
        for site in sites:
            self.assertEqual(sum(row["website_id"] == site["id"] for row in history), 24)
        for row in history:
            self.assertIn("[DEMO]", row["message"])
            self.assertTrue(json.loads(row["workflow_steps"]))
        with get_connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM alert_states").fetchone()[0], 0)

    def test_repeated_seed_preserves_history_and_user_website_changes(self):
        seed_database(include_demo=True)
        before = get_history()
        sites = load_websites()
        sites[0]["name"] = "Edited by user"
        save_websites(sites)
        self.assertEqual(seed_database(include_demo=True), 0)
        self.assertEqual(get_history(), before)
        self.assertEqual(load_websites(), sites)

    def test_existing_real_history_is_never_augmented_with_demo(self):
        seed_database(include_demo=False)
        save_result({
            "website_id": "real-site",
            "website_name": "Actual monitoring",
            "checked_at": "2026-12-04T12:00:00+07:00",
            "status": "ONLINE",
            "message": "Real check",
        })
        before = get_history()
        self.assertEqual(seed_database(include_demo=True), 0)
        self.assertEqual(get_history(), before)

    def test_no_demo_initializes_schema_and_website_configuration(self):
        self.assertEqual(seed_database(), 0)
        self.assertTrue(get_websites_path().exists())
        self.assertTrue(load_websites())
        self.assertEqual(get_history(), [])

    def test_intentionally_empty_website_list_is_preserved(self):
        save_websites([])
        self.assertEqual(seed_database(include_demo=True), 0)
        self.assertEqual(load_websites(), [])
        self.assertEqual(get_history(), [])

    def test_bogor_seed_catalog_contains_the_20_requested_distinct_urls(self):
        seed_database()
        sites = load_websites()
        hosts = ["", "ppid.", "opendata.", "jdih.", "setda.", "setwan.",
                 "inspektorat.", "disdik.", "dinkes.", "disdukcapil.",
                 "kominfo.", "dishub.", "dinsos.", "disnaker.", "dpupr.",
                 "disparbud.", "dlh.", "bkpsdm."]
        expected_urls = {f"https://{host}kotabogor.go.id/" for host in hosts} | {
            "https://sibadra.kotabogor.go.id/#/",
            "https://perizinan.kotabogor.go.id/portal_22/",
        }
        self.assertEqual({site["url"] for site in sites}, expected_urls)
        self.assertEqual(len(sites), 20)
        self.assertEqual(len({site["id"] for site in sites}), 20)
        for site in sites:
            self.assertTrue(site["enabled"])
            self.assertEqual(site["workflow"][0]["url"], site["url"])

    def test_sync_is_idempotent_and_preserves_existing_ids_urls_and_user_edits(self):
        seed_database()
        defaults = load_websites()
        existing = [
            {**defaults[0], "id": "existing-portal", "url": defaults[0]["url"].rstrip("/"), "name": "Custom portal", "enabled": False, "threshold_seconds": 20},
            {**defaults[1], "url": "https://custom.example.org/", "name": "Edited URL"},
        ]
        save_websites(existing)
        save_result({"website_id": "existing-portal", "website_name": "Custom portal",
                     "checked_at": "2026-12-04T12:00:00+07:00", "status": "ONLINE"})
        history = get_history()
        self.assertEqual(sync_seed_websites(), 18)
        self.assertEqual(load_websites()[:2], existing)
        self.assertEqual(len(load_websites()), 20)
        self.assertEqual(sync_seed_websites(), 0)
        self.assertEqual(load_websites()[:2], existing)
        self.assertEqual(get_history(), history)


if __name__ == "__main__":
    unittest.main()
