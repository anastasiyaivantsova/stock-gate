"""Portfolio input + "what if I add $X" analysis.

Input
  * Broker CSV exports (Schwab, Fidelity) or a simple generic CSV (ticker + value, or ticker + shares + price).
    The parser is tolerant: it looks for the header row, finds the symbol and value columns by name,
    turns cash / money-market lines into CASH, and skips total rows. Account numbers are never kept.
  * Manual rows (account, ticker, value) for holdings in other accounts.
  Everything is merged into one portfolio: one row per (account, ticker).

Analysis (no price history needed -- uses the dollar values from the statement)
  * Position weights, sector weights (sector from the SEC industry code), largest position, number of holdings.
  * Scenarios: add $X of ticker(s), paid with new money or with cash already in the portfolio.
  * Flags against the user's limits: max % in one stock, max % in one sector.
"""
import csv
import io
import json
import re
from pathlib import Path

import pandas as pd

PORTFOLIO_DIR = Path(__file__).resolve().parent.parent / "portfolio"
CASH = "CASH"

# ---------------- sector from SEC industry code (SIC) ----------------
SIC_SECTORS = [
    ((2830, 2836), "Healthcare"), ((3841, 3851), "Healthcare"), ((8000, 8099), "Healthcare"), ((5122, 5122), "Healthcare"),
    ((3570, 3579), "Technology"), ((3600, 3699), "Technology"), ((7370, 7379), "Technology"), ((3820, 3829), "Technology"),
    ((4800, 4899), "Communication"), ((2710, 2799), "Communication"), ((7810, 7849), "Communication"),
    ((6500, 6553), "Real estate"), ((6798, 6798), "Real estate"),
    ((6000, 6799), "Financials"),
    ((1300, 1399), "Energy"), ((2900, 2999), "Energy"),
    ((4900, 4999), "Utilities"),
    ((1000, 1299), "Materials"), ((1400, 1499), "Materials"), ((2800, 2829), "Materials"), ((2840, 2899), "Materials"),
    ((3300, 3399), "Materials"),
    ((2000, 2399), "Consumer"), ((2500, 2599), "Consumer"), ((5000, 5999), "Consumer"), ((7000, 7299), "Consumer"),
    ((7900, 7999), "Consumer"), ((3711, 3711), "Consumer"),
    ((1500, 1799), "Industrials"), ((3400, 3569), "Industrials"), ((3580, 3599), "Industrials"),
    ((3700, 3799), "Industrials"), ((3800, 3819), "Industrials"), ((4000, 4799), "Industrials"),
    ((7300, 7369), "Industrials"), ((8700, 8799), "Industrials"),
]


def sector_for_sic(sic):
    if sic is None:
        return "Fund / ETF / other"
    for (lo, hi), name in SIC_SECTORS:
        if lo <= sic <= hi:
            return name
    return "Other"


# ---------------- parsing ----------------
def _num(x):
    """'$1,950.00' -> 1950.0 ; '(12.50)' -> -12.5 ; '--' -> None"""
    if x is None:
        return None
    s = str(x).strip().replace("$", "").replace(",", "").replace("%", "")
    if s in ("", "--", "-", "N/A", "n/a"):
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def _find_col(header, patterns):
    norm = [h.strip().lower() for h in header]
    for pat in patterns:
        for i, h in enumerate(norm):
            if re.search(pat, h):
                return i
    return None


def parse_broker_csv(text, default_account="Uploaded account"):
    """Returns (DataFrame[account, ticker, value], notes). Raises ValueError if nothing usable is found."""
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    header_idx = None
    for i, r in enumerate(rows[:30]):
        cells = [c.strip().lower() for c in r]
        if any(re.fullmatch(r"(symbol|ticker|symbol/cusip)", c) for c in cells):
            header_idx = i
            break
    if header_idx is None:
        raise ValueError("Couldn't find a header row with a 'Symbol' or 'Ticker' column.")
    header = rows[header_idx]
    c_sym = _find_col(header, [r"^(symbol|ticker)"])
    c_val = _find_col(header, [r"mkt val", r"market value", r"current value", r"^value$", r"^amount$", r"value \(\$\)"])
    c_qty = _find_col(header, [r"^qty", r"^quantity", r"^shares"])
    c_px = _find_col(header, [r"^price$", r"^last price", r"^price \(", r"^last$"])
    c_acct = _find_col(header, [r"^account name", r"^account$"])
    c_type = _find_col(header, [r"security type", r"asset type"])  # NOT plain "Type": at Fidelity that is cash vs margin
    if c_val is None and not (c_qty is not None and c_px is not None):
        raise ValueError("Couldn't find a market-value column (or shares + price).")

    out, notes, skipped = [], [], 0
    for r in rows[header_idx + 1:]:
        if len(r) <= c_sym or not r[c_sym].strip():
            continue
        sym = r[c_sym].strip().upper()
        joined = " ".join(r).lower()
        if sym.startswith("ACCOUNT TOTAL") or sym in ("TOTAL", "TOTALS") or "pending activity" in joined:
            continue
        val = _num(r[c_val]) if c_val is not None and c_val < len(r) else None
        if val is None and c_qty is not None and c_px is not None and max(c_qty, c_px) < len(r):
            q, p = _num(r[c_qty]), _num(r[c_px])
            val = q * p if q is not None and p is not None else None
        if val is None:
            skipped += 1
            continue
        typ = r[c_type].strip().lower() if c_type is not None and c_type < len(r) else ""
        is_cash = ("cash" in sym.lower() or "money market" in typ or "cash" in typ or sym.endswith("**")
                   or sym in ("SPAXX", "FDRXX", "SWVXX", "SNVXX", "VMFXX", "CORE"))
        acct = r[c_acct].strip() if c_acct is not None and c_acct < len(r) and r[c_acct].strip() else default_account
        out.append(dict(account=acct, ticker=CASH if is_cash else re.sub(r"[^A-Z0-9.\-]", "", sym), value=val))
    if not out:
        raise ValueError("Found the header but no positions with a value.")
    if skipped:
        notes.append(f"Skipped {skipped} row(s) without a dollar value.")
    df = pd.DataFrame(out).groupby(["account", "ticker"], as_index=False)["value"].sum()
    return df, notes


