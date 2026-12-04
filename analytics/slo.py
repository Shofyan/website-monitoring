"""Check-based availability objectives; these are not time-based uptime metrics."""

from decimal import Decimal

from analytics.insights import build_insights
from config.slo import validate_slo


def evaluate_slo(websites, history, settings, now=None):
    policy = validate_slo(settings)
    model = build_insights(websites, history, hours=policy["window_days"] * 24, now=now)
    results = []
    target = Decimal(str(policy["target_percent"]))
    for item in model["snapshots"]:
        metrics = item["metrics"]
        total = metrics["total_checks"]
        good = metrics["online"] + metrics["slow"]
        bad = metrics["errors"]
        ready = total >= policy["minimum_checks"]
        meets_target = Decimal(good * 100) >= target * total if total else None
        allowed_errors = Decimal(total) * (100 - target) / 100
        if total:
            remaining = max(0.0, float((allowed_errors - bad) / allowed_errors * 100)) if allowed_errors else (100.0 if bad == 0 else 0.0)
        else:
            remaining = None
        results.append({
            "website_id": item["site"]["id"], "website": item["label"],
            "total": total, "good": good, "bad": bad,
            "actual_percent": good / total * 100 if total else None,
            "target_percent": policy["target_percent"],
            "budget_remaining_percent": remaining if ready else None,
            "status": "Data belum cukup" if not ready else "Tercapai" if meets_target else "Di bawah target",
        })
    return {
        "results": results, "policy": policy,
        "met": sum(row["status"] == "Tercapai" for row in results),
        "missed": sum(row["status"] == "Di bawah target" for row in results),
        "insufficient": sum(row["status"] == "Data belum cukup" for row in results),
        "first_time": model["first_time"], "now": model["now"],
    }
