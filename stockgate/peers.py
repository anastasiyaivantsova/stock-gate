"""Peer comparison: is this valuation high or low compared with similar companies?

Peer multiples come from Yahoo Finance (yfinance `info`), cached per ticker per day.
Default peer groups by SEC industry code live in config/peers.json; the user can edit the list in the app.
"""
import json
import math
from datetime import date
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "data" / "cache"
PEERS_PATH = ROOT / "config" / "peers.json"
METRICS = [("pe", "P/E", "x"), ("ev_ebitda", "EV/EBITDA", "x"), ("fcf_yield", "FCF yield", "pct")]


def default_peers(ticker, sic=None, sector=None, industry=None, limit=5):
    """(peers, how_chosen). Yahoo industry is the closest free proxy for 'same kind of products';
    the SEC code is broader (e.g. 2834 lumps big pharma and generics together)."""
    with open(PEERS_PATH) as f:
        cfg = json.load(f)
    for group, how in ((cfg["by_industry"].get(industry or ""), f"same industry: {industry}"),
                       (cfg["by_sic"].get(str(sic or "")), f"same SEC industry code {sic}"),
                       (cfg["by_sector"].get(sector or "default"), f"same sector: {sector}")):
        peers = [t for t in (group or []) if t.upper() != ticker.upper()][:limit]
        if peers:
            return peers, how
    return [], None


def industry_of(ticker):
    """Yahoo's industry label for a ticker (e.g. 'Drug Manufacturers - Specialty & Generic'), cached per day."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"industry_{ticker.upper()}_{date.today().isoformat()}.json"
    if path.exists():
        with open(path) as f:
            return json.load(f).get("industry")
    import yfinance as yf
    ind = (yf.Ticker(ticker).info or {}).get("industry")
    with open(path, "w") as f:
        json.dump({"industry": ind}, f)
    return ind


def _num(x):
    try:
        x = float(x)
        return None if math.isnan(x) or math.isinf(x) else x
    except (TypeError, ValueError):
        return None


def fetch_peer(ticker):
    """{'ticker','name','pe','ev_ebitda','fcf_yield','market_cap'} from Yahoo, cached for the day."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"peer_{ticker.upper()}_{date.today().isoformat()}.json"
    if path.exists():
        with open(path) as f:
            return json.load(f)
    import yfinance as yf
    info = yf.Ticker(ticker).info or {}
    mcap, fcf = _num(info.get("marketCap")), _num(info.get("freeCashflow"))
    pe = _num(info.get("trailingPE"))
    out = dict(ticker=ticker.upper(), name=info.get("shortName") or ticker.upper(),
               pe=pe if pe and pe > 0 else None,
               ev_ebitda=_num(info.get("enterpriseToEbitda")) if (_num(info.get("enterpriseToEbitda")) or 0) > 0 else None,
               fcf_yield=fcf / mcap * 100 if fcf is not None and mcap else None, market_cap=mcap)
    if not any(out[k] for k, _, _ in METRICS):
        raise ValueError(f"no multiples for {ticker}")
    with open(path, "w") as f:
        json.dump(out, f)
    return out


def compare(own, peers):
    """own: valuation metrics dict; peers: list of fetch_peer dicts. -> rows with peer median and gap."""
    rows = []
    for key, label, kind in METRICS:
        vals = [p[key] for p in peers if p.get(key) is not None]
        med = median(vals) if vals else None
        mine = own.get(key)
        gap = None
        if mine is not None and med not in (None, 0):
            gap = (mine / med - 1) * 100 if kind == "x" else mine - med
        rows.append(dict(key=key, label=label, kind=kind, own=mine, median=med, n=len(vals), gap=gap))
    return rows


def headline(rows):
    """One plain sentence, e.g. 'P/E 22.8x vs peer median 16.0x: 43% above peers.'"""
    r = next((x for x in rows if x["key"] == "pe" and x["gap"] is not None), None) \
        or next((x for x in rows if x["gap"] is not None), None)
    if not r:
        return "Not enough peer data to compare."
    if r["kind"] == "x":
        side = "above" if r["gap"] > 0 else "below"
        return (f"{r['label']} {r['own']:.1f}x vs peer median {r['median']:.1f}x: "
                f"{abs(r['gap']):.0f}% {side} peers (higher = pricier).")
    side = "higher" if r["gap"] > 0 else "lower"
    return f"{r['label']} {r['own']:.1f}% vs peer median {r['median']:.1f}%: {abs(r['gap']):.1f} pp {side} (higher = cheaper)."
