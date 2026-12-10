"""Runtime settings shared by offline RPA comparisons and speed measurements."""

import json
from pathlib import Path


CONFIG = Path(__file__).resolve().parents[2] / "config/rpa_offline.json"
CACHE_KEYS = ("reuse_judge", "reuse_judge_seal", "reuse_knowledge", "reuse_delivery")


def load_settings():
    return json.loads(CONFIG.read_text())
