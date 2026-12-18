"""Run with:  python -m pytest -q"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stockgate.config import Config
from stockgate.demo import HYPE, SOLID
from stockgate.gate import Gate
from stockgate.metrics import annual_table

cfg = Config()


def by_id(checks):
    return {c.id: c for c in checks}


def test_solid_company_passes():
    verdict, why, checks = Gate(cfg, "healthcare", "Yellow").run(annual_table(SOLID))
    assert verdict == "PASS", why
    assert len(checks) == 11  # all checks always run


def test_hype_company_fails_on_multiple_kills():
    verdict, why, checks = Gate(cfg, "healthcare", "Yellow").run(annual_table(HYPE))
    c = by_id(checks)
    assert verdict == "FAIL"
    assert c["cash_burn"].status == "FAIL"
    assert c["interest_coverage"].status == "FAIL"
    assert c["dilution"].status == "FAIL"   # ~16% > 10% healthcare Yellow
    assert c["mini_stress"].status == "FAIL"


def test_posture_moves_the_bar():
    # 16% dilution fails in every posture; check that the threshold itself changes
    df = annual_table(HYPE)
    labels = {p: by_id(Gate(cfg, "healthcare", p).run(df)[2])["dilution"].threshold for p in cfg.postures}
    assert "12%" in labels["Green"] and "6%" in labels["Red"]


def test_missing_data_is_never_a_pass():
    df = annual_table(SOLID).drop(columns=["diluted_shares"])
    df["diluted_shares"] = float("nan")
    verdict, why, checks = Gate(cfg, "healthcare", "Green").run(df)
    assert by_id(checks)["dilution"].status == "MISSING"
    assert verdict != "PASS"


def test_sector_override_falls_back_to_default():
    assert cfg.get("healthcare", "Red", "dilution_max_pct") == (6.0, "healthcare")
    assert cfg.get("healthcare", "Red", "altman_zpp_min") == (1.6, "default")


def test_user_profile_overrides_default_and_empty_falls_back():
    prof = {"name": "strict", "values": {"interest_coverage_min": 5.0}}
    c = Config(profile=prof)
    assert c.get("healthcare", "Yellow", "interest_coverage_min") == (5.0, "profile")
    assert c.get("healthcare", "Yellow", "altman_zpp_min") == (1.3, "default")   # not set -> default
    checks = by_id(Gate(c, "healthcare", "Yellow").run(annual_table(SOLID))[2])
    assert "your setting" in checks["interest_coverage"].threshold
    assert "Yellow posture" in checks["altman_zpp"].threshold
