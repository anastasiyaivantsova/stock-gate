"""Turn what the user typed into tickers: 'apple and microsoft', 'JNJ PFE', 'johnson & johnson, sandoz'.

Order for each name or ticker:
  1. exact ticker in the SEC list            (JNJ -> JNJ)
  2. company name in the SEC list            (apple -> AAPL, Apple Inc.)  biggest company first
  3. Yahoo Finance search                    (sandoz -> SDZNY)  for companies without SEC filings
  4. keep it as typed                        (the screen then explains if nothing is found)
"""
import re

from . import edgar

STOP = {"inc", "corp", "corporation", "co", "company", "ltd", "plc", "the", "group", "holdings", "sa", "ag", "nv"}
JOINERS = {"and", "и", "vs", "&", "+"}


def _norm(s):
    return [w for w in re.sub(r"[^a-z0-9 ]+", " ", s.lower()).split() if w]


def load_index(user_agent):
    """[(ticker, title)] from SEC's company_tickers.json, in the SEC's order (roughly largest companies first)."""
    data = edgar._get_json(edgar.TICKERS_URL, user_agent, "company_tickers.json")
    rows = [data[k] for k in sorted(data, key=int)] if all(k.isdigit() for k in data) else list(data.values())
    return [(r["ticker"].upper(), r["title"]) for r in rows]


def by_name(query, index):
    """Best SEC match for a company name: every query word must start a word of the title, in order."""
    q = [w for w in _norm(query) if w not in STOP]
    if not q:
        return None
    for ticker, title in index:            # first hit = biggest company with that name
        words = _norm(title)
        i = 0
        for w in words:
            if i < len(q) and w.startswith(q[i]):
                i += 1
        if i == len(q) and words and words[0].startswith(q[0]):
            return ticker, title
    return None


def yahoo_search(query):
    import yfinance as yf
    quotes = [x for x in (yf.Search(query, max_results=5, news_count=0).quotes or [])
              if x.get("quoteType") == "EQUITY" and x.get("symbol")]
    if not quotes:
        return None
    q = quotes[0]
    return q["symbol"].upper(), q.get("longname") or q.get("shortname") or q["symbol"]


def resolve_one(text, index, use_yahoo=True):
    """-> (ticker, how) ; how is '' for an exact ticker, else a short note shown to the user."""
    t = text.strip()
    tickers = {tk for tk, _ in index}
    if t.upper() in tickers:
        return t.upper(), ""
    hit = by_name(t, index)
    if hit:
        return hit[0], f"“{t}” → {hit[0]} ({hit[1].title()})"
    if use_yahoo:
        try:
            hit = yahoo_search(t)
            if hit:
                return hit[0], f"“{t}” → {hit[0]} ({hit[1]}, found on Yahoo Finance)"
        except Exception:
            pass
    return t.upper(), ""


def split_input(raw, index):
    """Chunks separated by commas, semicolons or 'and'/'и'/'vs'; inside a chunk, spaces separate tickers
    unless the chunk reads as one company name ('johnson & johnson', 'eli lilly')."""
    tickers = {tk for tk, _ in index}
    chunks = [c.strip() for c in re.split(r"[,;\n]+|\s+(?:and|и|vs)\s+", raw, flags=re.I) if c.strip()]
    out = []
    for chunk in chunks:
        tokens = [w for w in chunk.split() if w.lower() not in JOINERS]
        if len(tokens) <= 1:
            out += tokens
        elif all(w.upper() in tickers for w in tokens):
            out += tokens                                   # "JNJ PFE MRK"
        elif by_name(chunk, index):
            out.append(chunk)                               # "johnson & johnson"
        else:
            out += tokens                                   # "apple microsoft" -> two names
    return out


def resolve_input(raw, user_agent, use_yahoo=True):
    """-> (tickers, notes). Duplicates removed, order kept."""
    index = load_index(user_agent)
    seen, tickers, notes = set(), [], []
    for part in split_input(raw, index):
        tk, how = resolve_one(part, index, use_yahoo)
        if tk not in seen:
            seen.add(tk)
            tickers.append(tk)
            if how:
                notes.append(how)
    return tickers, notes
