"""Backup data source: Yahoo Finance financial statements (via yfinance).

Used in two cases:
  1. The ticker has no SEC filings (foreign companies, OTC ADRs like SDZNY): the whole screen runs on Yahoo data.
  2. The 10-K is missing some lines (company uses an unusual XBRL tag): only the empty cells are filled.

Every value taken from Yahoo is labelled as such in the "source" column, so it's always clear what came from
the official filing and what didn't.
"""
import json
import math
from datetime import date
from pathlib import Path

import pandas as pd

from .metrics import TAGS, derive

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"

# Stock Gate line item -> Yahoo row names (first match wins)
ROWS = {
    "revenue": ["Total Revenue", "Operating Revenue"],
    "cost_of_revenue": ["Cost Of Revenue", "Reconciled Cost Of Revenue"],
    "gross_profit": ["Gross Profit"],
    "operating_income": ["Operating Income", "Total Operating Income As Reported"],
    "pretax_income": ["Pretax Income"],
    "net_income": ["Net Income", "Net Income Common Stockholders"],
    "interest_expense": ["Interest Expense", "Interest Expense Non Operating"],
    "cfo": ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"],
    "capex": ["Capital Expenditure"],
    "diluted_shares": ["Diluted Average Shares"],
    "total_assets": ["Total Assets"],
    "total_liabilities": ["Total Liabilities Net Minority Interest"],
    "current_assets": ["Current Assets"],
    "current_liabilities": ["Current Liabilities"],
    "retained_earnings": ["Retained Earnings"],
    "equity": ["Stockholders Equity", "Common Stock Equity"],
    "long_term_debt": ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"],
    "cash": ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"],
    "dep_amort": ["Depreciation And Amortization", "Reconciled Depreciation", "Depreciation Amortization Depletion"],
}
SOURCE_LABEL = "Yahoo Finance"
SECTOR_MAP = {"Healthcare": "healthcare", "Financial Services": "financials", "Technology": "tech",
              "Consumer Defensive": "consumer_staples", "Energy": "energy", "Utilities": "utilities"}


def _num(x):
    try:
        x = float(x)
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None


def fetch_yahoo(ticker):
    """Annual statements + basic profile from Yahoo as plain JSON, cached for the day."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"yfin_{ticker.upper()}_{date.today().isoformat()}.json"
    if path.exists():
        with open(path) as f:
            return json.load(f)
    import yfinance as yf
    t = yf.Ticker(ticker)
    raw = {"rows": {}, "profile": {}}
    for frame in (t.income_stmt, t.balance_sheet, t.cashflow):
        if frame is None or frame.empty:
            continue
        for row in frame.index:
            vals = {str(c)[:10]: _num(v) for c, v in frame.loc[row].items() if _num(v) is not None}
            if vals:
                raw["rows"][str(row)] = vals
    try:
        info = t.info or {}
    except Exception:
        info = {}
    raw["profile"] = {k: info.get(k) for k in ("longName", "shortName", "sector", "industry", "country",
                                              "currency", "financialCurrency", "website")}
    if not raw["rows"]:
        raise ValueError(f"Yahoo has no financial statements for {ticker}")
    with open(path, "w") as f:
        json.dump(raw, f)
    return raw


def _item_series(raw, item):
    for name in ROWS[item]:
        if name in raw["rows"]:
            return name, raw["rows"][name]
    return None, {}


def yahoo_table(raw, years=5):
    """Same shape as metrics.annual_table, built only from Yahoo data."""
    ends = sorted(set().union(*[_item_series(raw, k)[1].keys() for k in ("revenue", "net_income", "cfo")]))[-years:]
    df = pd.DataFrame(index=ends, columns=list(TAGS.keys()), dtype="float64")
    sources = {}
    for item in TAGS:
        name, vals = _item_series(raw, item)
        for end in ends:
            if end in vals:
                df.loc[end, item] = abs(vals[end]) if item in ("capex", "interest_expense", "dep_amort") else vals[end]
        sources[item] = f"{SOURCE_LABEL}: {name}" if name and ends and ends[-1] in vals else "not available"
    return derive(df, sources)


def fill_gaps(df, raw, tolerance_days=10):
    """Fill empty cells of a 10-K table with Yahoo values for the same fiscal year. Returns number of cells filled."""
    filled = 0
    sources = df.attrs.get("sources", {})
    latest = df.index[-1] if len(df) else None
    for item in TAGS:
        if item not in df.columns or not df[item].isna().any():
            continue
        name, vals = _item_series(raw, item)
        if not vals:
            continue
        for end in df.index[df[item].isna()]:
            match = [d for d in vals if abs((date.fromisoformat(d) - date.fromisoformat(end)).days) <= tolerance_days]
            if not match:
                continue
            v = vals[match[0]]
            df.loc[end, item] = abs(v) if item in ("capex", "interest_expense", "dep_amort") else v
            filled += 1
            if end == latest:
                sources[item] = f"{SOURCE_LABEL}: {name} (not tagged in the 10-K)"
    if filled:
        df["fcf"] = df["cfo"] - df["capex"].fillna(0)
        df.loc[df["cfo"].isna(), "fcf"] = float("nan")
    df.attrs["sources"] = sources
    return filled


def yahoo_profile(ticker, raw):
    p = raw.get("profile", {})
    return {
        "name": p.get("longName") or p.get("shortName") or ticker.upper(),
        "sic": None,
        "sic_description": p.get("industry") or "Industry not given",
        "industry": p.get("industry"),
        "annual_report_url": None,
        "recent_8k": [],
        "sector_hint": SECTOR_MAP.get(p.get("sector"), "default"),
        "data_source": "Yahoo Finance (no SEC filings for this ticker)",
        "currency_note": (f"Financials reported in {p.get('financialCurrency')}, price in {p.get('currency')}."
                          if p.get("financialCurrency") and p.get("currency")
                          and p.get("financialCurrency") != p.get("currency") else None),
    }
