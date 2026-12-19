import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stockgate.config import Config
from stockgate.demo import HYPE, SOLID
from stockgate.metrics import annual_table
from stockgate.valuation import compute, hurdle_parts

cfg = Config()


def test_hurdle_adds_up_and_moves_with_posture():
    _, g = hurdle_parts(cfg, "Green")
    _, r = hurdle_parts(cfg, "Red")
    assert g == 9.0 and r == 11.0


def test_solid_company_metrics():
    df = annual_table(copy.deepcopy(SOLID))
    v = compute(df, {"price": 120.0, "market_cap": 100e9}, cfg, "Yellow")
    m = v["metrics"]
    # net income 49*0.16 = 7.84B -> P/E ~12.8 ; FCF 49*(0.21-0.05)=7.84B -> FCF yield 7.84%
    assert round(m["pe"], 1) == 12.8
    assert round(v["fcf_yield"], 2) == 7.84
    assert v["growth"] is not None and v["expected_return"] > v["fcf_yield"]
    assert v["label"] in ("ATTRACTIVE", "FAIR", "EXPENSIVE")


def test_loss_maker_is_expensive_and_pe_not_meaningful():
    df = annual_table(copy.deepcopy(HYPE))
    v = compute(df, {"price": 25.0, "market_cap": 9e9}, cfg, "Yellow")
    assert v["metrics"]["pe"] is None
    assert v["label"] == "EXPENSIVE"
    assert any("Negative free cash flow" in n for n in v["notes"])


def test_no_price_means_no_valuation():
    v = compute(annual_table(copy.deepcopy(SOLID)), None, cfg, "Yellow")
    assert v["label"] == "NO VALUATION"


def test_profile_overrides_valuation_assumptions():
    c = Config(profile={"name": "x", "values": {"val_sp500_expected_return_pct": 5.0,
                                                "val_posture_premium_Yellow": 0.0}})
    _, h = hurdle_parts(c, "Yellow")
    assert h == 7.0   # 5 + 2 + 0
