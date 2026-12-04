"""Persistent SLO policy shared by all dashboard viewers."""

import json
import math
import os
import tempfile
from pathlib import Path

from config.settings import BASE_DIR

DEFAULT_SLO = {"enabled": True, "target_percent": 99.9, "window_days": 30, "minimum_checks": 20}


def validate_slo(settings):
    policy = {**DEFAULT_SLO, **settings}
    target = policy["target_percent"]
    if isinstance(target, bool) or not isinstance(target, (int, float)) or not math.isfinite(target) or not 1 <= target <= 100:
        raise ValueError("Target SLO harus antara 1 dan 100 persen.")
    if type(policy["window_days"]) is not int or policy["window_days"] not in (1, 7, 30):
        raise ValueError("Periode SLO harus 1, 7, atau 30 hari.")
    if type(policy["minimum_checks"]) is not int or not 1 <= policy["minimum_checks"] <= 10000:
        raise ValueError("Minimal pemeriksaan harus antara 1 dan 10.000.")
    if type(policy["enabled"]) is not bool:
        raise ValueError("Status aktif SLO tidak valid.")
    return {key: policy[key] for key in DEFAULT_SLO}


def settings_path():
    return BASE_DIR / os.getenv("SLO_SETTINGS_FILE", "data/slo.json")


def load_slo_settings():
    path = settings_path()
    if not path.exists():
        return DEFAULT_SLO.copy()
    with path.open(encoding="utf-8") as stream:
        return validate_slo(json.load(stream))


def save_slo_settings(settings):
    policy = validate_slo(settings)
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary_path = Path(stream.name)
            json.dump(policy, stream, indent=2)
        os.replace(temporary_path, path)
    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()
    return policy
