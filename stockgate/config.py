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


SECTOR_LABELS = {"default": "Default", "healthcare": "Healthcare", "tech": "Technology",
                 "consumer_staples": "Consumer staples", "energy": "Energy", "utilities": "Utilities"}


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

    VAL_KEYS = {"val_sp500_expected_return_pct": "sp500_expected_return_pct",
                "val_single_stock_premium_pct": "single_stock_premium_pct",
                "val_fair_band_pct": "fair_band_pct", "val_growth_cap_pct": "growth_cap_pct"}

    def valuation(self):
        """Valuation assumptions: config values, overridden by the user's profile (keys starting with 'val_')."""
        v = json.loads(json.dumps(self.raw["valuation"]))
        user = self.profile.get("values", {})
        for pk, vk in self.VAL_KEYS.items():
            if pk in user:
                v[vk] = user[pk]
        for posture in ("Green", "Yellow", "Red"):
            if f"val_posture_premium_{posture}" in user:
                v["posture_premium_pct"][posture] = user[f"val_posture_premium_{posture}"]
        return v

    def sectors(self):
        return [s for s in self.raw["sectors"]]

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


PRESET_PREFIX = "Preset: "


def presets():
    with open(CONFIG_PATH) as f:
        return json.load(f).get("presets", {})


def list_profiles():
    """Built-in presets first, then the user's saved profiles."""
    saved = sorted(p.stem for p in PROFILES_DIR.glob("*.json")) if PROFILES_DIR.exists() else []
    return [PRESET_PREFIX + n for n in presets()] + saved


def load_profile(name):
    if not name or name == "Default":
        return None
    if name.startswith(PRESET_PREFIX):
        vals = presets().get(name[len(PRESET_PREFIX):])
        if vals is None:
            return None
        return {"name": name, "values": {k: v for k, v in vals.items() if not k.startswith("_")}}
    with open(PROFILES_DIR / f"{_slug(name)}.json") as f:
        return json.load(f)


def save_profile(name, values):
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    clean = {k: float(v) for k, v in values.items() if v is not None and v == v}  # drop empty / NaN
    data = {"name": _slug(name), "values": clean}
    with open(PROFILES_DIR / f"{_slug(name)}.json", "w") as f:
        json.dump(data, f, indent=2)
    return data
