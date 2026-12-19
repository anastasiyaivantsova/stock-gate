"""Valuation: is the stock cheap or expensive for what it earns?

Prices come from Yahoo Finance via yfinance (free, no key; cached for the day).
Everything else comes from the 10-K numbers Stock Gate already has.

The comparison with the S&P 500 is deliberately simple and transparent:

    rough expected return = FCF yield + revenue growth (3-yr CAGR, capped)
    hurdle                = S&P 500 expected return + single-stock premium + posture premium

    expected return >= hurdle               -> ATTRACTIVE
    within `fair_band_pct` below the hurdle -> FAIR
    further below                           -> EXPENSIVE

All inputs live in config/thresholds.json -> "valuation". They are assumptions, not forecasts.
"""
import json
import math
from datetime import date
from pathlib import Path

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"


def _ok(x):
    return x is not None and not (isinstance(x, float) and math.isnan(x))


def _last(df, col, i=-1):
    if col not in df.columns or len(df) < abs(i):
        return None
    x = df[col].iloc[i]
    return float(x) if _ok(x) else None


# ---------------- prices ----------------
def fetch_market_data(ticker):
    """{'price', 'market_cap', 'currency', 'as_of', 'source'} from Yahoo Finance, cached per day."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()
    path = CACHE_DIR / f"price_{ticker.upper()}_{today}.json"
    if path.exists():
        with open(path) as f:
            return json.load(f)
    import yfinance as yf   # imported lazily so the rest of the app works without it
    fi = yf.Ticker(ticker).fast_info
    price = getattr(fi, "last_price", None)
    mcap = getattr(fi, "market_cap", None)
    if not _ok(price):
        raise ValueError(f"no price returned for {ticker}")
    data = dict(price=float(price), market_cap=float(mcap) if _ok(mcap) else None,
                currency=getattr(fi, "currency", None) or "USD", as_of=today, source="Yahoo Finance (yfinance)")
    with open(path, "w") as f:
        json.dump(data, f)
    return data


# ---------------- hurdle ----------------
def hurdle_parts(cfg, posture):
    v = cfg.valuation()
    parts = [("S&P 500 expected return", v["sp500_expected_return_pct"]),
             ("Single-stock premium", v["single_stock_premium_pct"]),
             (f"{posture} posture premium", v["posture_premium_pct"][posture])]
    return parts, sum(p for _, p in parts)


# ---------------- valuation ----------------
def compute(df, market, cfg, posture):
    """Pure function: 10-K table + market data -> valuation dict. Missing pieces become None, never guesses."""
    v = cfg.valuation()
    notes = []
    out = dict(label="NO VALUATION", metrics={}, expected_return=None, growth=None, fcf_yield=None,
               hurdle=None, hurdle_parts=[], notes=notes, market=market)
    if not market:
        notes.append("Price data unavailable, so valuation can't be computed.")
        return out

    price = market.get("price")
    mcap = market.get("market_cap")
    shares = _last(df, "diluted_shares")
    if not _ok(mcap) and _ok(price) and _ok(shares):
        mcap = price * shares
        notes.append("Market cap estimated as price × diluted shares from the 10-K.")
    if not _ok(mcap) or mcap <= 0:
        notes.append("Market cap unavailable.")
        return out

    ni, fcf, ebit = _last(df, "net_income"), _last(df, "fcf"), _last(df, "operating_income")
    da, cash, debt = _last(df, "dep_amort"), _last(df, "cash"), _last(df, "long_term_debt")

    pe = mcap / ni if _ok(ni) and ni > 0 else None
    if _ok(ni) and ni <= 0:
        notes.append("P/E not meaningful: the company had a net loss.")
    ev = mcap + (debt or 0.0) - (cash or 0.0)
    if not _ok(debt) or not _ok(cash):
        notes.append("Enterprise value uses 0 for " + " and ".join(
            n for n, x in (("debt", debt), ("cash", cash)) if not _ok(x)) + " (not found in the 10-K).")
    ebitda = ebit + da if _ok(ebit) and _ok(da) else None
    ev_ebitda = ev / ebitda if _ok(ebitda) and ebitda > 0 else None
    if _ok(ebitda) and "ebit_is_proxy" in df.columns and _last(df, "ebit_is_proxy") == 1.0:
        notes.append("EBITDA uses estimated EBIT (pre-tax income + interest).")
    fcf_yield = fcf / mcap * 100 if _ok(fcf) else None

    # growth: revenue CAGR over up to 3 years, capped so one great year doesn't dominate
    growth = None
    revs = [x for x in df["revenue"].tolist() if _ok(x)] if "revenue" in df.columns else []
    if len(revs) >= 2 and revs[0] > 0 and revs[-1] > 0:
        n = min(3, len(revs) - 1)
        raw = ((revs[-1] / revs[-1 - n]) ** (1 / n) - 1) * 100
        growth = max(v["growth_floor_pct"], min(v["growth_cap_pct"], raw))
        if growth != raw:
            notes.append(f"Revenue growth {raw:.1f}%/yr capped at {growth:.1f}% for the estimate.")

    parts, hurdle = hurdle_parts(cfg, posture)
    exp = fcf_yield + growth if _ok(fcf_yield) and _ok(growth) else None
    if _ok(fcf) and fcf < 0:
        notes.append("Negative free cash flow: any return depends on future profits that aren't visible yet.")

    if exp is None:
        label = "NO VALUATION"
        notes.append("Not enough data for an expected-return estimate.")
    elif exp >= hurdle:
        label = "ATTRACTIVE"
    elif exp >= hurdle - v["fair_band_pct"]:
        label = "FAIR"
    else:
        label = "EXPENSIVE"

    out.update(label=label, expected_return=exp, growth=growth, fcf_yield=fcf_yield, hurdle=hurdle,
               hurdle_parts=parts,
               metrics=dict(price=price, market_cap=mcap, pe=pe, ev=ev, ev_ebitda=ev_ebitda, fcf_yield=fcf_yield))
    return out
