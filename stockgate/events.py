"""Events: next earnings date, how the stock reacted to past reports, latest headlines.

Source: Yahoo Finance via yfinance (free, unofficial). Cached for the day.

This is context, not a forecast. The "pattern" shows how big the swing around a report
has been historically (and how often EPS beat estimates), not which way the next one will go.
"""
import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"
SOON_DAYS = 21


def _num(x):
    try:
        x = float(x)
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None


# ---------------- fetch (network) ----------------
def fetch_events(ticker):
    """Raw events data from Yahoo, as plain JSON. Each part fails on its own."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"events_{ticker.upper()}_{date.today().isoformat()}.json"
    if path.exists():
        with open(path) as f:
            return json.load(f)
    import yfinance as yf
    t = yf.Ticker(ticker)
    out = dict(next_earnings=None, earnings=[], prices=[], news=[], errors=[], as_of=date.today().isoformat())

    try:
        cal = t.calendar or {}
        ed = cal.get("Earnings Date") if isinstance(cal, dict) else None
        if ed:
            out["next_earnings"] = str(min(ed))[:10]
    except Exception as e:
        out["errors"].append(f"calendar: {type(e).__name__}")

    try:
        df = t.get_earnings_dates(limit=12)
        if df is not None:
            for ts, row in df.iterrows():
                out["earnings"].append(dict(
                    date=str(ts)[:10],
                    eps_estimate=_num(row.get("EPS Estimate")),
                    eps_actual=_num(row.get("Reported EPS")),
                    surprise_pct=_num(row.get("Surprise(%)"))))
    except Exception as e:
        out["errors"].append(f"earnings history: {type(e).__name__}")

    try:
        h = t.history(period="3y", interval="1d", auto_adjust=True)
        out["prices"] = [dict(date=str(i)[:10], close=float(c)) for i, c in h["Close"].items()]
    except Exception as e:
        out["errors"].append(f"prices: {type(e).__name__}")

    out["news"], err = _fetch_news(t)
    if err:
        out["errors"].append(f"news: {err}")

    if out["earnings"] or out["prices"] or out["news"] or out["next_earnings"]:
        with open(path, "w") as f:
            json.dump(out, f)
    return out


def _fetch_news(t):
    """Yahoo changes its news endpoint often, so try a few routes before giving up."""
    attempts = [lambda: t.get_news(count=8, tab="news"),
                lambda: t.get_news(count=8, tab="all"),
                lambda: t.get_news(count=8, tab="press releases"),
                lambda: t.news,
                lambda: _rss_news(t.ticker),
                lambda: _google_news(t.ticker)]
    err = None
    for get in attempts:
        try:
            items = [n for n in (_news_item(x) for x in (get() or [])) if n][:5]
            if items:
                return items, None
        except Exception as e:
            err = type(e).__name__
    return [], err or "no headlines returned"


def _rss_news(ticker):
    """Yahoo's older public RSS headline feed, a last resort when the yfinance news call fails."""
    import requests
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    r = requests.get("https://feeds.finance.yahoo.com/rss/2.0/headline",
                     params=dict(s=ticker, region="US", lang="en-US"),
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
    r.raise_for_status()
    items = []
    for it in ET.fromstring(r.content).iter("item"):
        when = it.findtext("pubDate") or ""
        try:
            when = parsedate_to_datetime(when).date().isoformat()
        except (TypeError, ValueError):
            when = ""
        items.append(dict(title=it.findtext("title"), link=it.findtext("link"),
                          publisher="Yahoo Finance", providerPublishTime=None, pubDate=when))
    return items


def _google_news(ticker):
    """Google News RSS search (free, no key): headlines from many outlets."""
    import requests
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    r = requests.get("https://news.google.com/rss/search",
                     params=dict(q=f"{ticker} stock when:30d", hl="en-US", gl="US", ceid="US:en"),
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
    r.raise_for_status()
    items = []
    for it in ET.fromstring(r.content).iter("item"):
        title = it.findtext("title") or ""
        src = it.findtext("source") or ""
        if src and title.endswith(" - " + src):
            title = title[: -len(src) - 3]
        try:
            when = parsedate_to_datetime(it.findtext("pubDate")).date().isoformat()
        except (TypeError, ValueError):
            when = ""
        items.append(dict(title=title, link=it.findtext("link"), publisher=src or "Google News", pubDate=when))
    return items


def _news_item(x):
    """Handles both the new ({'content': {...}}) and the old flat yfinance news formats."""
    c = x.get("content") or x
    title = c.get("title")
    url = ((c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url")
           or c.get("link"))
    publisher = (c.get("provider") or {}).get("displayName") or c.get("publisher")
    when = c.get("pubDate") or c.get("displayTime")
    if not when and c.get("providerPublishTime"):
        when = datetime.fromtimestamp(c["providerPublishTime"], tz=timezone.utc).isoformat()
    if not title or not url:
        return None
    return dict(title=title, url=url, publisher=publisher or "", published=(when or "")[:10])


# ---------------- analysis (pure) ----------------
def earnings_pattern(earnings, prices, today=None):
    """Price move around each past report: close before the report date -> close the trading day after.

    The 2-day window catches both before-open and after-close reports.
    """
    today = today or date.today().isoformat()
    closes = sorted((p["date"], p["close"]) for p in prices if p.get("close"))
    days = [d for d, _ in closes]
    rows = []
    for e in sorted(earnings, key=lambda r: r["date"]):
        d = e["date"]
        if d >= today:
            continue
        before = [i for i, x in enumerate(days) if x < d]
        after = [i for i, x in enumerate(days) if x > d]
        if not before or not after:
            continue
        p0, p1 = closes[before[-1]][1], closes[after[0]][1]
        beat = None
        if e.get("eps_actual") is not None and e.get("eps_estimate") is not None:
            beat = e["eps_actual"] >= e["eps_estimate"]
        rows.append(dict(date=d, move_pct=(p1 / p0 - 1) * 100, beat=beat,
                         surprise_pct=e.get("surprise_pct"), eps_actual=e.get("eps_actual"),
                         eps_estimate=e.get("eps_estimate")))
    rows = rows[-8:]
    if not rows:
        return dict(rows=[], n=0)
    moves = [r["move_pct"] for r in rows]
    beats = [r["beat"] for r in rows if r["beat"] is not None]
    return dict(rows=rows, n=len(rows),
                typical_abs_move=median(abs(m) for m in moves),
                biggest_move=max(moves, key=abs),
                up=sum(1 for m in moves if m > 0),
                beats=sum(beats), beats_known=len(beats))


def summarize(raw, today=None):
    """Raw fetch -> what the UI shows."""
    if not raw:
        return None
    today = today or date.today().isoformat()
    nxt = raw.get("next_earnings")
    if not nxt:   # calendar missing: the earnings list also holds the upcoming date
        future = sorted(e["date"] for e in raw.get("earnings", []) if e["date"] >= today)
        nxt = future[0] if future else None
    days_to = (date.fromisoformat(nxt) - date.fromisoformat(today)).days if nxt else None
    pat = earnings_pattern(raw.get("earnings", []), raw.get("prices", []), today)
    lines = []
    if pat["n"]:
        lines.append(f"Around the last {pat['n']} reports the stock typically moved ±{pat['typical_abs_move']:.1f}% "
                     f"(biggest {pat['biggest_move']:+.1f}%), up {pat['up']} of {pat['n']} times.")
        if pat["beats_known"]:
            lines.append(f"EPS beat analyst estimates {pat['beats']} of {pat['beats_known']} times.")
    if days_to is not None and 0 <= days_to <= SOON_DAYS and pat["n"]:
        lines.append(f"Report in {days_to} days: expect a swing of roughly ±{pat['typical_abs_move']:.0f}% "
                     f"either way, based on history. Direction isn't predictable from this.")
    return dict(next_earnings=nxt, days_to=days_to, soon=days_to is not None and 0 <= days_to <= SOON_DAYS,
                pattern=pat, lines=lines, news=raw.get("news", []), errors=raw.get("errors", []),
                as_of=raw.get("as_of"))


_GENERIC = {"inc", "corp", "corporation", "co", "company", "ltd", "plc", "group", "holdings", "the", "&", "and",
            "industries", "international", "pharmaceutical", "pharmaceuticals", "technologies", "sa", "nv", "ag"}


def relevant_news(news, ticker, company_name):
    """Keep headlines that mention the ticker or the company's distinctive name (Yahoo feeds mix in generic stories)."""
    words = [w.strip(".,()").lower() for w in (company_name or "").split()]
    keys = {ticker.lower()} | {w for w in words if len(w) > 2 and w not in _GENERIC}
    if "johnson" in keys:
        keys.add("j&j")
    return [n for n in news if any(k in n["title"].lower() for k in keys)]