def combine(*frames):
    frames = [f for f in frames if f is not None and len(f)]
    if not frames:
        return pd.DataFrame(columns=["account", "ticker", "value"])
    df = pd.concat(frames, ignore_index=True)
    df["ticker"] = df["ticker"].astype(str).str.upper().str.strip()
    df["account"] = df["account"].fillna("Other account").astype(str)
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna(subset=["value"])
    df = df[df["ticker"] != ""]
    return df.groupby(["account", "ticker"], as_index=False)["value"].sum()


# ---------------- analysis ----------------
def by_ticker(holdings):
    return holdings.groupby("ticker")["value"].sum()


def apply_scenario(holdings_by_ticker, buys, funding):
    """buys: {ticker: dollars}. funding: 'new' (new money) or 'cash' (use existing CASH). Returns new Series + notes."""
    s = holdings_by_ticker.copy()
    total_buy = sum(buys.values())
    notes = []
    if funding == "cash":
        cash = s.get(CASH, 0.0)
        if total_buy > cash + 1e-9:
            notes.append(f"Only ${cash:,.0f} cash available for ${total_buy:,.0f} of buys — the rest counted as new money.")
        s[CASH] = max(cash - total_buy, 0.0)
    for t, amt in buys.items():
        s[t] = s.get(t, 0.0) + amt
    return s[s > 0.005], notes


def summarize(series, sectors, limits):
    """series: value by ticker. sectors: {ticker: sector}. Returns dict of metrics + flags."""
    total = series.sum()
    w = (series / total * 100).sort_values(ascending=False)
    invested = w.drop(labels=[CASH], errors="ignore")
    sec = {}
    for t, pct in w.items():
        name = "Cash" if t == CASH else sectors.get(t, "Fund / ETF / other")
        sec[name] = sec.get(name, 0) + pct
    sec = pd.Series(sec).sort_values(ascending=False)
    flags = []   # each: dict(subject, text) -- subject lets the app tell "new" breaches from existing ones
    for t, pct in invested.items():
        fund = sectors.get(t, "Fund / ETF / other") == "Fund / ETF / other"
        if pct > limits["max_position_pct"] and not fund:   # a broad fund isn't single-stock risk
            flags.append(dict(subject=f"stock:{t}",
                              text=f"{t} is {pct:.1f}% of the portfolio (your limit: {limits['max_position_pct']:.0f}%)."))
    for name, pct in sec.items():
        if name not in ("Cash", "Fund / ETF / other") and pct > limits["max_sector_pct"]:
            flags.append(dict(subject=f"sector:{name}",
                              text=f"{name} is {pct:.1f}% (your limit: {limits['max_sector_pct']:.0f}%)."))
    top = invested.head(1)
    return dict(total=total, weights=w, sectors=sec, flags=flags,
                largest=(top.index[0], float(top.iloc[0])) if len(top) else ("—", 0.0),
                n_holdings=int((invested > 0).sum()), cash_pct=float(w.get(CASH, 0.0)))


# ---------------- local save ----------------
def save_portfolio(name, holdings):
    PORTFOLIO_DIR.mkdir(parents=True, exist_ok=True)
    path = PORTFOLIO_DIR / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name) or 'my_portfolio'}.json"
    holdings.to_json(path, orient="records", indent=2)
    return path


def list_saved():
    return sorted(p.stem for p in PORTFOLIO_DIR.glob("*.json")) if PORTFOLIO_DIR.exists() else []


def load_saved(name):
    with open(PORTFOLIO_DIR / f"{name}.json") as f:
        return pd.DataFrame(json.load(f))
