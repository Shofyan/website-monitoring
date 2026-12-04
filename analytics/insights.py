"""Management monitoring metrics based on real observations, never synthetic history."""

from collections import Counter
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from analytics.metrics import calculate_metrics

JAKARTA = ZoneInfo("Asia/Jakarta")
HTTP_STATUSES = {"ONLINE", "SLOW", "ERROR"}


def parse_check_time(value):
    try:
        checked_at = datetime.fromisoformat(str(value))
        if checked_at.tzinfo is None:
            checked_at = checked_at.replace(tzinfo=JAKARTA)
        return checked_at.astimezone(JAKARTA)
    except (ValueError, TypeError, OverflowError):
        return None


def is_demo(row):
    return (row.get("message") or "").startswith("[DEMO]")


def period_metrics(rows):
    metrics = calculate_metrics(rows)
    total = metrics["total_checks"]
    metrics["access_success_rate"] = (
        round((metrics["online"] + metrics["slow"]) / total * 100, 2)
        if total else None
    )
    return metrics


def needs_attention(row):
    return row.get("status") in {"ERROR", "SLOW"} or row.get("workflow_status") == "FAIL"


def recommendation(row, state):
    if state == "Data terlambat":
        return "Periksa worker monitoring dan koneksi; jalankan pengecekan ulang untuk memastikan kondisi terkini."
    if state == "Belum diperiksa":
        return "Jalankan pengecekan pertama agar kondisi layanan dapat dinilai."
    code = row.get("http_status")
    if row.get("status") == "ERROR":
        if isinstance(code, int) and code >= 500:
            return f"Minta tim pengelola website memeriksa log aplikasi/server terkait HTTP {code}."
        if isinstance(code, int) and code >= 400:
            return f"Periksa alamat halaman dan izin akses terkait HTTP {code}."
        return "Periksa koneksi, DNS, dan batas waktu akses pada detail hasil pemeriksaan."
    if row.get("workflow_status") == "FAIL":
        return "Periksa langkah alur pengguna yang gagal; cek halaman, selector, dan perubahan tampilan."
    if state == "Lambat":
        return "Tinjau waktu respons terhadap ambang website dan periksa kembali bila kelambatan berulang."
    return "Lanjutkan pemantauan berkala."


def build_insights(websites, history, hours=24, interval_seconds=300, now=None):
    now = (now or datetime.now(JAKARTA)).astimezone(JAKARTA)
    sites = [site for site in websites if site.get("enabled", True)]
    site_ids = {site["id"] for site in sites}
    by_site = {site["id"]: [] for site in sites}
    real_rows = []
    invalid_timestamps = 0
    for row in history:
        if is_demo(row) or row.get("website_id") not in site_ids:
            continue
        checked_at = parse_check_time(row.get("checked_at"))
        if checked_at is None or checked_at > now:
            invalid_timestamps += 1
            continue
        observation = {**row, "_time": checked_at}
        real_rows.append(observation)
        by_site[row["website_id"]].append(observation)

    real_rows.sort(key=lambda row: (row["_time"], row.get("id", 0)))
    start = now - timedelta(hours=hours) if hours is not None else None
    previous_start = start - timedelta(hours=hours) if start is not None else None
    selected_rows = [row for row in real_rows if start is None or row["_time"] >= start]
    previous_rows = [row for row in real_rows if previous_start is not None and previous_start <= row["_time"] < start]
    freshness_seconds = max(60, 2 * interval_seconds)
    snapshots = []
    name_counts = Counter(site["name"] for site in sites)

    for site in sites:
        observations = sorted(by_site[site["id"]], key=lambda row: (row["_time"], row.get("id", 0)))
        latest = observations[-1] if observations else None
        age_seconds = (now - latest["_time"]).total_seconds() if latest else None
        if latest is None:
            state = "Belum diperiksa"
        elif age_seconds > freshness_seconds:
            state = "Data terlambat"
        elif latest.get("status") == "ERROR" or latest.get("workflow_status") == "FAIL":
            state = "Bermasalah"
        elif latest.get("status") == "SLOW":
            state = "Lambat"
        elif latest.get("status") == "ONLINE":
            state = "Normal"
        else:
            state = "Belum diperiksa"

        streak = []
        if latest and needs_attention(latest):
            for row in reversed(observations):
                if not needs_attention(row):
                    break
                if streak and (streak[-1]["_time"] - row["_time"]).total_seconds() > freshness_seconds:
                    break
                streak.append(row)
        site_rows = [row for row in selected_rows if row["website_id"] == site["id"]]
        label = site["name"] if name_counts[site["name"]] == 1 else f"{site['name']} ({site['id']})"
        snapshots.append({
            "site": site,
            "label": label,
            "state": state,
            "latest": latest,
            "age_seconds": age_seconds,
            "streak_count": len(streak),
            "observed_since": streak[-1]["_time"] if streak else None,
            "metrics": period_metrics(site_rows),
            "recommendation": recommendation(latest or {}, state),
        })

    rank = {"Bermasalah": 0, "Lambat": 1, "Data terlambat": 2, "Belum diperiksa": 3, "Normal": 4}
    snapshots.sort(key=lambda item: (rank[item["state"]], -item["streak_count"], item["label"]))
    counts = Counter(item["state"] for item in snapshots)
    return {
        "now": now,
        "hours": hours,
        "snapshots": snapshots,
        "counts": counts,
        "active_count": len(sites),
        "attention_count": counts["Bermasalah"] + counts["Lambat"],
        "history": selected_rows,
        "metrics": period_metrics(selected_rows),
        "previous_metrics": period_metrics(previous_rows),
        "previous_count": len(previous_rows),
        "latest_time": real_rows[-1]["_time"] if real_rows else None,
        "first_time": real_rows[0]["_time"] if real_rows else None,
        "freshness_seconds": freshness_seconds,
        "invalid_timestamps": invalid_timestamps,
    }
