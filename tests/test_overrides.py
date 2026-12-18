import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stockgate.overrides as ovr
import stockgate.screen as screen
from stockgate.config import Config
from stockgate.demo import SOLID
from stockgate.metrics import annual_table

cfg = Config()
PROFILE = {"name": "Test Co", "sic": 2834, "sic_description": "Pharma"}


def _legacy_losses_df():
    """SOLID, but with huge old accumulated losses -> only Altman fails (like Teva)."""
    df = annual_table(copy.deepcopy(SOLID))
    df["retained_earnings"] = -df["total_assets"] * 0.6
    return df


def _setup(tmp_path, monkeypatch):
    monkeypatch.setattr(ovr, "OVERRIDES_PATH", tmp_path / "overrides.jsonl")
    monkeypatch.setattr(ovr, "SCREENS_PATH", tmp_path / "screens.jsonl")
    monkeypatch.setattr(screen, "RESULTS_PATH", tmp_path / "screens.jsonl")


def test_override_applies_to_same_year_and_hints_similar(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    df = _legacy_losses_df()
    r = screen.run_screen("AAA", PROFILE, df, cfg, "Yellow", "healthcare")
    assert r["verdict"] == "FAIL"
    assert [c["id"] for c in r["checks"] if c["status"] == "FAIL"] == ["altman_zpp"]

    ovr.add_override(r, "altman_zpp", "WARN (2 pts)",
                     "Old impairments drive negative retained earnings; FCF and coverage are fine.",
                     ["Legacy write-offs / old losses"])

    # same ticker, same FY -> applied
    r2 = screen.run_screen("AAA", PROFILE, df, cfg, "Yellow", "healthcare")
    alt = next(c for c in r2["checks"] if c["id"] == "altman_zpp")
    assert alt["status"] == "WARN" and alt["original_status"] == "FAIL"
    assert r2["verdict"] == "PASS" and r2["original_verdict"] == "FAIL"   # 2 pts -> still PASS

    # different ticker, same profile -> hint only, verdict unchanged
    r3 = screen.run_screen("BBB", PROFILE, df, cfg, "Yellow", "healthcare")
    alt3 = next(c for c in r3["checks"] if c["id"] == "altman_zpp")
    assert r3["verdict"] == "FAIL"
    assert alt3["similar_cases"] and alt3["similar_cases"][0]["ticker"] == "AAA"


def test_new_fiscal_year_makes_override_stale(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    df = _legacy_losses_df()
    r = screen.run_screen("AAA", PROFILE, df, cfg, "Yellow", "healthcare")
    ovr.add_override(r, "altman_zpp", "PASS", "Legacy losses, business is healthy today.", [])
    df_new = df.rename(index={df.index[-1]: "2026-12-31"})
    r2 = screen.run_screen("AAA", PROFILE, df_new, cfg, "Yellow", "healthcare")
    alt = next(c for c in r2["checks"] if c["id"] == "altman_zpp")
    assert alt["status"] == "FAIL" and alt["stale_override"] is not None


def test_reason_required(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    r = screen.run_screen("AAA", PROFILE, _legacy_losses_df(), cfg, "Yellow", "healthcare")
    try:
        ovr.add_override(r, "altman_zpp", "PASS", "ok", [])
        assert False
    except ValueError:
        pass
