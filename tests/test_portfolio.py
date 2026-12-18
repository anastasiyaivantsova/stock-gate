import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stockgate.portfolio import CASH, apply_scenario, by_ticker, combine, parse_broker_csv, sector_for_sic, summarize

SCHWAB_LIKE = '''"Positions for account Individual ...123 as of 10:30 AM ET, 12/14/2026"

"Symbol","Description","Qty (Quantity)","Price","Price Chng % (Price Change %)","Mkt Val (Market Value)","Day Chng $ (Day Change $)","Security Type"
"AAPL","APPLE INC","10","$195.00","1.2%","$1,950.00","$23.00","Equity"
"VOO","VANGUARD S&P 500 ETF","4","$550.00","0.5%","$2,200.00","$11.00","ETFs & Closed End Funds"
"JNJ","JOHNSON & JOHNSON","5","$160.00","-0.3%","$800.00","-$2.40","Equity"
"Cash & Cash Investments","--","--","--","--","$550.00","--","Cash and Money Market"
"Account Total","--","--","--","--","$5,500.00","--","--"
'''

FIDELITY_LIKE = '''Account Number,Account Name,Symbol,Description,Quantity,Last Price,Last Price Change,Current Value,Type
X12345678,ROTH IRA,SPAXX**,HELD IN MONEY MARKET,,,,$300.00,Cash
X12345678,ROTH IRA,NVDA,NVIDIA CORP,3,$140.00,+$1.00,$420.00,Cash
Z98765432,BROKERAGE,JNJ,JOHNSON & JOHNSON,2,$160.00,-$0.50,$320.00,Margin

"Date downloaded 12/14/2026"
'''


def test_schwab_export():
    df, notes = parse_broker_csv(SCHWAB_LIKE, "Schwab")
    s = by_ticker(df)
    assert s["AAPL"] == 1950 and s["VOO"] == 2200 and s[CASH] == 550
    assert "ACCOUNT TOTAL" not in s.index and s.sum() == 5500


def test_fidelity_export_keeps_account_names_not_numbers():
    df, _ = parse_broker_csv(FIDELITY_LIKE)
    assert set(df["account"]) == {"ROTH IRA", "BROKERAGE"}
    assert not df.astype(str).apply(lambda c: c.str.contains("X12345678")).any().any()
    assert by_ticker(df)[CASH] == 300


def test_generic_shares_times_price():
    df, _ = parse_broker_csv("Ticker,Shares,Price\nMSFT,2,400\nKO,10,60\n", "Generic")
    assert by_ticker(df).to_dict() == {"KO": 600.0, "MSFT": 800.0}


def test_manual_rows_merge_with_upload():
    up, _ = parse_broker_csv(SCHWAB_LIKE, "Schwab")
    manual = pd.DataFrame([{"account": "401k", "ticker": "jnj", "value": 1200}])
    s = by_ticker(combine(up, manual))
    assert s["JNJ"] == 2000


def test_scenario_and_limits():
    base = pd.Series({"JNJ": 800.0, "AAPL": 1950.0, CASH: 250.0})
    sectors = {"JNJ": "Healthcare", "AAPL": "Technology", "ABT": "Healthcare"}
    limits = {"max_position_pct": 15, "max_sector_pct": 35}
    after, notes = apply_scenario(base, {"ABT": 300.0}, "cash")
    assert after.get(CASH, 0) == 0 and notes            # only $250 cash for a $300 buy -> note
    summ = summarize(after, sectors, limits)
    assert summ["sectors"]["Healthcare"] > 30
    assert any(f["subject"] == "stock:AAPL" for f in summ["flags"])   # AAPL > 15%


def test_sic_sectors():
    assert sector_for_sic(2834) == "Healthcare"
    assert sector_for_sic(7372) == "Technology"
    assert sector_for_sic(6022) == "Financials"
    assert sector_for_sic(None) == "Fund / ETF / other"


def test_funds_not_counted_as_single_stock():
    s = pd.Series({"VOO": 4000.0, "JNJ": 500.0})
    summ = summarize(s, {"JNJ": "Healthcare"}, {"max_position_pct": 15, "max_sector_pct": 100})
    assert [f["subject"] for f in summ["flags"]] == []
