
from datetime import datetime, timedelta
from statistics import mean
from math import isfinite


def filter_history(history: list, hours: int = None) -> list:
    """Memfilter riwayat berdasarkan rentang waktu."""

    if hours is None:
        return history

    now = datetime.now().astimezone()
    start_time = now - timedelta(hours=hours)

    filtered = []

    for item in history:
        checked_at = item.get("checked_at")

        if not checked_at:
            continue

        try:
            check_time = datetime.fromisoformat(checked_at)

            if check_time.tzinfo is None:
                check_time = check_time.astimezone()

            if start_time <= check_time <= now:
                filtered.append(item)

        except (ValueError, TypeError):
            continue

    return filtered


def calculate_percentile(
    values: list,
    percentile: float
) -> float | None:
    """Menghitung percentile dengan interpolasi linear."""

    if not values:
        return None

    if not 0 <= percentile <= 100:
        raise ValueError("Percentile harus antara 0 dan 100.")

    sorted_values = sorted(values)

    if len(sorted_values) == 1:
        return round(sorted_values[0], 3)

    position = (len(sorted_values) - 1) * percentile / 100

    lower_index = int(position)
    upper_index = min(
        lower_index + 1,
        len(sorted_values) - 1
    )

    fraction = position - lower_index

    result = (
        sorted_values[lower_index] * (1 - fraction)
        + sorted_values[upper_index] * fraction
    )

    return round(result, 3)


def calculate_metrics(history: list) -> dict:
    """Menghitung HTTP metrics dan workflow metrics."""

    # Hanya catatan dengan status HTTP yang valid.
    http_results = [
        item for item in history
        if item.get("status") in ("ONLINE", "SLOW", "ERROR")
    ]

    total_checks = len(http_results)

    online = sum(
        1 for item in http_results
        if item["status"] == "ONLINE"
    )

    slow = sum(
        1 for item in http_results
        if item["status"] == "SLOW"
    )

    errors = sum(
        1 for item in http_results
        if item["status"] == "ERROR"
    )

    # Hanya response time berupa angka finite dan non-negatif.
    response_times = []

    for item in http_results:
        value = item.get("response_time")

        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and isfinite(value)
            and value >= 0
        ):
            response_times.append(float(value))

    workflow_results = [
        item for item in history
        if item.get("workflow_status") in ("PASS", "FAIL")
    ]

    workflow_pass = sum(
        1 for item in workflow_results
        if item["workflow_status"] == "PASS"
    )

    workflow_fail = sum(
        1 for item in workflow_results
        if item["workflow_status"] == "FAIL"
    )

    return {
        "total_checks": total_checks,

        "online": online,
        "slow": slow,
        "errors": errors,

        "error_rate": (
            round(errors / total_checks * 100, 2)
            if total_checks else None
        ),

        "slow_rate": (
            round(slow / total_checks * 100, 2)
            if total_checks else None
        ),

        "avg_response": (
            round(mean(response_times), 3)
            if response_times else None
        ),

        "p95_response": calculate_percentile(
            response_times, 95
        ),

        "workflow_total": len(workflow_results),
        "workflow_pass": workflow_pass,
        "workflow_fail": workflow_fail,

        "workflow_success_rate": (
            round(
                workflow_pass / len(workflow_results) * 100,
                2
            )
            if workflow_results else None
        )
    }
