"""HTTP performance checks against the selected monitoring target."""

import math
import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse

import pandas as pd
import requests


def valid_performance_url(url):
    try:
        parsed = urlparse(url.strip())
        return (
            parsed.scheme in ("http", "https")
            and bool(parsed.hostname)
            and not parsed.username
            and not parsed.password
            and not any(character.isspace() for character in url)
            and (parsed.port is None or 1 <= parsed.port <= 65535)
        )
    except (ValueError, AttributeError):
        return False


def execute_http_load(url: str, concurrent_users: int, requests_per_user: int, timeout: int = 10):
    """Menjalankan pengujian HTTP website target dengan sejumlah pengguna virtual."""
    if not valid_performance_url(url):
        raise ValueError("URL target harus berupa alamat HTTP/HTTPS yang valid.")
    if not 1 <= concurrent_users <= 20 or not 1 <= requests_per_user <= 10:
        raise ValueError("Pengguna harus 1–20 dan request per pengguna harus 1–10.")

    def virtual_user(user_number):
        results = []
        for request_number in range(requests_per_user):
            started = time.perf_counter()
            try:
                response = requests.get(
                    url,
                    timeout=timeout,
                    headers={"User-Agent": "WebsiteMonitoring-PerformanceTest/1.0"},
                )
                elapsed = time.perf_counter() - started
                results.append({
                    "user": user_number,
                    "request": request_number + 1,
                    "success": 200 <= response.status_code < 400,
                    "http_status": response.status_code,
                    "response_time": elapsed,
                    "error": "" if 200 <= response.status_code < 400 else f"HTTP {response.status_code}",
                })
            except requests.RequestException as exc:
                elapsed = time.perf_counter() - started
                results.append({
                    "user": user_number,
                    "request": request_number + 1,
                    "success": False,
                    "http_status": None,
                    "response_time": elapsed,
                    "error": str(exc)[:180],
                })
        return results

    started_all = time.perf_counter()
    all_results = []
    with ThreadPoolExecutor(max_workers=concurrent_users) as executor:
        futures = [executor.submit(virtual_user, user) for user in range(1, concurrent_users + 1)]
        for future in as_completed(futures):
            all_results.extend(future.result())
    total_duration = time.perf_counter() - started_all

    response_times = [item["response_time"] for item in all_results]
    success_count = sum(1 for item in all_results if item["success"])
    failed_count = len(all_results) - success_count
    sorted_times = sorted(response_times)
    p95_index = min(
        len(sorted_times) - 1,
        max(0, math.ceil(0.95 * len(sorted_times)) - 1)
    ) if sorted_times else 0

    summary_row = {
        "Waktu Pengujian": pd.Timestamp.now().strftime("%d %b %Y, %H:%M:%S"),
        "Pengguna Bersamaan": concurrent_users,
        "Total Request": len(all_results),
        "Berhasil": success_count,
        "Gagal": failed_count,
        "Rata-rata Response (s)": statistics.mean(response_times) if response_times else 0,
        "P95 Response (s)": sorted_times[p95_index] if sorted_times else 0,
        "Durasi Total (s)": total_duration,
        "Throughput (req/s)": len(all_results) / total_duration if total_duration else 0,
        "Error Rate (%)": (failed_count / len(all_results) * 100) if all_results else 0,
    }
    summary_row["URL Target"] = url
    for result in all_results:
        result["URL Target"] = url
    return summary_row, all_results
