"""Optional AI news brief: a neutral summary of recent headlines and 8-K filings,
plus which Stock Gate checks the news could touch.

It never predicts the price or says buy/sell. Works with either provider, chosen by whichever key is set:
    ANTHROPIC_API_KEY  -> Claude
    GEMINI_API_KEY     -> Google Gemini
No key -> the brief is simply not shown. Results are cached per ticker per day.
"""
import json
import os
import re
from datetime import date
from pathlib import Path

import requests

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "")   # empty -> pick a fast model from the account's list
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"

CHECK_NAMES = ["Altman Z''", "Interest coverage", "Cash burn", "Share dilution", "Negative equity",
               "Mini-stress", "Piotroski F-score", "Accruals", "Revenue growth", "Current ratio",
               "Debt/Equity", "Valuation"]

PROMPT = """You are an equity research assistant. Write a short, neutral brief about {company} ({ticker})
from the items below only. Do not use outside knowledge. Do not predict the share price, do not say
buy/sell/hold, do not use words like "bullish" or "bearish".

Return JSON only, with this shape:
{{"summary": "2-3 plain sentences on what is happening at the company",
  "watch": [{{"item": "short name of the news item", "date": "YYYY-MM-DD",
             "checks": ["one or more of: {checks}"],
             "why": "one sentence: which number in the next 10-K this could move, and how"}}]}}
Include at most 4 watch items, only for news that could plausibly affect those checks. If nothing qualifies,
return an empty list. If the items say little, say so in the summary.

Current Stock Gate result: {verdict}. {why}

Headlines:
{headlines}

Official 8-K filings:
{filings}
"""


def provider():
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "Claude"
    if os.environ.get("GEMINI_API_KEY"):
        return "Gemini"
    return None


def build_prompt(result):
    ev = result.get("events") or {}
    heads = "\n".join(f"- {n.get('published', '')} {n['title']} ({n.get('publisher', '')})"
                      for n in ev.get("news", [])) or "- none"
    fil = "\n".join(f"- {f['date']} {', '.join(f['items'])}" for f in result.get("recent_8k", [])) or "- none"
    return PROMPT.format(company=result.get("company") or result["ticker"], ticker=result["ticker"],
                         checks=", ".join(CHECK_NAMES), verdict=result.get("verdict"), why=result.get("why", ""),
                         headlines=heads, filings=fil)


def parse(text):
    """Pull the JSON object out of the model's reply; tolerate code fences or extra words."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("no JSON in AI reply")
    d = json.loads(m.group(0))
    watch = [w for w in d.get("watch", []) if isinstance(w, dict) and w.get("why")][:4]
    return dict(summary=str(d.get("summary", "")).strip(), watch=watch)


def _call_claude(prompt):
    r = requests.post("https://api.anthropic.com/v1/messages", timeout=60, headers={
        "x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
        "content-type": "application/json"},
        json=dict(model=CLAUDE_MODEL, max_tokens=700, messages=[{"role": "user", "content": prompt}]))
    r.raise_for_status()
    return "".join(b.get("text", "") for b in r.json().get("content", []))


def _gemini_headers():
    return {"x-goog-api-key": os.environ["GEMINI_API_KEY"], "content-type": "application/json"}


def _pick_gemini_model():
    """Google renames models often, so ask the API which ones this key can use and prefer a fast 'flash' one."""
    r = requests.get(f"{GEMINI_BASE}/models", headers=_gemini_headers(), timeout=30)
    r.raise_for_status()
    names = [m["name"].split("/", 1)[-1] for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    text_models = [n for n in names if not any(x in n for x in ("image", "tts", "audio", "embedding", "vision"))]
    for pref in ("flash-lite", "flash", ""):
        for n in text_models:
            if pref in n:
                return n
    raise ValueError("no Gemini text model available for this key")


def _call_gemini(prompt):
    model = GEMINI_MODEL or _pick_gemini_model()
    r = requests.post(f"{GEMINI_BASE}/models/{model}:generateContent", headers=_gemini_headers(), timeout=60,
                      json={"contents": [{"parts": [{"text": prompt}]}],
                            "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 800}})
    r.raise_for_status()
    parts = r.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


def brief(result):
    """Returns {'summary', 'watch', 'provider', 'as_of'}; raises on network/key errors (the UI shows why)."""
    prov = provider()
    if not prov:
        return None
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"brief_{result['ticker']}_{date.today().isoformat()}.json"
    if path.exists():
        with open(path) as f:
            return json.load(f)
    prompt = build_prompt(result)
    text = _call_claude(prompt) if prov == "Claude" else _call_gemini(prompt)
    out = dict(parse(text), provider=prov, as_of=date.today().isoformat())
    with open(path, "w") as f:
        json.dump(out, f)
    return out
