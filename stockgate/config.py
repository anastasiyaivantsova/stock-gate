"""Thresholds, resolved in three layers (first match wins):

  1. User profile   -- values a user typed in (config/profiles/<name>.json). Same value in every posture.
  2. Sector block   -- e.g. 'healthcare' overrides in config/thresholds.json, per posture.
  3. Default block  -- base values in config/thresholds.json, per posture.

A field the user left empty simply isn't in the profile, so layers 2-3 supply it.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "thresholds.json"
PROFILES_DIR = ROOT / "config" / "profiles"


class Config:
    def __init__(self, path=CONFIG_PATH, profile=None):
        with open(path) as f:
            self.raw = json.load(f)
        self.version = self.raw["config_version"]
        self.postures = self.raw["postures"]
        self.help = self.raw.get("help", {})
        self.profile = profile or {}            # {"name": str, "values": {key: number}}
        self.decision = dict(self.raw["decision"])
        for k in ("pass_max_flag_points", "conditional_max_flag_points"):
            if k in self.profile.get("values", {}):
                self.decision[k] = self.profile["values"][k]

    @property
    def profile_name(self):
        return self.profile.get("name") or "Default"

    def get(self, sector, posture, key):
        """Returns (value, source). source is 'profile', a sector name, or 'default'."""
        user = self.profile.get("values", {})
        if key in user:
            return user[key], "profile"
        sectors = self.raw["sectors"]
        block = sectors.get(sector, {})
        if key in block:
            return block[key][posture], sector
        return sectors["default"][key][posture], "default"

    def base_value(self, sector, posture, key):
        """Value without the user profile (what 'empty field' falls back to)."""
        if key in ("pass_max_flag_points", "conditional_max_flag_points"):
            return self.raw["decision"][key]
        block = self.raw["sectors"].get(sector, {})
        src = block if key in block else self.raw["sectors"]["default"]
        return src[key][posture]

    def keys(self):
        return list(self.raw["sectors"]["default"].keys()) + ["pass_max_flag_points", "conditional_max_flag_points"]

    def sector_for_sic(self, sic):
        if sic is None:
            return "default"
        for sector, ranges in self.raw["sector_sic_ranges"].items():
            for lo, hi in ranges:
                if lo <= sic <= hi:
                    return sector
        return "default"


# ---------- user profiles ----------
def _slug(name):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name.strip()).strip("_") or "profile"


def list_profiles():
    if not PROFILES_DIR.exists():
        return []
    return sorted(p.stem for p in PROFILES_DIR.glob("*.json"))


def load_profile(name):
    if not name or name == "Default":
        return None
    with open(PROFILES_DIR / f"{_slug(name)}.json") as f:
        return json.load(f)


def save_profile(name, values):
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    clean = {k: float(v) for k, v in values.items() if v is not None and v == v}  # drop empty / NaN
    data = {"name": _slug(name), "values": clean}
    with open(PROFILES_DIR / f"{_slug(name)}.json", "w") as f:
        json.dump(data, f, indent=2)
    return data
