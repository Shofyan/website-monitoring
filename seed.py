"""Initialize website configuration and seed an empty database without network calls."""

import argparse
import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit

from config.settings import (
    get_websites_path,
    load_json,
    load_websites,
    save_websites,
)
from database.db import get_connection, init_db


def sync_seed_websites():
    """Add missing bundled targets while preserving existing IDs and user settings."""
    def url_key(url):
        parsed = urlsplit(url.strip())
        return (parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), parsed.query)

    websites = load_websites()
    defaults = load_json("config/websites.json", {"websites": []}).get("websites", [])
    known_ids = {site["id"] for site in websites}
    known_urls = {url_key(site["url"]) for site in websites}
    added = 0
    for site in defaults:
        key = url_key(site["url"])
        if site["id"] in known_ids or key in known_urls:
            continue
        websites.append(site)
        known_ids.add(site["id"])
        known_urls.add(key)
        added += 1
    if added:
        save_websites(websites)
    print(f"Sinkronisasi website: {added} ditambahkan; total {len(websites)}. Pengaturan website lama tetap dipertahankan.")
    return added


def demo_results(websites):
    """Generate 24 hourly samples per site, clearly marked as simulated data."""
    now = datetime.now(ZoneInfo("Asia/Jakarta")).replace(microsecond=0)
    for hour in range(24, 0, -1):
        for index, site in enumerate(websites):
            sample = hour + index
            status = "ERROR" if sample % 13 == 0 else "SLOW" if sample % 7 == 0 else "ONLINE"
            threshold = float(site.get("threshold_seconds", 5))
            response_time = round(threshold + 0.5, 3) if status == "SLOW" else round(0.2 + sample % 6 * 0.12, 3)
            workflow_status = "FAIL" if status == "ERROR" else "PASS"
            yield {
                "website_id": site["id"],
                "website_name": site["name"],
                "checked_at": (now - timedelta(hours=hour)).isoformat(),
                "http_status": 503 if status == "ERROR" else 200,
                "response_time": response_time,
                "status": status,
                "message": "[DEMO] Data simulasi seed, bukan hasil monitoring nyata.",
                "workflow_status": workflow_status,
                "workflow_duration": round(response_time + 0.4, 3),
                "workflow_message": "[DEMO] Simulasi browser workflow.",
                "page_load_time": round(response_time + 0.1, 3),
                "final_url": site["url"],
                "page_title": f"[DEMO] {site['name']}",
                "workflow_steps": json.dumps([{
                    "step": 1,
                    "action": "open",
                    "status": workflow_status,
                    "duration": response_time,
                    "message": "[DEMO] Simulasi membuka halaman.",
                }]),
            }


def seed_database(include_demo=False):
    # Copy bundled targets only once; an existing (even empty) list belongs to the user.
    if not get_websites_path().exists():
        defaults = load_json("config/websites.json", {"websites": []})
        save_websites(defaults.get("websites", []))
        print("Konfigurasi website awal disalin.")

    init_db()
    if not include_demo:
        print("Database siap. Riwayat demo dinonaktifkan.")
        return 0

    with get_connection() as conn:
        # Serialize the emptiness check and insert, including concurrent seed invocations.
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM monitoring_results LIMIT 1").fetchone():
            print("Seed dilewati: riwayat monitoring sudah ada.")
            return 0

        count = 0
        for result in demo_results(load_websites()):
            columns = ", ".join(result)
            placeholders = ", ".join("?" for _ in result)
            conn.execute(
                f"INSERT INTO monitoring_results ({columns}) VALUES ({placeholders})",
                tuple(result.values()),
            )
            count += 1

    print(f"Seed selesai: {count} riwayat DEMO ditambahkan (tanpa request HTTP/Telegram).")
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sync-websites", action="store_true",
        help="Tambahkan target seed yang belum terdaftar tanpa menimpa website yang sudah ada.",
    )
    parser.add_argument(
        "--demo",
        action=argparse.BooleanOptionalAction,
        default=os.getenv("SEED_DEMO", "false").strip().lower() in ("true", "1", "yes"),
        help="Tambahkan riwayat simulasi hanya jika database kosong (default: tanpa demo).",
    )
    args = parser.parse_args()
    seed_database(include_demo=args.demo)
    if args.sync_websites:
        sync_seed_websites()
