import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stockgate import fallback as fb
from stockgate.config import Config
from stockgate.demo import SOLID
from stockgate.gate import Gate
from stockgate.metrics import annual_table

YEARS = ["2022-12-31", "2023-12-31", "2024-12-31", "2025-12-31"]
RAW = {"rows": {
    "Total Revenue": dict(zip(YEARS, [100e9, 105e9, 110e9, 116e9])),
    "Cost Of Revenue": dict(zip(YEARS, [40e9, 42e9, 44e9, 46e9])),
    "Operating Income": dict(zip(YEARS, [20e9, 21e9, 23e9, 24e9])),
    "Pretax Income": dict(zip(YEARS, [19e9, 20e9, 22e9, 23e9])),
    "Net Income": dict(zip(YEARS, [15e9, 16e9, 17e9, 18e9])),
    "Interest Expense": dict(zip(YEARS, [1e9] * 4)),
    "Operating Cash Flow": dict(zip(YEARS, [22e9, 23e9, 24e9, 25e9])),
    "Capital Expenditure": dict(zip(YEARS, [-5e9] * 4)),
    "Diluted Average Shares": dict(zip(YEARS, [2.0e9] * 4)),
    "Total Assets": dict(zip(YEARS, [200e9] * 4)),
    "Total Liabilities Net Minority Interest": dict(zip(YEARS, [120e9] * 4)),
    "Current Assets": dict(zip(YEARS, [60e9] * 4)),
    "Current Liabilities": dict(zip(YEARS, [45e9] * 4)),
    "Retained Earnings": dict(zip(YEARS, [90e9] * 4)),
    "Stockholders Equity": dict(zip(YEARS, [80e9] * 4)),
    "Long Term Debt": dict(zip(YEARS, [30e9] * 4)),
}, "profile": {"longName": "Example AG", "sector": "Healthcare", "industry": "Drug Manufacturers",
               "currency": "USD", "financialCurrency": "USD"}}


def test_yahoo_table_runs_full_gate():
    df = fb.yahoo_table(RAW)
    assert list(df.index) == YEARS
    assert df.loc["2025-12-31", "capex"] == 5e9 and df.loc["2025-12-31", "fcf"] == 20e9
    assert df.attrs["sources"]["revenue"] == "Yahoo Finance: Total Revenue"
    verdict, _, checks = Gate(Config(), "healthcare", "Yellow").run(df)
    assert verdict in ("PASS", "CONDITIONAL", "FAIL") and checks


def test_profile_and_sector_hint():
    p = fb.yahoo_profile("EXM", RAW)
    assert p["name"] == "Example AG" and p["sector_hint"] == "healthcare" and p["currency_note"] is None
    other = copy.deepcopy(RAW); other["profile"]["financialCurrency"] = "CHF"
    assert "CHF" in fb.yahoo_profile("EXM", other)["currency_note"]


def test_fill_gaps_only_fills_empty_cells_and_labels_them():
    facts = copy.deepcopy(SOLID)
    df = annual_table(facts)
    end = df.index[-1]
    df.loc[end, "long_term_debt"] = float("nan")
    df.attrs["sources"]["long_term_debt"] = "not in filing"
    before_rev = df.loc[end, "revenue"]
    raw = {"rows": {"Long Term Debt": {end: 12e9}, "Total Revenue": {end: 1.0}}}
    assert fb.fill_gaps(df, raw) == 1
    assert df.loc[end, "long_term_debt"] == 12e9 and df.loc[end, "revenue"] == before_rev
    assert df.attrs["sources"]["long_term_debt"].startswith("Yahoo Finance")
